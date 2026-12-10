"""Command line of the prep app: `python -m bilo_observator <command>`. Thin layer; no fetch or image logic here."""
import argparse
import signal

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


_stop = {"asked": False}


def _stop_requested():
    """True after Ctrl+C: the fetch stops after the current tile, the objects after the current block."""
    return _stop["asked"]


def _on_ctrl_c(signum, frame):
    if _stop["asked"]:                  # a second Ctrl+C stops at once
        raise KeyboardInterrupt
    _stop["asked"] = True
    print("\nStopping after the current tile (Ctrl+C again to stop at once) ...", flush=True)


def _api_key():
    """The Datafordeler key through O-Rens's key helper, or None. The key is never printed."""
    from orens import keystore
    try:
        key, _source = keystore.current_key()
    except OSError:                     # KeyStoreError: no Windows Credential Manager, or it refused
        return None
    return key or None


def _duration(seconds):
    s = int(round(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _print_progress(p):
    rate = p.fetched / p.seconds * 60 if p.seconds > 0 else 0.0
    left = (p.total - p.done) / rate * 60 if rate > 0 else None
    print(f"{p.done:,}/{p.total:,} tiles, {p.bytes / 1e6:,.1f} MB, {rate:,.0f} tiles/min, "
          f"about {_duration(left) if left is not None else '?'} left", flush=True)


def _fetch(args):
    try:
        orens_link.ensure_importable()
    except ImportError as e:
        print(f"Error: O-Rens: not usable ({e})")
        return 2
    from orens.fetch import FetchError

    from . import package, tilegrid
    try:
        if args.centre is not None:
            bbox = tilegrid.bbox_from_centre(args.centre[0], args.centre[1], args.size_km)
        else:
            bbox = tuple(args.bbox)
        bbox = tilegrid.checked_area(bbox)
        levels = tilegrid.parse_levels(args.levels)
        tilegrid.plan_tiles(bbox, levels)
    except tilegrid.AreaError as e:
        print(f"Error: {e}")
        return 2
    key = _api_key()
    if not key:
        print("Error: no Datafordeler API key found. Save it in Bilo-Kort (the same key is used), or set your key "
              "variable for this command as you do for O-Rens.")
        return 2
    _stop["asked"] = False
    old_handler = signal.signal(signal.SIGINT, _on_ctrl_c)
    try:
        s = package.fetch_package(args.out, bbox, levels, key, progress=_print_progress,
                                  stop=lambda: _stop_requested())
    except (tilegrid.AreaError, package.PackageError) as e:
        print(f"Error: {e}")
        return 2
    except FetchError as e:
        print(f"Fetch stopped: {e}\nWhat is fetched is kept; run the same command again to continue.")
        return 1
    except OSError as e:
        print(f"Fetch stopped: could not write the package ({e.strerror or e}).\n"
              "What is fetched is kept; run the same command again to continue.")
        return 1
    except KeyboardInterrupt:
        print("Stopped. What is fetched is kept; run the same command again to continue.")
        return 3
    finally:
        signal.signal(signal.SIGINT, old_handler)
    summary = (f"{s.total:,} tiles ({s.fetched:,} fetched now, {s.reused:,} already there), "
               f"{s.bytes / 1e6:,.1f} MB. Time: {_duration(s.seconds)}")
    if not s.complete:
        print(f"Stopped: {s.reused + s.fetched:,} of {summary}\nRun the same command again to continue.")
        return 3
    print(f"Done: {summary}\nPackage: {args.out}")
    return 0


def _print_objects_progress(p):
    left = (p.total - p.done) * p.seconds / p.done if p.done else None
    print(f"{p.done:,}/{p.total:,} blocks, about {_duration(left) if left is not None else '?'} left", flush=True)


def _objects(args):
    try:
        orens_link.ensure_importable()
    except ImportError as e:
        print(f"Error: O-Rens: not usable ({e})")
        return 2
    from . import objects, objindex
    _stop["asked"] = False
    old_handler = signal.signal(signal.SIGINT, _on_ctrl_c)
    try:
        s = objects.build_objects(args.package, progress=_print_objects_progress, stop=lambda: _stop_requested())
    except (objects.ObjectsError, objindex.IndexError_) as e:
        print(f"Error: {e}")
        return 2
    except OSError as e:
        print(f"Stopped: could not write the objects ({e.strerror or e}).\n"
              "Finished blocks are kept; run the same command again to continue.")
        return 1
    except KeyboardInterrupt:
        print("Stopped. Finished blocks are kept; run the same command again to continue.")
        return 3
    finally:
        signal.signal(signal.SIGINT, old_handler)
    if not s.complete:
        print(f"Stopped after {s.done:,} of {s.blocks:,} blocks. Run the same command again to continue.")
        return 3
    print(f"Done: {s.objects:,} objects, {s.bytes / 1e6:,.1f} MB. Time: {_duration(s.seconds)}")
    for name, n in s.per_type.items():
        print(f"  {name}: {n:,}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="bilo_observator", description="Bilo-observatør prep app (race packages).")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check-orens", help="check that O-Rens can be imported and is at the expected commit")
    c.set_defaults(func=_check_orens)
    f = sub.add_parser("fetch", help="fetch the Kort25 map tiles of a race area into a race package folder",
                       description="Fetch the Kort25 map tiles of a race area (EPSG:25832, metres) into a race "
                                   "package folder. Stop with Ctrl+C; the same command continues later.")
    area = f.add_mutually_exclusive_group(required=True)
    area.add_argument("--centre", nargs=2, type=float, metavar=("EAST", "NORTH"), help="centre of a square area")
    area.add_argument("--bbox", nargs=4, type=float, metavar=("MINX", "MINY", "MAXX", "MAXY"), help="the area")
    f.add_argument("--size-km", type=float, default=100.0, help="side of the square around --centre (default 100)")
    f.add_argument("--levels", default="0-5", help="Kort25 levels, e.g. 0-5 (default) or 3-5")
    f.add_argument("--out", required=True, help="the race package folder (new, or one to continue)")
    f.set_defaults(func=_fetch)
    o = sub.add_parser("objects", help="find the map objects of a fetched race package (offline)",
                       description="Find the map objects (trees, hedges, streams, paths, contours, buildings, area "
                                   "corners, ...) in a complete race package's level-0 tiles and add them to the "
                                   "package. Works offline. Stop with Ctrl+C; the same command continues later.")
    o.add_argument("--package", required=True, help="the race package folder (fetched completely)")
    o.set_defaults(func=_objects)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)
