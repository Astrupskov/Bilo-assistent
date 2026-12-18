"""S2 check image: the intersections of a race package drawn over its level-0 Kort25 tiles, into out/.

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s2_check_image.py packages\\<name> --centre EAST NORTH [--size-m 2000]
Writes out\\s2_<name>_<east>_<north>.png. Reads only the package (after `intersections` has run); no network, no key.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))

from bilo_observator import orens_link  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("package", help="the race package folder")
    p.add_argument("--centre", nargs=2, type=float, required=True, metavar=("EAST", "NORTH"))
    p.add_argument("--size-m", type=float, default=2000.0, help="side of the picture in metres (default 2000)")
    args = p.parse_args(argv)
    orens_link.ensure_importable()
    from PIL import Image

    from bilo_observator import intersections, roads, tilegrid
    from bilo_observator.checkimage import check_image
    from bilo_observator.package import PackageError, read_manifest
    folder = Path(args.package)
    try:
        area = tilegrid.checked_area(read_manifest(folder).get("area"))
        doc = json.loads((folder / intersections.FILE).read_text(encoding="utf-8"))
        points = [intersections.Intersection(float(x), float(y), int(a)) for x, y, a in doc["points"]]
        kept = [r for r in roads.read_roads(folder, area) if intersections.kept(r)]
        e, n = args.centre
        img = check_image(folder, e, n, args.size_m, points, kept)
    except (OSError, ValueError, KeyError, TypeError) as err:      # PackageError, RoadsError, AreaError: ValueError
        print(f"Error: {err}")
        return 2
    out = ROOT / "out" / f"s2_{folder.resolve().name}_{e:.0f}_{n:.0f}.png"
    out.parent.mkdir(exist_ok=True)
    Image.fromarray(img).save(out)
    inside = sum(1 for p in points if abs(p.x - e) <= args.size_m / 2 and abs(p.y - n) <= args.size_m / 2)
    print(f"{out}: {img.shape[1]:,} x {img.shape[0]:,} px, {inside:,} intersections shown")
    return 0


if __name__ == "__main__":
    sys.exit(main())
