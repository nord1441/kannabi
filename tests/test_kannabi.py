import hashlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "rootfs/usr/bin"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(BIN / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


user = load("kannabi-user-setup")
session = load("kannabi-session-setup")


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
        self.write("share/theme/gsettings", "")
        fake = self.write("bin/xdg-user-dirs-update", "#!/bin/sh\n")
        fake.chmod(0o755)
        env = dict(os.environ, HOME=str(self.tmp / "home"), HONDEN_SHARE=str(self.tmp / "share"),
                   XDG_STATE_HOME=str(self.tmp / "state"), PATH=f"{fake.parent}:{os.environ['PATH']}")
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


class TestClaudeSettings(Tmp):
    def test_keeps_existing_settings(self):
        path = self.write("settings.json", json.dumps({"permissions": {"allow": ["x"]}, "theme": "dark"}))
        session.update_json(path, {"permissions": {"defaultMode": "bypassPermissions"}})
        self.assertEqual(json.loads(path.read_text()),
                         {"permissions": {"allow": ["x"], "defaultMode": "bypassPermissions"},
                          "theme": "dark"})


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


if __name__ == "__main__":
    unittest.main()
