"""S7 demo: S4's demo package plus map type files (DTK50, DTK100, Vektor) with labelled fake tiles, for local
checks of the iPad app (no map data, no network, no key).

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s7_demo_package.py
Writes packages\\s7-demo\\ and packages\\s7-demo.bilo, s7-demo.dtk50.bilo, s7-demo.dtk100.bilo, s7-demo.vektor.bilo,
s7-demo.hoeje.bilo, s7-demo.lave.bilo,
and a map file of another package, packages\\s7-other.dtk100.bilo (git ignores packages\\ and *.bilo). Every tile shows
its map type, level, column and row, so a screenshot shows which type the app shows and whether it is in place.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from bilo_observator import orens_link  # noqa: E402
from s4_demo_package import make_demo  # noqa: E402

orens_link.ensure_importable()

COLOURS = {"dtk50": (255, 214, 214), "dtk100": (214, 214, 255), "vektor": (255, 255, 255),
           "hoeje": (240, 226, 196), "lave": (214, 240, 214)}
CENTRE = (695546.0, 6160361.0)          # Havdrup, as S4's demo


def _block_image(t, block):
    import numpy as np
    from PIL import Image, ImageDraw
    from bilo_observator import maptypes
    side = maptypes.BLOCK_TILES * 512
    img = Image.new("RGB", (side, side), COLOURS[t.name])
    d = ImageDraw.Draw(img)
    n = maptypes.BLOCK_TILES
    for r in range(n):
        for c in range(n):
            x, y = c * 512, r * 512
            d.rectangle([x, y, x + 511, y + 511], outline=(60, 60, 60), width=4)
            text = f"{t.label} L{t.levels[0]} {block.col * n + c}/{block.row * n + r}"
            d.text((x + 20, y + 20), text, fill=(0, 0, 0), font_size=40)
            d.text((x + 20, y + 440), text, fill=(0, 0, 0), font_size=40)
    arr = np.asarray(img)
    return arr[:, :, 0].copy() if t.kind == "vector" else arr


def _add_types(folder, names):
    from bilo_observator import maptypes
    for name in names:
        t = maptypes.TYPES[name]
        maptypes.fetch_type(folder, t, "demo-no-key", raster_block=lambda f, t_, b, k: _block_image(t_, b),
                            draw_block=lambda store, t_, b: _block_image(t_, b))


def main():
    from bilo_observator import maptypes, pack, package
    maptypes._VectorStores.get = lambda self, vb: None      # the demo draws its own Vektor tiles: nothing fetched
    out = ROOT / "packages" / "s7-demo"                      # fixed: the script removes and remakes only these
    other = ROOT / "packages" / "s7-other"
    make_demo(out, CENTRE, 4.0)
    _add_types(out, ["dtk50", "dtk100", "vektor", "hoeje", "lave"])
    s = pack.pack_package(out)
    print(f"{s.path} ({s.bytes / 1e6:.1f} MB)")
    for f in s.maps:
        print(f"{f.path} ({f.tiles} tiles, {f.bytes / 1e6:.1f} MB)")
    if other.exists():
        shutil.rmtree(other)
    make_demo(other, CENTRE, 4.0)
    m = package.read_manifest(other)
    m["created"] = "2026-12-19T09:00:00+00:00"
    (other / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    _add_types(other, ["dtk100"])
    for f in pack.pack_package(other).maps:
        print(f"{f.path} (another package)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
