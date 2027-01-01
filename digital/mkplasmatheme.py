"""選択を塗りつぶさない Plasma テーマを作る。

tasks.svgz は default のものから、選択と hover を上のバーだけにする。
viewitem.svgz (ランチャーやポップアップの一覧) は、Qt の一覧と同じ赤い枠の絵を描く。
"""
import gzip, json, pathlib, re, sys
src = "/usr/share/plasma/desktoptheme/default/widgets/tasks.svgz"
out = pathlib.Path(sys.argv[1])
svg = gzip.open(src, "rt").read()
hidden = re.compile(r'<(?:g|path|rect)\b[^>]*?\bid="(?:(?:north|south|east|west)-)?(focus|hover)-(center|left|right|bottom|bottomleft|bottomright|topleft|topright|top)"[^>]*>')
def edit(m):
    tag, kind, part = m.group(0), m.group(1), m.group(2)
    if part == "top":
        if kind == "focus":
            return tag
        opacity = "0.45"
    else:
        opacity = "0"
    tag = re.sub(r'\sopacity="[^"]*"', "", tag)
    return re.sub(r'(\sid="[^"]*")', rf'\1 opacity="{opacity}"', tag)
svg, n = hidden.subn(edit, svg)
# Plasma の更新で部品の名前が変わったら、ビルドを止める
if not n:
    sys.exit(f"{src} に対象の部品が無い")
print(n, "elements")
(out / "widgets").mkdir(parents=True, exist_ok=True)
with gzip.open(out / "widgets/tasks.svgz", "wt") as f:
    f.write(svg)


# 枠の角の半径と太さ。kannabistyle.cpp の outline() に合わせる
R, W = 5, 1.25
HOVER = 'class="ColorScheme-Text" fill="currentColor" fill-opacity="0.08"'
LINE = 'class="ColorScheme-Highlight" fill="currentColor"'


def frame(prefix, x, line, fill):
    """prefix の9分割の部品を返す。line は枠を描くか、fill は内側を薄く塗るか。"""
    mid = 20
    inner = R - W
    parts = {
        # 名前: 左上の位置、大きさ、枠の形、塗る形
        "topleft": (0, 0, R, R, f"M0 {R}A{R} {R} 0 0 1 {R} 0V{W}A{inner} {inner} 0 0 0 {W} {R}Z", f"M{W} {R}A{inner} {inner} 0 0 1 {R} {W}V{R}Z"),
        "top": (R, 0, mid, R, f"M0 0H{mid}V{W}H0Z", f"M0 {W}H{mid}V{R}H0Z"),
        "topright": (R + mid, 0, R, R, f"M0 0A{R} {R} 0 0 1 {R} {R}H{inner}A{inner} {inner} 0 0 0 0 {W}Z", f"M0 {W}A{inner} {inner} 0 0 1 {inner} {R}H0Z"),
        "left": (0, R, R, mid, f"M0 0H{W}V{mid}H0Z", f"M{W} 0H{R}V{mid}H{W}Z"),
        "center": (R, R, mid, mid, "", f"M0 0H{mid}V{mid}H0Z"),
        "right": (R + mid, R, R, mid, f"M{inner} 0H{R}V{mid}H{inner}Z", f"M0 0H{inner}V{mid}H0Z"),
        "bottomleft": (0, R + mid, R, R, f"M0 0H{W}A{inner} {inner} 0 0 0 {R} {inner}V{R}A{R} {R} 0 0 1 0 0Z", f"M{W} 0H{R}V{inner}A{inner} {inner} 0 0 1 {W} 0Z"),
        "bottom": (R, R + mid, mid, R, f"M0 {inner}H{mid}V{R}H0Z", f"M0 0H{mid}V{inner}H0Z"),
        "bottomright": (R + mid, R + mid, R, R, f"M{inner} 0H{R}A{R} {R} 0 0 1 0 {R}V{inner}A{inner} {inner} 0 0 0 {inner} 0Z", f"M0 0H{inner}A{inner} {inner} 0 0 1 0 {inner}Z"),
    }
    out = []
    for name, (px, py, w, h, edge, area) in parts.items():
        body = f'<rect width="{w}" height="{h}" fill="none"/>'
        if fill:
            body += f'<path {HOVER} d="{area}"/>'
        if line and edge:
            body += f'<path {LINE} d="{edge}"/>'
        out.append(f'<g id="{prefix}-{name}" transform="translate({x + px} {py})">{body}</g>')
    return "".join(out)


def viewitem():
    style = ('<style id="current-color-scheme" type="text/css">'
             ".ColorScheme-Text{color:#fcfcfc}.ColorScheme-Highlight{color:#e2231a}</style>")
    # Plasma の一覧は、キーボードやマウスの位置の項目を hover で描くので、hover も赤い枠にする
    states = [("normal", False, False), ("hover", True, False), ("selected", True, False), ("selected+hover", True, True)]
    body = "".join(frame(name, i * 40, line, fill) for i, (name, line, fill) in enumerate(states))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="160" height="30">{style}{body}</svg>'


with gzip.open(out / "widgets/viewitem.svgz", "wt") as f:
    f.write(viewitem())

# 押し込んだボタン (ポップアップのピン留めなど) は、枠の部品に塗りが含まれるので、枠だけの絵に差し替える
button = gzip.open("/usr/share/plasma/desktoptheme/default/widgets/button.svgz", "rt").read()
pressed = ("pressed", "toolbutton-pressed")
button, n = re.subn(r'\bid="((?:toolbutton-)?pressed-(?:center|top|left|right|bottom|topleft|topright|bottomleft|bottomright))"', r'id="unused-\1"', button)
if n != 18:
    sys.exit(f"button.svgz の押した状態の部品が {n} 個 (18個のはず)")
frames = "".join(frame(name, i * 40, True, False) for i, name in enumerate(pressed))
button = button[:button.rindex("</svg>")] + frames + "</svg>"
with gzip.open(out / "widgets/button.svgz", "wt") as f:
    f.write(button)
(out / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": out.name, "Name": "Kannabi Digital", "Version": "1.0"}, "X-Plasma-API": "5.0"}, indent=2) + "\n")
