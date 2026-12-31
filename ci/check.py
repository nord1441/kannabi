#!/usr/bin/python3
"""ビルド中のイメージで、焼き込んだ設定が参照するものが揃っているかを調べる。

Fedora や Plasma の更新で名前や場所が変わると、ビルドは通るのにデスクトップが崩れるので、
ここでビルドを止める。問題を全部挙げてから失敗する。
"""
import configparser
import os
import pathlib
import pwd
import re
import shutil
import subprocess
import sys
import tempfile

SHARE = pathlib.Path("/usr/share/kannabi")
ROOTFS = pathlib.Path(__file__).resolve().parents[1] / "rootfs"

# 設定やスクリプトが名前で呼ぶもの
COMMANDS = """sway swaymsg swaybg swayidle swaylock waybar rofi foot dunst fcitx5 grimshot wl-paste clipman
pavucontrol playerctl brightnessctl jq tmux flatpak gsettings busctl loginctl curl
xdg-user-dirs-update Xorg enlightenment_start terminology plasma-apply-wallpaperimage fusermount rpm-ostree""".split()

FILES = """/usr/share/wayland-sessions/plasma.desktop
/usr/share/wayland-sessions/sway.desktop
/usr/share/wayland-sessions/enlightenment-wayland.desktop
/usr/share/xsessions/enlightenment.desktop
/usr/share/xdg-desktop-portal/portals/wlr.portal
/usr/share/xdg-desktop-portal/portals/kwallet.portal
/usr/lib/systemd/system/plasmalogin.service
/usr/lib/systemd/user/plasma-plasmashell.service""".split()


def referenced_paths(files):
    """コメント以外に書かれた /usr の絶対パス。"""
    for f in files:
        try:
            text = f.read_text()
        except UnicodeDecodeError:
            continue
        for line in text.splitlines():
            if line.lstrip().startswith(("#", "//", ";")) and not line.startswith("#!"):
                continue
            for path in re.findall(r"/usr/(?:bin|libexec|lib|lib64|share)/[\w.@+/-]+", line):
                yield path.rstrip("./"), f


def kde_references(layers):
    """KDE の rc ファイルが名前で指すテーマと、その実体の場所。"""
    wanted = {
        ("plasmarc", "Theme", "name"): "/usr/share/plasma/desktoptheme/{}",
        ("kcminputrc", "Mouse", "cursorTheme"): "/usr/share/icons/{}",
        ("ksplashrc", "KSplash", "Theme"): "/usr/share/plasma/look-and-feel/{}",
        ("kwinrc", "org.kde.kdecoration2", "library"): "/usr/lib64/qt6/plugins/org.kde.kdecoration3/{}.so",
        ("kdeglobals", "General", "ColorScheme"): "/usr/share/color-schemes/{}.colors",
        ("kdeglobals", "Icons", "Theme"): "/usr/share/icons/{}",
        ("kdeglobals", "Sounds", "Theme"): "/usr/share/sounds/{}",
    }
    for f in (p for layer in layers for p in layer.rglob("*") if p.is_file()):
        keys = [(k, v) for k, v in wanted.items() if k[0] == f.name]
        styles = f.name == "kdeglobals"
        if not keys and not styles:
            continue
        ini = configparser.RawConfigParser(strict=False, delimiters=("=",))
        ini.read_string(f.read_text())
        for (_, section, key), pattern in keys:
            value = ini.get(section, key, fallback=None)
            if value:
                yield pattern.format(value), f
        widget = ini.get("KDE", "widgetStyle", fallback=None) if styles else None
        if widget:
            yield f"/usr/lib64/qt6/plugins/styles/{widget.lower()}6.so", f


def sway_config_errors(theme):
    with tempfile.TemporaryDirectory() as tmp:
        home = pathlib.Path(tmp) / "home"
        for layer in (SHARE / "home/replace", theme / "home/replace"):
            shutil.copytree(layer, home, dirs_exist_ok=True)
        # sway の実行ファイルは権限属性付きで、コンテナ内では実行できないので複製する
        sway = shutil.copyfile(shutil.which("sway"), f"{tmp}/sway")
        os.chmod(sway, 0o755)
        env = os.environ | {"HOME": str(home), "XDG_RUNTIME_DIR": tmp, "WLR_BACKENDS": "headless",
                            "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1"}
        env.pop("XDG_CONFIG_HOME", None)
        result = subprocess.run([sway, "-C"], env=env, capture_output=True, text=True)
        return [] if result.returncode == 0 else [f"sway の設定が読めない ({theme.name}):\n{result.stderr}"]


def main():
    errors = [f"コマンドが無い: {c}" for c in COMMANDS if not shutil.which(c)]
    errors += [f"ファイルが無い: {f}" for f in FILES if not os.path.exists(f)]
    themes = sorted((SHARE / "themes").iterdir())
    homes = [SHARE / "home", *themes]
    ours = [p for d in homes for p in d.rglob("*") if p.is_file() and p.stat().st_size < 1_000_000
            and p.suffix != ".png"]
    ours += [pathlib.Path("/") / p.relative_to(ROOTFS) for p in ROOTFS.rglob("*")
             if p.is_file() and "yum.repos.d" not in p.parts]
    for path, source in list(referenced_paths(ours)) + list(kde_references(homes)):
        if not os.path.exists(path):
            errors.append(f"{source} が参照する {path} が無い")
    for theme in themes:
        wallpaper = SHARE / "wallpapers" / (theme / "wallpaper").read_text().strip()
        if not wallpaper.is_file():
            errors.append(f"壁紙が無い: {wallpaper}")
    try:
        pwd.getpwnam("plasmalogin")
    except KeyError:
        errors.append("ログイン画面のユーザー plasmalogin が無い")
    for theme in themes:
        errors += sway_config_errors(theme)
    for e in sorted(set(errors)):
        print(f"check: {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
