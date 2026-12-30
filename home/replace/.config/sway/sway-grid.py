#!/usr/bin/env python3
"""Quarter-grid auto-tiling daemon for sway.

Keeps at most 4 tiled windows per workspace arranged as a 2x2 grid and pushes
the 5th window to the next workspace.

Design: docs/superpowers/specs/2026-07-25-sway-quarter-grid-design.md
"""
import json
import os
import select
import signal
import subprocess
import sys

MAX_TILED = 4
MAX_WORKSPACE = 10
TMP_WORKSPACE = "__grid_tmp"
SKIP_WORKSPACES = frozenset({TMP_WORKSPACE, "__i3_scratch"})
MARK_A = "_gridA"
MARK_C = "_gridC"

CANONICAL_SIGNATURES = {
    0: "",
    1: "W",
    2: "h(W,W)",
    3: "v(h(W,W),W)",
    4: "v(h(W,W),h(W,W))",
}

NON_SPLIT_LAYOUTS = ("tabbed", "stacked")


# ---------------------------------------------------------------------------
# Pure tree helpers.  No sway interaction -- fully unit-testable.
# ---------------------------------------------------------------------------

def is_leaf(node):
    return not node.get("nodes") and not node.get("floating_nodes")


def tiled_windows(ws):
    """Leaf windows under ws["nodes"] in tree order, which is visual order.

    Floating windows live in ws["floating_nodes"] and are never included.
    """
    found = []

    def walk(node):
        for child in node.get("nodes", []):
            if is_leaf(child):
                found.append(child)
            else:
                walk(child)

    walk(ws)
    return found


def signature(node):
    """Structure signature with single-child containers collapsed.

    sway's splith/splitv commands wrap their target in a single-child
    container.  That wrapper is invisible when rendered, so it must be
    invisible here too -- otherwise a freshly built grid would be judged
    non-canonical and rebuilt forever.
    """
    children = node.get("nodes", [])
    if not children:
        return "W"
    if len(children) == 1:
        return signature(children[0])
    layout = node.get("layout")
    axis = {"splith": "h", "splitv": "v"}.get(layout, layout)
    return axis + "(" + ",".join(signature(c) for c in children) + ")"


def workspace_signature(ws):
    if not ws.get("nodes"):
        return ""
    return signature(ws)


def has_non_split_layout(ws):
    """True if the workspace or any container under it is tabbed or stacked."""
    if ws.get("layout") in NON_SPLIT_LAYOUTS:
        return True

    def walk(node):
        for child in node.get("nodes", []):
            if child.get("nodes"):
                if child.get("layout") in NON_SPLIT_LAYOUTS or walk(child):
                    return True
        return False

    return walk(ws)


def is_canonical(ws):
    count = len(tiled_windows(ws))
    if count > MAX_TILED:
        return True
    return workspace_signature(ws) == CANONICAL_SIGNATURES[count]


def is_managed(ws):
    """Manageable workspaces have at most 4 tiled windows and no tabs/stacks.

    Tabbed and stacked containers are an explicit user choice ($mod+w /
    $mod+s), so the daemon leaves those workspaces alone entirely.
    """
    return len(tiled_windows(ws)) <= MAX_TILED and not has_non_split_layout(ws)


# Opacity is carried as a string: formatting a float can produce "0.9299999",
# which is unreadable in a swaymsg command and splits the test expectations.
OPACITY_ACTIVE = "1.0"
OPACITY_WEAK = "0.93"
OPACITY_STRONG = "0.80"


def focused_tiled(ws):
    """The workspace's own most recently focused tiled leaf, or None.

    Prefers the real focus (`focused: true`) when it lands on a tiled window
    on this workspace.  ws["focus"] can be stale right after the daemon
    rebuilds a workspace: rebuild_commands() evacuates windows to a temporary
    workspace and moves them back, and that leaves the focus stack behind.
    Measured on headless sway 1.11: three windows aligned into
    v(h(W,W),W) with real focus on leaf 5, yet ws["focus"] was still
    [7, 9] (9 being the container holding 5 and 6) -- descending that array
    alone picked leaf 7, the wrong window.

    The `focus`-array descent below is still needed as the fallback: only one
    container in the whole tree ever carries `focused: true`, so hidden
    workspaces and workspaces on another output would have no active window
    without it, and a floating window holding the real focus must leave the
    tiled side's most recently focused window active (no tiled window has
    `focused: true` in that case, so the descent runs as before).

    ws["focus"] also lists floating children, so only ids present in "nodes"
    are followed.
    """
    for window in tiled_windows(ws):
        if window.get("focused"):
            return window

    node = ws
    # Deliberately not `while not is_leaf(node)`: is_leaf is
    # `not nodes and not floating_nodes`, so a workspace with zero tiled
    # windows and one floating window would count as non-leaf, the body
    # would run with `children == []`, and `children[0]` below would raise
    # IndexError. The inline `nodes` check only ever descends the tiled
    # side, where an empty `nodes` genuinely means "stop here".
    while node.get("nodes"):
        children = node["nodes"]
        by_id = {child["id"]: child for child in children}
        node = next((by_id[i] for i in node.get("focus") or [] if i in by_id),
                    children[0])
    return None if node is ws else node


def axis_overlap(a_start, a_size, b_start, b_size):
    """Half-open overlap: windows that merely share an edge do not overlap.

    With `gaps 0` adjacent windows sit at x=0,w=640 and x=640,w=640.  A closed
    comparison would call those overlapping and no window would ever be
    diagonal.
    """
    return a_start < b_start + b_size and b_start < a_start + a_size


def is_diagonal(active, other):
    """True when the two rectangles miss each other on both axes."""
    a, b = active["rect"], other["rect"]
    return not (axis_overlap(a["x"], a["width"], b["x"], b["width"])
                or axis_overlap(a["y"], a["height"], b["y"], b["height"]))


def opacity_for(active, window):
    if window["id"] == active["id"]:
        return OPACITY_ACTIVE
    return OPACITY_STRONG if is_diagonal(active, window) else OPACITY_WEAK


def floating_windows(ws):
    """Leaf windows under ws["floating_nodes"]."""
    found = []
    for child in ws.get("floating_nodes", []):
        if is_leaf(child):
            found.append(child)
        else:
            found.extend(tiled_windows(child))
    return found


def opacity_commands(tree):
    """Per-window opacity for every workspace, derived only from the tree.

    Unmanaged workspaces and floating windows are pushed back to opaque rather
    than left alone: opacity is per-window state that survives both a reload
    and the window moving, so a stale value would otherwise stick around after
    a workspace drops out of management or a tile is floated.
    """
    commands = []
    for _output, ws in workspaces(tree):
        active = focused_tiled(ws) if is_managed(ws) else None
        for window in tiled_windows(ws):
            value = opacity_for(active, window) if active else OPACITY_ACTIVE
            commands.append(f"[con_id={window['id']}] opacity {value}")
        for window in floating_windows(ws):
            commands.append(f"[con_id={window['id']}] opacity {OPACITY_ACTIVE}")
    return commands


def reset_opacity_commands(tree):
    """Hand every window back opaque, for when the daemon stops managing."""
    return [f"[con_id={window['id']}] opacity {OPACITY_ACTIVE}"
            for _output, ws in workspaces(tree)
            for window in tiled_windows(ws) + floating_windows(ws)]


def outputs(tree):
    return [n for n in tree.get("nodes", [])
            if n.get("type") == "output" and n.get("name") != "__i3"]


def workspaces(tree):
    """[(output_name, workspace_node)] for real, non-internal workspaces."""
    found = []
    for output in outputs(tree):
        for ws in output.get("nodes", []):
            if ws.get("type") == "workspace" and ws.get("name") not in SKIP_WORKSPACES:
                found.append((output["name"], ws))
    return found


def rebuild_commands(ids):
    """Commands that rebuild a workspace into the canonical form for len(ids).

    Never issues `focus`: `[con_id=X] focus` switches the visible workspace,
    which would yank the user around whenever a hidden workspace is aligned.
    Insertion points are controlled with marks instead.

    The first window is never evacuated: emptying a workspace destroys it, and
    it could come back on a different output.
    """
    if len(ids) < 2:
        return []

    first = ids[0]
    commands = [f"[con_id={first}] mark --add {MARK_A}"]
    commands += [f"[con_id={i}] move container to workspace {TMP_WORKSPACE}"
                 for i in ids[1:]]

    commands.append(f"[con_id={first}] splith")
    commands.append(f"[con_id={ids[1]}] move container to mark {MARK_A}")

    if len(ids) >= 3:
        third = ids[2]
        commands.append(f"[con_id={third}] move container to mark {MARK_A}")
        commands.append(f"[con_id={third}] move down")

    if len(ids) >= 4:
        third = ids[2]
        commands.append(f"[con_id={third}] mark --add {MARK_C}")
        commands.append(f"[con_id={third}] splith")
        commands.append(f"[con_id={ids[3]}] move container to mark {MARK_C}")
        commands.append(f"[con_id={third}] unmark {MARK_C}")

    commands.append(f"[con_id={first}] unmark {MARK_A}")
    return commands


def align_commands(tree):
    """Commands to bring every manageable workspace to its canonical form."""
    commands = []
    for _output, ws in workspaces(tree):
        if not is_managed(ws) or is_canonical(ws):
            continue
        commands.extend(rebuild_commands([w["id"] for w in tiled_windows(ws)]))
    return commands


def overflow_target(tree, current_num, current_output):
    """The workspace number a 5th window should be pushed to, or None.

    Searches forward from current_num + 1 so the landing spot matches the
    spatial intuition of "pushed into the next workspace".  Never goes past
    MAX_WORKSPACE: workspaces above 10 have no keybinding, so a window sent
    there would be hard to get back to.
    """
    known = {}
    for output_name, ws in workspaces(tree):
        num = ws.get("num", -1)
        if num > 0:
            known[num] = (output_name, ws)

    for num in range(current_num + 1, MAX_WORKSPACE + 1):
        if num not in known:
            return num
        output_name, ws = known[num]
        if output_name != current_output:
            continue
        if len(tiled_windows(ws)) < MAX_TILED:
            return num
    return None


def overflow_commands(tree, new_window_id):
    """Push a just-opened 5th window to the next workspace, focus following.

    Fires only when the window makes the count exactly MAX_TILED + 1.  At six
    or more the workspace is already unmanaged -- the user put those windows
    there deliberately, so leave it alone.
    """
    for output_name, ws in workspaces(tree):
        window_ids = [w["id"] for w in tiled_windows(ws)]
        if new_window_id not in window_ids:
            continue
        if len(window_ids) != MAX_TILED + 1:
            return []
        num = ws.get("num", -1)
        if num <= 0:
            return []
        target = overflow_target(tree, num, output_name)
        if target is None:
            return []
        return [
            f"[con_id={new_window_id}] move container to workspace number {target}",
            f"workspace number {target}",
        ]
    return []


def plan(tree, new_window_id=None):
    """Commands to issue for one event.

    The event only tells us to look; the tree is the source of truth.  That
    keeps the daemon idempotent: our own commands generate more events, and an
    already-canonical tree yields an empty command list, so it converges.

    new_window_id is the only piece of event data that matters -- the tree
    alone cannot tell which of five windows just arrived.

    Opacity is the last resort, never mixed into the same batch as a rebuild:
    rebuilding changes every rectangle, so opacity derived from the same
    snapshot would be assigned from stale coordinates.  The rebuild emits
    window::move, and the follow-up event applies opacity to the settled tree.
    """
    if new_window_id is not None:
        pushed = overflow_commands(tree, new_window_id)
        if pushed:
            return pushed
    aligned = align_commands(tree)
    if aligned:
        return aligned
    return opacity_commands(tree)


# ---------------------------------------------------------------------------
# IO layer.  Everything below talks to sway or the OS.
# ---------------------------------------------------------------------------

# focus and fullscreen_mode are watched for opacity only; neither changes the
# tree structure, and neither can trigger the overflow path: new_window_id is
# only set in main() when the event's change is "new".
WATCHED_CHANGES = ("new", "close", "move", "floating", "focus",
                   "fullscreen_mode")
enabled = True


def log(message):
    print(f"sway-grid: {message}", file=sys.stderr, flush=True)


def notify(message):
    """Best-effort desktop notification; silent when no daemon is installed."""
    try:
        subprocess.run(["notify-send", "-a", "sway-grid", message],
                       check=False, capture_output=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass


def swaymsg(*args):
    proc = subprocess.run(["swaymsg", "--raw", *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"swaymsg {args}: {proc.stderr.strip()}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def get_tree():
    return swaymsg("-t", "get_tree")


def apply(commands):
    """Send a batch as one swaymsg call.

    Chaining with ';' keeps sway from rendering the half-built intermediate
    states, and sway resets criteria at each ';' so the selectors stay
    independent.
    """
    if not commands:
        return
    try:
        swaymsg("; ".join(commands))
    except RuntimeError as error:
        log(f"batch failed: {error}")


def pidfile_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(runtime, "sway-grid.pid")


def kill_previous():
    """Stop an older instance so `exec_always` on reload does not stack them."""
    path = pidfile_path()
    try:
        with open(path) as handle:
            old = int(handle.read().strip())
    except (OSError, ValueError):
        return
    if old == os.getpid():
        return
    try:
        os.kill(old, signal.SIGTERM)
        log(f"stopped previous instance (pid {old})")
    except OSError:
        pass


def write_pidfile():
    with open(pidfile_path(), "w") as handle:
        handle.write(str(os.getpid()))


def handle_toggle():
    global enabled
    enabled = not enabled
    state = "ON" if enabled else "OFF"
    log(f"toggled {state}")
    notify(f"quarter grid {state}")
    if enabled:
        apply(plan(get_tree()))
    else:
        # Opacity is per-window state that survives `swaymsg reload`, so OFF
        # has to hand the windows back opaque or the look stays stuck.
        apply(reset_opacity_commands(get_tree()))


def main():
    kill_previous()
    write_pidfile()

    read_fd, write_fd = os.pipe()
    os.set_blocking(write_fd, False)
    signal.set_wakeup_fd(write_fd)
    # A handler must exist or SIGUSR1 terminates the process; the work itself
    # happens in the main loop, woken through the self-pipe.
    signal.signal(signal.SIGUSR1, lambda *_: None)

    subscriber = subprocess.Popen(
        ["swaymsg", "-t", "subscribe", "-m", '["window"]'],
        stdout=subprocess.PIPE, text=True,
    )

    apply(plan(get_tree()))
    log("started")

    try:
        while True:
            ready, _, _ = select.select([subscriber.stdout, read_fd], [], [])
            if read_fd in ready:
                os.read(read_fd, 4096)
                handle_toggle()
            if subscriber.stdout in ready:
                line = subscriber.stdout.readline()
                if not line:
                    break
                if not enabled:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("change") not in WATCHED_CHANGES:
                    continue
                new_id = None
                if event.get("change") == "new":
                    new_id = event.get("container", {}).get("id")
                try:
                    apply(plan(get_tree(), new_id))
                except RuntimeError as error:
                    log(f"event handling failed: {error}")
    finally:
        subscriber.terminate()


if __name__ == "__main__":
    main()
