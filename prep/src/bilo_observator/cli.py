"""Command line of the prep app: `python -m bilo_observator <command>`. Thin layer; no fetch or image logic here."""
import argparse

from . import __version__, orens_link


def _check_orens(args):
    try:
        orens_link.ensure_importable()
        from orens.fetch import tiles
    except ImportError as e:
        print(f"O-Rens: not usable ({e})")
        return 1
    s = orens_link.status()
    print(f"O-Rens folder: {s.path}")
    print(f"Expected commit: {s.expected_commit}")
    print(f"Checked-out commit: {s.actual_commit or 'unknown'}")
    print(f"Tile size: {tiles.TILE_PX} px, Kort25 levels: {list(tiles.LEVELS['kort25'])}")
    if not s.matches:
        print("Warning: O-Rens is at another commit than prep/ORENS_COMMIT; check that the prep app still works.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="bilo_observator", description="Bilo-observatør prep app (race packages).")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check-orens", help="check that O-Rens can be imported and is at the expected commit")
    c.set_defaults(func=_check_orens)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)
