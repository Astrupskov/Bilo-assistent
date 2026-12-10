"""S1 check image: one level of a race package joined into one PNG in out/ (missing tiles are red).

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s1_overview.py packages\\<name> [--level 5]
Writes out\\s1_<name>_L<level>.png. Reads only the package; no network, no key.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))

from bilo_observator import orens_link  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("package", help="the race package folder")
    p.add_argument("--level", type=int, default=5, help="Kort25 level (default 5, the coarsest)")
    args = p.parse_args(argv)
    orens_link.ensure_importable()
    from PIL import Image

    from bilo_observator.overview import overview_image
    from bilo_observator.package import PackageError
    try:
        img, found, missing = overview_image(args.package, args.level)
    except PackageError as e:
        print(f"Error: {e}")
        return 2
    out = ROOT / "out" / f"s1_{Path(args.package).resolve().name}_L{args.level}.png"
    out.parent.mkdir(exist_ok=True)
    Image.fromarray(img).save(out)
    print(f"{out}: {img.shape[1]:,} x {img.shape[0]:,} px, {found:,} tiles, {missing:,} missing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
