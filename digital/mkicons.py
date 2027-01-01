"""breeze-dark のフォルダのうち、アクセント色で塗るものだけを暗いグレーにしたアイコンテーマを作る。

他のアイコンは breeze-dark を引き継ぐ。
"""
import configparser
import pathlib
import re
import sys

GRAY = "#4a4a4a"
src = pathlib.Path("/usr/share/icons/breeze-dark")
out = pathlib.Path(sys.argv[1])

parent = configparser.RawConfigParser()
parent.optionxform = str
parent.read(src / "index.theme")

dirs = set()
count = 0
# 小さいサイズの単色版も入れないと、親より先に大きい色付きの版が使われる。
# フォルダの別名 (mimetypes の inode-directory など) も、親より先に引けるように入れる
for f in sorted(src.glob("*/*/*.svg")):
    if not f.resolve().is_relative_to((src / "places").resolve()) and f.parent.parent.name != "places":
        continue
    if not parent.has_section(str(f.parent.relative_to(src))):
        continue
    svg = f.read_text()
    count += "ColorScheme-Accent" in svg
    # クラスを外して色を直接書く (クラスが残ると KDE がアクセント色に置き換える)
    svg = re.sub(r'<(?!style)[^>]*class="ColorScheme-Accent"[^>]*>',
                 lambda m: m.group(0).replace(' class="ColorScheme-Accent"', "").replace("currentColor", GRAY), svg)
    target = out / f.relative_to(src)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg)
    dirs.add(str(target.parent.relative_to(out)))

theme = configparser.RawConfigParser()
theme.optionxform = str
theme["Icon Theme"] = {"Name": "Kannabi Digital", "Inherits": "breeze-dark", "FollowsColorScheme": "true",
                       "Directories": ",".join(sorted(dirs))}
for d in sorted(dirs):
    theme[d] = dict(parent[d])
with (out / "index.theme").open("w") as f:
    theme.write(f, space_around_delimiters=False)
if not count:
    sys.exit(f"{src} にアクセント色のアイコンが無い")
print(count, "icons")
