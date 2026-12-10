"""The race package's map tiles (S1): fetch every Kort25 tile of the area into a package folder, resumable.

Layout (names from the tile grid or fixed names only, threat model T2):
    <package>/manifest.json
    <package>/tiles/kort25_L<level>_<col>_<row>.png

Tiles are fetched through O-Rens (`orens.fetch.fetch_tile`: same-host HTTPS, size and time limits, a PNG of exactly
512 x 512 px, the key removed from every error) and stored through `orens.fetch.TileCache`, which writes through a
temporary file and, read back, checks a tile on disk (PNG only, exact size) and removes a broken one. Its size limit
is set out of reach, so it never removes a tile. A tile already on disk and whole is not fetched again: running the
same fetch again continues where it stopped.

The coarse levels are fetched first, so a stopped fetch already has the overview levels.
The manifest is written at the start (complete: false), after a failure or a stop (complete: false) and at the end.
It never holds the key, a URL or request text. The key is passed to `fetch_tile` only.
"""
import json
import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from orens.fetch import FetchError, TileCache, fetch_tile
from orens.fetch.tiles import GRID_ORIGIN, TILE_PX, TileKey
from orens.geo import replaced_on_success

from . import __version__, orens_link
from .tilegrid import SERIES, checked_area, plan_tiles

FORMAT = 1
MANIFEST = "manifest.json"
TILES = "tiles"
MANIFEST_MAX_BYTES = 2 ** 20
TILE_RETRIES = 2                 # a tile failing with a network error or HTTP 5xx is tried 2 more times (as O-Rens)
RETRY_PAUSE = 3.0                # seconds between tries (as O-Rens)
PROGRESS_EVERY = 100             # tiles between progress reports
EST_BYTES_PER_TILE = 150_000     # ASSUMPTION - confirm: for the disk check before a fetch; S1's trial run measures it
DISK_MARGIN = 2 ** 30            # ASSUMPTION - confirm: 1 GiB left free
_NEVER_TRIM = 2 ** 62            # TileCache's size limit, out of reach: a package never loses tiles


class PackageError(ValueError):
    """The package folder cannot be used for this fetch; the message says why."""


@dataclass(frozen=True)
class Progress:
    done: int          # tiles on disk now (reused or fetched)
    total: int
    fetched: int       # fetched in this run
    bytes: int         # bytes of the tiles done so far
    seconds: float     # this run


@dataclass(frozen=True)
class Summary:
    total: int
    fetched: int
    reused: int
    bytes: int         # bytes of every tile in the package
    seconds: float     # this run
    complete: bool


def read_manifest(folder):
    """The manifest of a package folder as a dict; PackageError if it is missing, too large, or not a manifest."""
    path = Path(folder) / MANIFEST
    try:
        with open(path, "rb") as f:
            data = f.read(MANIFEST_MAX_BYTES + 1)
    except OSError as e:
        raise PackageError(f"cannot read the package manifest {path}: {e.strerror or e}") from None
    if len(data) > MANIFEST_MAX_BYTES:
        raise PackageError(f"the package manifest {path} is larger than {MANIFEST_MAX_BYTES:,} bytes")
    try:
        m = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise PackageError(f"the package manifest {path} is not valid JSON") from None
    if not isinstance(m, dict) or m.get("format") != FORMAT:
        raise PackageError(f"the package manifest {path} is not a format {FORMAT} race package manifest")
    return m


def _write_manifest(folder, m):
    with replaced_on_success(Path(folder) / MANIFEST) as tmp:
        tmp.write_text(json.dumps(m, indent=2), encoding="utf-8")


def _is_temp_manifest(name):
    return name.startswith(f".{MANIFEST}.") and name.endswith(".tmp")


def _existing_manifest(out, bbox, levels):
    """The manifest already in `out` (None if `out` is new or empty); PackageError if `out` is not a package of this
    area and these levels."""
    if not out.exists():
        return None
    if not out.is_dir():
        raise PackageError(f"{out} is not a folder")
    names = {p.name for p in out.iterdir() if not _is_temp_manifest(p.name)}
    if MANIFEST not in names:
        if names - {TILES}:
            raise PackageError(f"{out} is not a race package and not empty; choose a new or empty folder")
        return None
    m = read_manifest(out)
    if names - {MANIFEST, TILES}:
        raise PackageError(f"{out} holds other files than the race package; choose a new or empty folder")
    if m.get("area") != list(bbox) or m.get("levels") != list(levels):
        raise PackageError(f"{out} holds a race package for another area or other levels "
                           f"(area {m.get('area')}, levels {m.get('levels')}); choose a new folder")
    return m


def _default_free_bytes(folder):
    p = Path(os.path.abspath(folder))
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free


def _orens_commit():
    import orens
    return orens_link.actual_commit(Path(orens.__file__).resolve().parents[2])


def _fetched_tile(key, api_key, pause):
    for attempt in range(TILE_RETRIES + 1):
        try:
            return fetch_tile(key, api_key)
        except FetchError as e:
            if not e.retry or attempt == TILE_RETRIES:
                raise
        pause(RETRY_PAUSE)


def fetch_package(out, bbox, levels, api_key, *, progress=None, stop=None, pause=time.sleep, clock=time.monotonic,
                  free_bytes=_default_free_bytes):
    """Fetch every tile of the area at the levels into the package folder `out`; returns a Summary.
    AreaError (bad area or levels) and PackageError (folder, manifest or disk space) come before any request.
    FetchError (O-Rens, key-free message) or OSError end the fetch with an incomplete manifest; running it again
    continues. `stop()` is asked before each tile; when true the fetch ends early with an incomplete manifest."""
    out = Path(out)
    bbox = checked_area(bbox)
    plan = plan_tiles(bbox, levels)
    levels = sorted(plan)
    total = sum(len(v) for v in plan.values())
    old = _existing_manifest(out, bbox, levels)

    tiles_dir = out / TILES
    missing = sum(1 for keys in plan.values() for k in keys if not (tiles_dir / k.file_name).is_file())
    need = missing * EST_BYTES_PER_TILE + DISK_MARGIN
    try:
        free = free_bytes(out)
    except OSError:
        free = None
    if free is not None and need > free:
        raise PackageError(f"not enough disk space for {out}: about {need / 1e9:,.1f} GB needed for {missing:,} "
                           f"tiles, {free / 1e9:,.1f} GB free")

    tiles_dir.mkdir(parents=True, exist_ok=True)
    cache = TileCache(tiles_dir, max_bytes=_NEVER_TRIM)
    start = clock()
    previous_seconds = float(old.get("fetch_seconds", 0) or 0) if old else 0.0
    manifest = {
        "format": FORMAT,
        "created": (old or {}).get("created") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "complete": False,
        "crs": "EPSG:25832",
        "series": SERIES,
        "area": list(bbox),
        "levels": levels,
        "grid": {"origin": list(GRID_ORIGIN), "tile_px": TILE_PX,
                 "metres_per_pixel": {str(k): TileKey(SERIES, k, 0, 0).mpp for k in levels}},
        "tiles": {"total": total, "per_level": {str(k): len(plan[k]) for k in levels}},
        "bytes": 0,
        "fetch_seconds": previous_seconds,
        "prep_version": __version__,
        "orens_commit": _orens_commit(),
    }
    _write_manifest(out, manifest)

    done = fetched = size = 0
    stopped = False

    def finish(complete):
        on_disk = sum(p.stat().st_size for p in tiles_dir.iterdir() if p.is_file() and p.suffix == ".png")
        seconds = clock() - start
        manifest.update(complete=complete, bytes=on_disk, fetch_seconds=round(previous_seconds + seconds, 1))
        _write_manifest(out, manifest)
        return Summary(total, fetched, done - fetched, on_disk, seconds, complete)

    try:
        for level in reversed(levels):             # coarse levels first
            for key in plan[level]:
                if stop is not None and stop():
                    stopped = True
                    break
                if cache.get(key) is None:
                    cache.put(key, _fetched_tile(key, api_key, pause))
                    fetched += 1
                done += 1
                size += (tiles_dir / key.file_name).stat().st_size
                if progress is not None and (done % PROGRESS_EVERY == 0 or done == total):
                    progress(Progress(done, total, fetched, size, clock() - start))
            if stopped:
                break
    except BaseException:
        try:
            finish(False)
        except OSError:
            pass
        raise
    return finish(not stopped and done == total)
