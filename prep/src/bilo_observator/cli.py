"""Command line of the prep app: `python -m bilo_observator <command>`. Thin layer; no fetch or image logic here."""
import argparse
import signal
import sqlite3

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
    print("\nStopping after the current tile, page or block (Ctrl+C again to stop at once) ...", flush=True)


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


def _printable(text):
    """Text from a service or a file, with anything that is not printable (e.g. terminal control codes) as '?'."""
    return "".join(c if c.isprintable() else "?" for c in str(text))


def _intersections(args):
    try:
        orens_link.ensure_importable()
    except ImportError as e:
        print(f"Error: O-Rens: not usable ({e})")
        return 2
    from orens.fetch import FetchError, FetchStopped

    from . import intersections, package, roadlines, roads, tilegrid
    try:
        area = tilegrid.checked_area(package.read_manifest(args.package).get("area"))
        missing = roads.missing_blocks(args.package, area)
    except (tilegrid.AreaError, package.PackageError) as e:
        print(f"Error: {e}")
        return 2
    key = None
    if missing:
        key = _api_key()
        if not key:
            print("Error: no Datafordeler API key found, and the roads must be fetched. Save it in Bilo-Kort (the "
                  "same key is used), or set your key variable for this command as you do for O-Rens.")
            return 2
    print(f"Roads: {len(missing)} of {len(roads.blocks(area))} blocks to fetch", flush=True)
    _stop["asked"] = False
    old_handler = signal.signal(signal.SIGINT, _on_ctrl_c)
    try:
        f = roads.fetch_roads(args.package, area, key, stop=lambda: _stop_requested(),
                              progress=lambda done, total: print(f"{done}/{total} blocks", flush=True))
    except (FetchStopped, KeyboardInterrupt):
        print("Stopped. The finished blocks are kept; run the same command again to continue.")
        return 3
    except FetchError as e:
        print(f"Fetch stopped: {e}\nThe finished blocks are kept; run the same command again to continue.")
        return 1
    except (OSError, sqlite3.Error) as e:
        print(f"Fetch stopped: could not write the roads ({getattr(e, 'strerror', None) or e}).\n"
              "The finished blocks are kept; run the same command again to continue.")
        return 1
    except ValueError as e:                     # O-Rens's VectorFileError: an answer it cannot store
        print(f"Fetch stopped: the road service's answer could not be stored ({_printable(e)}).\n"
              "The finished blocks are kept; run the same command again to continue.")
        return 1
    finally:
        signal.signal(signal.SIGINT, old_handler)
    try:
        all_roads = roads.read_roads(args.package, area)
        points = intersections.find(all_roads, area)
        per_class = intersections.class_counts(all_roads)
        # S8: the road lines for the iPad first, so a refused road file never leaves new intersections beside an old one.
        roads_path = roadlines.write_roads(args.package, area, all_roads)
        path = intersections.write_intersections(args.package, area, points, per_class, fetch_seconds=f.seconds)
        n_lines = package.read_manifest(args.package)[roadlines.KEY]["lines"]
    except (roads.RoadsError, package.PackageError, roadlines.RoadLinesError) as e:
        print(f"Error: {e}")
        return 2
    except OSError as e:
        print(f"Error: could not write the intersections ({e.strerror or e})")
        return 1
    for cls, n in per_class.items():
        print(f"  {_printable(cls)}: {n:,}")
    print(f"Done: {len(points):,} intersections from {len(all_roads):,} road lines "
          f"({f.fetched} blocks fetched now). Time: {_duration(f.seconds)}\nFile: {path}\n"
          f"{n_lines:,} road lines for the iPad: {roads_path}")
    return 0


def _maps(args):
    try:
        orens_link.ensure_importable()
    except ImportError as e:
        print(f"Error: O-Rens: not usable ({e})")
        return 2
    from orens.fetch import FetchError, FetchStopped

    from . import maptypes, package
    try:
        types = maptypes.parse_types(args.types)
        area = package.read_manifest(args.package).get("area")
        missing = {t.name: sum(1 for b in maptypes.plan(t, area)[0] if not maptypes.block_done(args.package, t, b))
                   for t in types}
    except (maptypes.MapTypeError, package.PackageError) as e:
        print(f"Error: {e}")
        return 2
    except ValueError as e:                     # the area in the manifest (AreaError)
        print(f"Error: the package's area cannot be used: {e}")
        return 2
    key = None
    if any(missing.values()):
        key = _api_key()
        if not key:
            print("Error: no Datafordeler API key found, and map tiles must be fetched. Save it in Bilo-Kort (the "
                  "same key is used), or set your key variable for this command as you do for O-Rens.")
            return 2
    _stop["asked"] = False
    old_handler = signal.signal(signal.SIGINT, _on_ctrl_c)
    done = []
    try:
        for t in types:
            print(f"{t.label}: {missing[t.name]:,} blocks to make" + (
                f". First the GeoDanmark data is fetched, {maptypes.VECTOR_PARALLEL} blocks at a time (it can take long; a line at least every "
                f"{PRINT_EVERY_S:.0f} s), then the blocks are drawn" if t.kind == "vector" and missing[t.name] else ""),
                flush=True)
            _last_print["t"] = None
            s = maptypes.fetch_type(args.package, t, key, stop=lambda: _stop_requested(),
                                    progress=_print_maps_progress, vector_progress=_print_vector_progress)
            if not s.complete:
                print(f"Stopped in {t.label}. Run the same command again to continue.")
                return 3
            done.append(s)
            print(f"{t.label}: {s.tiles:,} tiles, {s.bytes / 1e6:,.1f} MB. Time: {_duration(s.seconds)}", flush=True)
    except (FetchStopped, KeyboardInterrupt):
        print("Stopped. The finished blocks are kept; run the same command again to continue.")
        return 3
    except maptypes.MapTypeError as e:
        print(f"Error: {e}")
        return 2
    except FetchError as e:
        print(f"Fetch stopped: {e}\nThe finished blocks are kept; run the same command again to continue.")
        return 1
    except (OSError, sqlite3.Error) as e:
        print(f"Fetch stopped: could not write the map tiles ({getattr(e, 'strerror', None) or e}).\n"
              "The finished blocks are kept; run the same command again to continue.")
        return 1
    except ValueError as e:                     # O-Rens's VectorFileError: an answer it cannot store
        print(f"Fetch stopped: the service's answer could not be stored ({_printable(e)}).\n"
              "The finished blocks are kept; run the same command again to continue.")
        return 1
    finally:
        signal.signal(signal.SIGINT, old_handler)
    print(f"Done: {', '.join(s.type for s in done)}. Run `pack` to make the files for the iPad.")
    return 0


PRINT_EVERY_S = 20.0             # S7: a progress line at least this often, so a long block never looks stuck
_last_print = {"t": None}


def _due(now, final=False):
    last = _last_print["t"]
    if final or last is None or now - last >= PRINT_EVERY_S:
        _last_print["t"] = now
        return True
    return False


def _print_maps_progress(p):
    if not _due(p.seconds, p.done % 10 == 0 or p.done == p.total):
        return
    left = (p.total - p.done) * p.seconds / p.made if p.made else None
    print(f"{p.done:,}/{p.total:,} blocks made, about {_duration(left) if left is not None else '?'} left "
          f"({_duration(p.seconds)} so far)", flush=True)


def _print_vector_progress(p):
    """S7: the Vektor's GeoDanmark fetch, one line at least every PRINT_EVERY_S and one when a block is done."""
    block_done = p.layers_done == p.layers and not p.layer
    if not _due(p.seconds, block_done):
        return
    if block_done:
        print(f"Vektor data: {p.fetched} of {p.blocks} blocks fetched ({_duration(p.seconds)} so far)", flush=True)
    else:
        where = f"layer {p.layers_done + 1} of {p.layers}" + (f" ({p.layer}, {p.features:,} objects so far)"
                                                               if p.layer else "")
        print(f"Vektor data: {p.fetched} of {p.blocks} blocks fetched; block {p.block}: {where}, "
              f"{_duration(p.seconds)} so far", flush=True)


def _pack(args):
    try:
        orens_link.ensure_importable()
    except ImportError as e:
        print(f"Error: O-Rens: not usable ({e})")
        return 2
    from . import pack
    try:
        s = pack.pack_package(args.package)
    except pack.PackError as e:
        print(f"Error: {e}")
        return 2
    except OSError as e:
        print(f"Error: could not write the packed file ({e.strerror or e})")
        return 1
    print(f"Done: {s.path}\n  {s.tiles:,} tiles, {s.bytes / 1e6:,.1f} MB. Time: {_duration(s.seconds)}")
    if s.skipped:
        print(f"  {s.skipped:,} other files in tiles/ were left out")
    for part in s.left_out:
        print(f"  {part}: not finished, left out (run `{part}` again, then `pack`)")
    if s.maps:
        print("Map types, one file each (choose each under \"Hent løbspakke\" after the package):")
        for f in s.maps:
            print(f"  {f.path}  ({f.tiles:,} tiles, {f.bytes / 1e6:,.1f} MB)")
    return _to_onedrive(args, [s.path] + [f.path for f in s.maps])


def _to_onedrive(args, paths):
    """Standard (product owner, 2026-12-19): every packed file also goes to <OneDrive>\\Bilo-Assistent for the iPad."""
    from . import onedrive
    if args.no_onedrive:
        print("Not copied to OneDrive (--no-onedrive). Copy the files to the iPad and choose them under "
              "\"Hent løbspakke\".")
        return 0
    folder = args.onedrive or onedrive.default_folder()
    if folder is None:
        print("OneDrive: no OneDrive folder found on this PC, nothing copied. Give the folder with --onedrive, "
              "or copy the files to the iPad yourself.")
        return 0
    try:
        copied = onedrive.copy_files(paths, folder)
    except onedrive.OneDriveError as e:
        print(f"Error: OneDrive: {e}\nThe packed files next to the package are fine; copy them by hand or run "
              f"`pack` again.")
        return 1
    print(f"OneDrive: {folder}")
    for c in copied:
        print(f"  {c.path.name}: {'copied' if c.changed else 'already there, unchanged'}")
    print("On the iPad: when OneDrive has synced, choose the files under \"Hent løbspakke\".")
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
    i = sub.add_parser("intersections", help="find the road intersections of a race package (GeoDanmark roads)",
                       description="Fetch the GeoDanmark road centre lines of a race package's area (the roads not "
                                   "fetched yet) and write every point where 3 or more roads meet into the package. "
                                   "Stop with Ctrl+C; the same command continues later. Works offline once every "
                                   "road block is fetched.")
    i.add_argument("--package", required=True, help="the race package folder (made by `fetch`)")
    i.set_defaults(func=_intersections)
    m = sub.add_parser("maps", help="add more map types (DTK50, DTK100, Vektor, høje and lave målebordsblade) to a race package",
                       description="Fetch more map types for a complete race package's area, at the levels the iPad's "
                                   "scales need, into <package>/maps/<type>/. Vektor is drawn on the PC from GeoDanmark "
                                   "with Bilo-Kort's Vektor map. Stop with Ctrl+C; the same command continues later. "
                                   "Works offline once everything is there.")
    m.add_argument("--package", required=True, help="the race package folder (fetched completely)")
    m.add_argument("--types", nargs="+", required=True, metavar="TYPE",
                   help="one or more of: dtk50 dtk100 vektor hoeje lave")
    m.set_defaults(func=_maps)
    k = sub.add_parser("pack", help="pack a finished race package into one .bilo file for the iPad (offline)",
                       description="Write a complete race package (tiles, and the intersections and objects when "
                                   "they are there) as one file <package>.bilo next to the folder, for the iPad app's "
                                   "\"Hent løbspakke\", and copy them to <OneDrive>\\Bilo-Assistent for the iPad. "
                                   "Works offline.")
    k.add_argument("--package", required=True, help="the race package folder (fetched completely)")
    d = k.add_mutually_exclusive_group()
    d.add_argument("--onedrive", metavar="FOLDER", help="copy the packed files to this folder instead of the "
                   "standard <OneDrive>\\Bilo-Assistent")
    d.add_argument("--no-onedrive", action="store_true", help="do not copy the packed files to OneDrive")
    k.set_defaults(func=_pack)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)
