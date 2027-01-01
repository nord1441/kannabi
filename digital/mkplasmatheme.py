"""default の tasks.svgz から、選択と hover を上のバーだけにした Plasma テーマを作る。"""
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
(out / "metadata.json").write_text(json.dumps({"KPlugin": {"Id": out.name, "Name": "Kannabi Digital", "Version": "1.0"}, "X-Plasma-API": "5.0"}, indent=2) + "\n")
