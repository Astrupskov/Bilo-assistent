"""S4 demo package: a small fake race package with numbered tiles, packed into one .bilo file, for local checks of
the iPad app (no map data, no network, no key).

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s4_demo_package.py [--size-km 4] [--centre 695546 6160361]
Writes packages\\s4-demo\\ (the folder) and packages\\s4-demo.bilo (git ignores packages\\). Every tile shows its
level, column and row, so a screenshot shows whether the app puts each tile in the right place. The default centre
is near Havdrup (55.55 N, 12.10 E).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))

from bilo_observator import orens_link  # noqa: E402

LEVEL_COLOURS = {0: (255, 244, 214), 1: (222, 239, 255), 2: (226, 247, 222), 3: (246, 226, 246),
                 4: (255, 232, 222), 5: (236, 236, 236)}


def make_demo(out, centre, size_km):
    orens_link.ensure_importable()
    from orens.fetch.tiles import GRID_ORIGIN, TILE_PX, TileKey
    from PIL import Image, ImageDraw

    from bilo_observator.tilegrid import KORT25_LEVELS, SERIES, bbox_from_centre, plan_tiles

    bbox = bbox_from_centre(centre[0], centre[1], size_km)
    plan = plan_tiles(bbox, KORT25_LEVELS)
    if out.exists():
        shutil.rmtree(out)
    (out / "tiles").mkdir(parents=True)
    for level, keys in plan.items():
        for key in keys:
            img = Image.new("RGB", (TILE_PX, TILE_PX), LEVEL_COLOURS[level])
            d = ImageDraw.Draw(img)
            d.rectangle([0, 0, TILE_PX - 1, TILE_PX - 1], outline=(60, 60, 60), width=3)
            for i in range(64, TILE_PX, 64):
                d.line([(i, 0), (i, TILE_PX)], fill=(200, 200, 200))
                d.line([(0, i), (TILE_PX, i)], fill=(200, 200, 200))
            text = f"L{level}  {key.col} / {key.row}"
            d.text((20, 20), text, fill=(0, 0, 0), font_size=36)
            d.text((20, TILE_PX - 60), text, fill=(0, 0, 0), font_size=36)
            img.save(out / "tiles" / key.file_name)
    total = sum(len(v) for v in plan.values())
    manifest = {
        "format": 1, "created": "2026-12-18T12:00:00+00:00", "complete": True, "crs": "EPSG:25832",
        "series": SERIES, "area": list(bbox), "levels": sorted(plan),
        "grid": {"origin": list(GRID_ORIGIN), "tile_px": TILE_PX,
                 "metres_per_pixel": {str(k): TileKey(SERIES, k, 0, 0).mpp for k in sorted(plan)}},
        "tiles": {"total": total, "per_level": {str(k): len(v) for k, v in plan.items()}},
        "bytes": sum(p.stat().st_size for p in (out / "tiles").iterdir()), "fetch_seconds": 0.0,
        "prep_version": "s4-demo", "orens_commit": None,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return total


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--size-km", type=float, default=4.0)
    p.add_argument("--centre", type=float, nargs=2, default=(695546.0, 6160361.0), metavar=("EAST", "NORTH"))
    args = p.parse_args(argv)
    out = ROOT / "packages" / "s4-demo"     # fixed: the script removes and remakes only this folder
    total = make_demo(out, args.centre, args.size_km)
    from bilo_observator import pack
    s = pack.pack_package(out)
    print(f"{total} tiles; {s.path} ({s.bytes / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
