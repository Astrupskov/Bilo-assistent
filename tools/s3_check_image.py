"""S3 check image: the map objects of a race package drawn over its level-0 tiles, as a PNG in out/.

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s3_check_image.py packages\\<name> [--cell I J] [--cells 3] [--types Sti Skov]
    .\\env\\Scripts\\python.exe tools\\s3_check_image.py --crop havdrup_native_600
--cell is the north-west cell (a level-0 tile, 640 m) counted from the package's north-west corner (default: the
middle of the package). --crop builds a small package in out\\s3\\ from one of O-Rens's real test crops
(../O-Rens/tests/data/crops, read only), finds its objects, and draws them. Reads only the package; no network, no key.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))

from bilo_observator import orens_link  # noqa: E402

MPP, TILE = 1.25, 512


def _crop_package(name):
    """A package in out/s3/crop_<name>/ holding the crop at its true place on the tile grid (white around it)."""
    import json

    import numpy as np
    from PIL import Image

    from bilo_observator.objects import build_objects
    crops = orens_link.orens_path() / "tests" / "data" / "crops"
    img = np.array(Image.open(crops / f"{name}.png").convert("RGB"))
    wf = (crops / f"{name}.pgw").read_text(encoding="utf-8").split()
    x0, y0 = float(wf[4]) - MPP / 2, float(wf[5]) + MPP / 2
    gx, gy = (x0 - 400_000) / MPP, (6_420_000 - y0) / MPP
    col0, row0 = int(gx // TILE), int(gy // TILE)
    ox, oy = int(round(gx - col0 * TILE)), int(round(gy - row0 * TILE))
    h, w = -(-(oy + img.shape[0]) // TILE) * TILE, -(-(ox + img.shape[1]) // TILE) * TILE
    canvas = np.full((h, w, 3), 255, np.uint8)
    canvas[oy:oy + img.shape[0], ox:ox + img.shape[1]] = img
    folder = ROOT / "out" / "s3" / f"crop_{name}"
    (folder / "tiles").mkdir(parents=True, exist_ok=True)     # tiles, manifest and objects are written over
    for r in range(h // TILE):
        for c in range(w // TILE):
            Image.fromarray(canvas[r * TILE:(r + 1) * TILE, c * TILE:(c + 1) * TILE]).save(
                folder / "tiles" / f"kort25_L0_{col0 + c}_{row0 + r}.png")
    tx, ty = 400_000 + col0 * TILE * MPP, 6_420_000 - row0 * TILE * MPP
    area = [tx + 1, ty - h * MPP + 1, tx + w * MPP - 1, ty - 1]
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "complete": True, "crs": "EPSG:25832",
                                                       "series": "kort25", "area": area, "levels": [0]}),
                                          encoding="utf-8")
    s = build_objects(folder, block_tiles=1)
    print(f"{name}: {s.objects:,} objects: " + ", ".join(f"{k} {v}" for k, v in s.per_type.items() if v))
    return folder


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("package", nargs="?", help="the race package folder")
    p.add_argument("--crop", help="build a package from an O-Rens test crop (e.g. havdrup_native_600) and draw it")
    p.add_argument("--cell", nargs=2, type=int, metavar=("I", "J"), help="north-west cell to draw")
    p.add_argument("--cells", type=int, default=3, help="cells on each side (default 3, 1.9 km)")
    p.add_argument("--scale", type=int, default=2, help="screen pixels per map pixel (default 2)")
    p.add_argument("--types", nargs="+", help="only these object types (Danish names)")
    args = p.parse_args(argv)
    if bool(args.package) == bool(args.crop):
        p.error("give a package folder or --crop")
    orens_link.ensure_importable()
    from PIL import Image

    from bilo_observator.objimage import ImageError, objects_image
    from bilo_observator.objindex import IndexError_, read_index
    folder = _crop_package(args.crop) if args.crop else Path(args.package)
    try:
        g = read_index(folder / "objects").grid
        i, j = args.cell or (max(0, g.cols // 2 - args.cells // 2), max(0, g.rows // 2 - args.cells // 2))
        if args.crop:
            i, j = 0, 0
        img = objects_image(folder, i, j, args.cells, args.cells, args.scale, args.types)
    except (ImageError, IndexError_) as e:
        print(f"Error: {e}")
        return 2
    suffix = "_".join(t.replace("/", "-") for t in args.types) if args.types else "all"
    out = ROOT / "out" / f"s3_{folder.resolve().name}_{i}_{j}_{suffix}.png"
    out.parent.mkdir(exist_ok=True)
    Image.fromarray(img).save(out)
    print(f"{out}: {img.shape[1]:,} x {img.shape[0]:,} px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
