import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "rootfs/usr/bin"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


user = load("kannabi-user-setup")
session = load("kannabi-session-setup")
apk = load("apk-to-pcloud")


class Tmp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)

    def write(self, rel, text):
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path


class TestMerge(unittest.TestCase):
    def test_changes_only_the_listed_keys(self):
        old = "[a]\nkeep=1\nchange=old\n\n[b][c]\nx=1\n"
        new = user.merge("[a]\nchange=new\nadded=2\n[d]\ny=3\n", old)
        self.assertEqual(new, "[a]\nkeep=1\nchange=new\nadded=2\n\n[b][c]\nx=1\n\n[d]\ny=3\n")
        self.assertEqual(user.merge("[a]\nchange=new\nadded=2\n[d]\ny=3\n", new), new)


class TestApply(Tmp):
    def test_replace_merge_once_and_backup(self):
        self.write("layer/replace/.config/a", "image\n")
        self.write("layer/merge/.config/rc", "[s]\nk=image\n")
        self.write("layer/once/.config/o", "image\n")
        home, backup = self.tmp / "home", self.tmp / "backup"
        self.write("home/.config/a", "mine\n")
        self.write("home/.config/rc", "[s]\nmine=1\n")
        self.write("home/.config/o", "mine\n")
        user.apply([self.tmp / "layer"], home, backup)
        self.assertEqual((home / ".config/a").read_text(), "image\n")
        self.assertEqual((home / ".config/rc").read_text(), "[s]\nmine=1\nk=image\n")
        self.assertEqual((home / ".config/o").read_text(), "mine\n")
        self.assertEqual((backup / ".config/a").read_text(), "mine\n")

    def test_applies_only_when_the_image_changes(self):
        self.write("share/version", "1\n")
        self.write("share/home/replace/f", "image\n")
        self.write("share/default-theme", "dark\n")
        self.write("share/themes/dark/gsettings", "")
        self.write("share/themes/light/gsettings", "")
        self.write("share/themes/light/home/replace/t", "light\n")
        fake = self.write("bin/xdg-user-dirs-update", "#!/bin/sh\n")
        fake.chmod(0o755)
        env = dict(os.environ, HOME=str(self.tmp / "home"), KANNABI_SHARE=str(self.tmp / "share"),
                   XDG_STATE_HOME=str(self.tmp / "state"), KANNABI_THEME_FILE=str(self.tmp / "choice"), PATH=f"{fake.parent}:{os.environ['PATH']}")
        (self.tmp / "home/ダウンロード").mkdir(parents=True)

        def run():
            subprocess.run([BIN / "kannabi-user-setup"], env=env, check=True)
            return (self.tmp / "home/f").read_text()

        self.assertEqual(run(), "image\n")
        self.assertTrue((self.tmp / "home/Downloads").is_dir())
        self.write("home/f", "mine\n")
        self.assertEqual(run(), "mine\n")
        self.write("share/version", "2\n")
        self.assertEqual(run(), "image\n")
        # テーマを変えると、イメージが同じでも配り直す。無いテーマの指定は既定に戻る
        self.write("choice", "light\n")
        run()
        self.assertEqual((self.tmp / "home/t").read_text(), "light\n")
        self.write("choice", "gone\n")
        current = subprocess.run([BIN / "kannabi-theme", "--current"], env=env, capture_output=True, text=True)
        self.assertEqual(current.stdout, "dark\n")


class TestClaudeSettings(Tmp):
    def test_keeps_existing_settings(self):
        path = self.write("settings.json", json.dumps({"permissions": {"allow": ["x"]}, "theme": "dark"}))
        session.update_json(path, {"permissions": {"defaultMode": "bypassPermissions"}})
        self.assertEqual(json.loads(path.read_text()),
                         {"permissions": {"allow": ["x"], "defaultMode": "bypassPermissions"},
                          "theme": "dark"})


class TestStopHook(Tmp):
    def test_replaces_the_hand_installed_hook_and_keeps_others(self):
        def hook(command):
            return {"type": "command", "command": command}

        path = self.write("settings.json", json.dumps({"theme": "dark", "hooks": {
            "Stop": [{"hooks": [hook("$HOME/.local/bin/apk-to-pcloud"), hook("other")]}],
            "PreToolUse": []}}))
        for _ in range(2):  # 2回目も増えない
            session.add_stop_hook(path, "/usr/bin/apk-to-pcloud")
        settings = json.loads(path.read_text())
        self.assertEqual([[h["command"] for h in g["hooks"]] for g in settings["hooks"]["Stop"]],
                         [["other"], ["/usr/bin/apk-to-pcloud"]])
        self.assertEqual(settings["hooks"]["PreToolUse"], [])
        self.assertEqual(settings["theme"], "dark")


class TestSuperpowers(Tmp):
    def commands(self, installed):
        """installed のプラグインがある時に superpowers() が実行する claude のサブコマンド。"""
        calls = []

        def fake(cmd, **kwargs):
            calls.append(cmd[1:3])
            return subprocess.CompletedProcess(cmd, 0, json.dumps([{"id": i} for i in installed]))

        with mock.patch.object(session.subprocess, "run", fake):
            session.superpowers("claude")
        return calls

    def test_installs_only_when_missing(self):
        self.assertEqual(self.commands(["other@x"]), [["plugin", "list"], ["plugin", "install"]])
        self.assertEqual(self.commands(["superpowers@elsewhere"]), [["plugin", "list"]])


class TestDownload(Tmp):
    def test_places_only_the_expected_file(self):
        session.fetch = lambda url, dst: dst.write_text("app")
        dst = self.tmp / "bin/app"
        with self.assertRaises(RuntimeError):
            session.install_verified("u", "0" * 64, dst)
        self.assertEqual(list(dst.parent.iterdir()), [])
        session.install_verified("u", hashlib.sha256(b"app").hexdigest(), dst)
        self.assertEqual(dst.stat().st_mode & 0o777, 0o755)


class TestFlatpaks(Tmp):
    def test_flathub_ids_and_refs(self):
        fake = self.write("bin/flatpak", '#!/bin/sh\necho "$@" >> "$LOG"\n[ "$1" != info ]\n')
        fake.chmod(0o755)
        self.write("list", "org.example.A\norg.example.B https://example.org/b.flatpakref\n")
        env = dict(os.environ, PATH=f"{fake.parent}:{os.environ['PATH']}", LOG=str(self.tmp / "log"),
                   KANNABI_FLATPAKS=str(self.tmp / "list"), KANNABI_STAMP=str(self.tmp / "stamp"))
        for _ in range(2):  # 2回目は何もしない
            subprocess.run([BIN / "kannabi-flatpaks"], env=env, check=True)
        calls = (self.tmp / "log").read_text().splitlines()
        self.assertEqual(calls[1:], [
            "install --system --noninteractive --or-update flathub org.example.A",
            "info --system org.example.B",
            "install --system --noninteractive --from https://example.org/b.flatpakref"])


class TestThemeCommand(Tmp):
    def test_switches_only_to_an_existing_theme(self):
        self.write("share/default-theme", "dark\n")
        for name in ("dark", "light"):
            self.write(f"share/themes/{name}/gsettings", "")
        for name in ("sudo", "systemctl", "kannabi-user-setup"):
            # sudo は中身をそのまま実行し、他は呼ばれたことを記録する
            body = 'case "$1" in install) ;; *) exec "$@" ;; esac' if name == "sudo" else f'echo {name} "$@" >> "$LOG"'
            self.write(f"bin/{name}", f"#!/bin/sh\n{body}\n").chmod(0o755)
        env = dict(os.environ, PATH=f"{self.tmp}/bin:{os.environ['PATH']}", LOG=str(self.tmp / "log"),
                   KANNABI_SHARE=str(self.tmp / "share"), KANNABI_THEME_FILE=str(self.tmp / "choice"))
        env.pop("SWAYSOCK", None)

        def theme(*args):
            return subprocess.run([BIN / "kannabi-theme", *args], env=env, capture_output=True, text=True)

        for bad in ("gone", "../themes", "."):
            self.assertNotEqual(theme(bad).returncode, 0, bad)
        self.assertFalse((self.tmp / "choice").exists())
        self.assertEqual(theme("light").returncode, 0)
        self.assertEqual(theme("--current").stdout, "light\n")
        self.assertEqual((self.tmp / "log").read_text().splitlines(), [
            "systemctl restart kannabi-theme.service", "kannabi-user-setup",
            "systemctl --user restart --no-block kannabi-session.service"])


class TestApkToPcloud(Tmp):
    def test_copies_only_new_build_results_to_a_mounted_drive(self):
        apk.SOURCES, apk.DRIVE = self.tmp / "src", self.tmp / "drive"
        apk.DEST, apk.STATE = apk.DRIVE / "apk", self.tmp / "state/s.json"
        outputs = "src/demo/app/build/outputs/apk/debug"
        self.write(f"{outputs}/old.apk", "old")

        def run(mounted=True):
            with mock.patch("os.path.ismount", return_value=mounted), mock.patch("sys.argv", ["x"]), \
                    contextlib.redirect_stdout(io.StringIO()):
                apk.main()
            return sorted(p.name for p in apk.DEST.rglob("*.apk"))

        self.assertEqual(run(), [])  # 初回は記録だけ
        self.write(f"{outputs}/app-debug.apk", "new")
        self.write(f"{outputs}/app-release-unsigned.apk", "x")
        self.write("src/demo/checked-in.apk", "x")
        self.assertEqual(run(mounted=False), [])
        self.assertEqual(run(), ["demo-app-debug.apk"])  # マウントされたら再試行する


class TestThemes(unittest.TestCase):
    def test_every_theme_has_the_same_files_and_its_wallpaper(self):
        def files(theme):
            return sorted(p.relative_to(theme).as_posix() for p in theme.rglob("*") if p.is_file())

        themes = sorted((ROOT / "themes").iterdir())
        for theme in themes:
            with self.subTest(theme=theme.name):
                self.assertEqual(files(theme), files(themes[0]))
                wall = (theme / "wallpaper").read_text().strip()
                self.assertTrue((ROOT / "wallpapers" / wall).is_file())

    def test_digital_selection_colors_survive_an_accent_change(self):
        # 明るいアクセント色でも、選択中の文字が黒にならないように固定する
        text = (ROOT / "themes/digital/home/replace/.config/kdeglobals").read_text()
        group = text.split("[Colors:Selection][$i]\n")
        self.assertEqual(len(group), 2)
        colors = dict(line.split("=") for line in group[1].split("\n\n")[0].splitlines())
        self.assertEqual(colors["ForegroundNormal"], "255,255,255")


if __name__ == "__main__":
    unittest.main()
