"""More map types in the race package (S7): DTK50, DTK100, Vektor and the høje and lave målebordsblade next to the Kort25 (DTK25) tiles of S1.

Each type gets its own tiles in its own folder, on the same grid as S1 (origin `orens.fetch.tiles.GRID_ORIGIN`, tiles
of 512 px, level k at 1.25 m x 2**k), but only at the levels the iPad's five scales (1:1.000-1:20.000) need:
    <package>/maps/<type>/<type>_L<level>_<col>_<row>.png
    <package>/maps/<type>/work/...                (the PC's own work files: never packed)
Names come from the grid or fixed names only (threat model T2). The manifest gets one key `maps`, with one entry
per type; the rest of the manifest is kept as it is.

The work is done in **blocks** of 4 x 4 tiles of a type's finest level (2,048 px), aligned to the grid, so one block
always holds whole tiles of every level of the type:
- Raster types (DTK50, DTK100, høje and lave målebordsblade) are fetched through Bilo-Kort's `orens.fetch.fetch_area` (same-host HTTPS, size and
  time limits, retries, the key removed from every error), one request of 2,048 x 2,048 px per block, into a GeoTIFF
  in `work/`; the block is cut into tiles, and the coarser levels are made from it on the PC (no extra requests).
- Vektor is fetched through Bilo-Kort's `orens.fetch.fetch_vector` (GeoDanmark, every layer its Vektor map uses) in
  vector blocks of 4 x 4 blocks plus a margin, and drawn block by block with Bilo-Kort's own drawing
  (`orens.core.vector_map.preview_image`, its "Original" groups): never the whole area in one image.
A block is done when all its tiles are on disk (each written through a temporary file), so a stopped run continues
where it was. The key is passed to Bilo-Kort's fetch code only; it is never written, printed or logged.
"""
import io
import math
import os
import sqlite3
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import tifffile
from PIL import Image

from orens.fetch.tiles import GRID_ORIGIN, TILE_PX
from orens.geo import DENMARK_BBOX

from . import package
from .tilegrid import checked_area

FOLDER = "maps"
WORK = "work"
BASE_MPP = 1.25                  # level k is BASE_MPP * 2**k, as S1's Kort25 levels
BLOCK_TILES = 4                  # a block is 4 x 4 tiles of the type's finest level: 2,048 px, one WMS request
VECTOR_BLOCKS = 4                # a Vektor fetch covers 4 x 4 blocks (10.24 km) ...
VECTOR_MARGIN_M = 200.0          # ... plus this margin, wider than anything Vektor draws (50 m)
MAX_TILES = 40_000               # per type, as S1's limit per package (one type file per type on the iPad)
EST_BYTES_PER_TILE = 150_000     # ASSUMPTION - confirm: as S1, for the disk check; the trial run measures it
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class MapType:
    name: str            # file and folder name
    label: str           # shown on the iPad
    kind: str            # "raster" or "vector"
    levels: tuple        # finest first
    series: str = ""     # Bilo-Kort's fetch series (raster)
    source: str = ""     # for the manifest

    @property
    def fetch_mpp(self):
        return BASE_MPP * 2 ** self.levels[0]

    @property
    def block_m(self):
        return BLOCK_TILES * TILE_PX * self.fetch_mpp


# ASSUMPTION - confirm: the levels. The scales need at most about 4 m per screen point (1:20.000 at 132 points per
# inch), so 1.25-5 m; DTK100 is 5 m at its finest (Bilo-Kort's kort100 series), so it gets only that level.
TYPES = {
    "dtk50": MapType("dtk50", "DTK50", "raster", (0, 1, 2), "kort50", "Datafordeler WMS dtk_50 (Bilo-Kort kort50)"),
    "dtk100": MapType("dtk100", "DTK100", "raster", (2,), "kort100", "Datafordeler WMS dtk_100 (Bilo-Kort kort100)"),
    "vektor": MapType("vektor", "Vektor", "vector", (0, 1, 2), "", "GeoDanmark WFS drawn with Bilo-Kort's Vektor map"),
    # S7 step 2: Bilo-Kort's høje (1842-1899) and lave (1901-1971) målebordsblade, scanned at 2.0 m per pixel.
    # ASSUMPTION - confirm: levels 1-2 (2.5 and 5 m): a 1.25 m level would hold 2.5 times the pixels of the scan
    # without more detail; 2.5 m loses a little of the 2.0 m scan.
    "hoeje": MapType("hoeje", "Høje MB", "raster", (1, 2), "hoeje",
                     "Datafordeler WMS dtk_hoeje_maalebordsblade (Bilo-Kort hoeje)"),
    "lave": MapType("lave", "Lave MB", "raster", (1, 2), "lave",
                    "Datafordeler WMS dtk_lave_maalebordsblade (Bilo-Kort lave)"),
}


class MapTypeError(ValueError):
    """The map type cannot be fetched into this package; the message says why."""


@dataclass(frozen=True)
class Block:
    col: int             # in blocks of the type
    row: int
    bbox: tuple


@dataclass(frozen=True)
class Progress:
    type: str
    done: int            # blocks done (already there or made now)
    total: int
    made: int            # blocks made in this run
    seconds: float


@dataclass(frozen=True)
class Summary:
    type: str
    blocks: int
    made: int
    tiles: int
    bytes: int
    seconds: float
    complete: bool


def parse_types(names):
    """The map types named (case ignored, in TYPES order, each once); MapTypeError for an unknown name."""
    wanted = {str(n).strip().lower() for n in names}
    unknown = sorted(wanted - set(TYPES))
    if unknown or not wanted:
        raise MapTypeError(f"unknown map type {', '.join(unknown) or '(none)'}; the types are "
                           f"{', '.join(TYPES)}")
    return [TYPES[n] for n in TYPES if n in wanted]


def tile_name(t, level, col, row):
    return f"{t.name}_L{level}_{col}_{row}.png"


def type_folder(folder, t):
    return Path(folder) / FOLDER / t.name


def blocks(t, area):
    """The blocks of the type that overlap the area (checked as S1's), row by row from the top-left."""
    minx, miny, maxx, maxy = checked_area(area)
    s = t.block_m
    ox, oy = GRID_ORIGIN
    c0, c1 = math.floor((minx - ox) / s), math.ceil((maxx - ox) / s) - 1
    r0, r1 = math.floor((oy - maxy) / s), math.ceil((oy - miny) / s) - 1
    return [Block(c, r, (ox + c * s, oy - (r + 1) * s, ox + (c + 1) * s, oy - r * s))
            for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def block_tiles(t, block):
    """[(level, col, row)] of every tile of the type inside the block, finest level first."""
    out = []
    for level in t.levels:
        n = BLOCK_TILES >> (level - t.levels[0])
        for r in range(n):
            for c in range(n):
                out.append((level, block.col * n + c, block.row * n + r))
    return out


def plan(t, area):
    """(blocks, {level: tile count}); MapTypeError above MAX_TILES."""
    bl = blocks(t, area)
    per_level = {}
    for level in t.levels:
        n = BLOCK_TILES >> (level - t.levels[0])
        per_level[level] = len(bl) * n * n
    total = sum(per_level.values())
    if total > MAX_TILES:
        raise MapTypeError(f"{t.label} needs {total:,} tiles for this area; at most {MAX_TILES:,}")
    return bl, per_level


def _is_tile(path):
    try:
        with open(path, "rb") as f:
            return f.read(8) == PNG_SIGNATURE and os.fstat(f.fileno()).st_size > 8
    except OSError:
        return False


def block_done(folder, t, block):
    d = type_folder(folder, t)
    return all(_is_tile(d / tile_name(t, *k)) for k in block_tiles(t, block))


def _png(arr):
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def _write_file(path, data):
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_block_tiles(folder, t, block, image):
    """Cut the block's image (2,048 px of the finest level; H x W x 3 or H x W uint8) into the tiles of every level
    of the type; returns the bytes written."""
    side = BLOCK_TILES * TILE_PX
    if image.dtype != np.uint8 or image.shape[:2] != (side, side) or image.ndim not in (2, 3):
        raise MapTypeError(f"block {block.col},{block.row} of {t.label} is {image.shape} {image.dtype}, "
                           f"not {side} x {side} uint8")
    d = type_folder(folder, t)
    d.mkdir(parents=True, exist_ok=True)
    written = 0
    for level in t.levels:
        n = BLOCK_TILES >> (level - t.levels[0])
        img = image if n == BLOCK_TILES else cv2.resize(image, (n * TILE_PX, n * TILE_PX), interpolation=cv2.INTER_AREA)
        for r in range(n):
            for c in range(n):
                data = _png(np.ascontiguousarray(img[r * TILE_PX:(r + 1) * TILE_PX, c * TILE_PX:(c + 1) * TILE_PX]))
                _write_file(d / tile_name(t, level, block.col * n + c, block.row * n + r), data)
                written += len(data)
    return written


def _raster_block(folder, t, block, api_key):
    """The block's image from Bilo-Kort's WMS fetch, through a GeoTIFF in work/ (removed afterwards)."""
    from orens.fetch import fetch_area
    work = type_folder(folder, t) / WORK
    work.mkdir(parents=True, exist_ok=True)
    tif = work / f"block_{block.col}_{block.row}.tif"
    with warnings.catch_warnings():
        # A målebordsblad (2.0 m) at 2.5 m: the server resamples, as planned; other warnings still show (review L3).
        warnings.filterwarnings("ignore", message=r".* m/px is not .*so the server will resample", category=UserWarning)
        fetch_area(block.bbox, tif, api_key, series=t.series, mpp=t.fetch_mpp, tile_px=BLOCK_TILES * TILE_PX,
                   pause=0.0, with_png=False)
    try:
        image = tifffile.imread(tif)
    finally:
        tif.unlink(missing_ok=True)
    if image.ndim == 3 and image.shape[2] == 4:
        image = image[:, :, :3]
    return np.ascontiguousarray(image, dtype=np.uint8) if image.dtype == np.uint8 else image


# --- Vektor ---------------------------------------------------------------------------------------------------------

def vector_block_of(block):
    return block.col // VECTOR_BLOCKS, block.row // VECTOR_BLOCKS


def vector_bbox(t, vcol, vrow):
    """The fetch box of vector block (vcol, vrow): its 4 x 4 blocks plus the margin, clipped to Denmark."""
    s = t.block_m * VECTOR_BLOCKS
    ox, oy = GRID_ORIGIN
    x0, y1 = ox + vcol * s, oy - vrow * s
    dminx, dminy, dmaxx, dmaxy = DENMARK_BBOX
    return (max(dminx, x0 - VECTOR_MARGIN_M), max(dminy, y1 - s - VECTOR_MARGIN_M),
            min(dmaxx, x0 + s + VECTOR_MARGIN_M), min(dmaxy, y1 + VECTOR_MARGIN_M))


def vector_file(folder, t, vcol, vrow):
    return type_folder(folder, t) / WORK / f"vektor_{vcol}_{vrow}.sqlite"


def _vector_ready(path):
    if not path.is_file():
        return False
    from orens import vector_store
    try:
        with vector_store.open_store(path):
            return True
    except (OSError, ValueError, sqlite3.Error):
        return False


@dataclass(frozen=True)
class VectorProgress:
    block: int           # the vector block being fetched, counted from 1
    blocks: int          # vector blocks to fetch in this run
    layers_done: int     # GeoDanmark layers finished in this block
    layers: int
    layer: str           # the layer being fetched ("" when the block is done)
    features: int        # features of that layer so far
    seconds: float       # since the run started
    fetched: int = 0     # vector blocks finished in this run


VECTOR_PARALLEL = 3      # vector blocks fetched at the same time (product owner, 2026-12-19: GeoDanmark is the wait)


class _VectorStores:
    """The open vector file of the current vector block (the blocks come row by row, so one is open at a time
    for 4 x 4 blocks along a row of vector blocks; a few are kept)."""

    def __init__(self, folder, t, api_key, stop):
        self.folder, self.t, self.api_key, self.stop = folder, t, api_key, stop
        self.open = {}

    def fetch(self, vbs, progress=None, clock=time.monotonic, parallel=VECTOR_PARALLEL):
        """Fetch the GeoDanmark data of the vector blocks `vbs` that are not on disk yet, `parallel` blocks at a time
        (each with Bilo-Kort's fetch_vector, one request at a time within a block). progress(VectorProgress) after
        each page and layer, from one thread at a time. The first error stops the other blocks and is raised."""
        from orens.fetch import fetch_vector
        todo = [vb for vb in vbs if not _vector_ready(vector_file(self.folder, self.t, *vb))]
        if todo and not self.api_key:
            raise MapTypeError("no Datafordeler API key: the Vektor data of this area is not fetched yet")
        start = clock()
        lock, failed = threading.Lock(), threading.Event()
        fetched, first = [0], []

        def report(k, done, n, layer, features):
            if progress is not None:
                with lock:
                    progress(VectorProgress(k, len(todo), done, n, layer, features, clock() - start, fetched[0]))

        def stopped():
            return failed.is_set() or (self.stop is not None and self.stop())

        def one(k, vb):
            def layers(done, n):
                if done == n:
                    with lock:
                        fetched[0] += 1
                report(k, done, n, "", 0)

            def pages(i, n, layer, features):
                report(k, i, n, layer, features)
            if failed.is_set():
                return
            try:
                fetch_vector(vector_bbox(self.t, *vb), vector_file(self.folder, self.t, *vb), self.api_key,
                             progress=layers, layer_progress=pages, stop=stopped)
            except BaseException as e:
                with lock:
                    if not failed.is_set():
                        first.append(e)        # the real error, not the others' "stopped"
                        failed.set()
                raise

        with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
            for f in [pool.submit(one, k, vb) for k, vb in enumerate(todo, 1)]:
                f.exception()
        if first:
            raise first[0]
        return len(todo)

    def get(self, vb):
        if vb not in self.open:
            from orens import vector_store
            path = vector_file(self.folder, self.t, *vb)
            if not _vector_ready(path):
                self.fetch([vb])
            if len(self.open) >= 8:
                self.close()
            self.open[vb] = vector_store.open_store(path)
        return self.open[vb]

    def close(self):
        for s in self.open.values():
            s.close()
        self.open.clear()


def draw_vector_block(store, t, block):
    """The block's Vektor image (2,048 px grey, 0 black, 255 white) drawn with Bilo-Kort's Vektor map."""
    from orens.core import vector_map
    return vector_map.preview_image(store, vector_map.original_groups(), block.bbox, mpp=t.fetch_mpp)


# --- the fetch --------------------------------------------------------------------------------------------------------

def _manifest_entry(t, per_level, total, size, seconds, complete):
    return {"label": t.label, "kind": t.kind, "source": t.source, "levels": list(t.levels),
            "grid": {"origin": list(GRID_ORIGIN), "tile_px": TILE_PX,
                     "metres_per_pixel": {str(k): BASE_MPP * 2 ** k for k in t.levels}},
            "tiles": {"total": total, "per_level": {str(k): v for k, v in per_level.items()}},
            "bytes": size, "fetch_seconds": round(seconds, 1), "complete": complete,
            "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def _save_entry(folder, t, entry):
    m = package.read_manifest(folder)
    maps = m.get("maps") if isinstance(m.get("maps"), dict) else {}
    maps[t.name] = entry
    m["maps"] = {k: maps[k] for k in TYPES if k in maps}
    package._write_manifest(folder, m)


def _bytes_on_disk(folder, t):
    d = type_folder(folder, t)
    if not d.is_dir():
        return 0
    return sum(p.stat().st_size for p in d.iterdir() if p.is_file() and p.suffix == ".png")


def _default_free_bytes(folder):
    return package._default_free_bytes(folder)


def fetch_type(folder, t, api_key, *, progress=None, stop=None, clock=time.monotonic, free_bytes=_default_free_bytes,
               raster_block=_raster_block, draw_block=draw_vector_block, vector_progress=None):
    """Fetch (and for Vektor draw) every missing block of map type `t` for the package in `folder`; Summary.
    Vektor: the GeoDanmark data of every vector block still needed is fetched first (vector_progress(VectorProgress)
    after each page and layer), then the blocks are drawn (progress as for the raster types).
    The package must be a complete S1 package (its area is used). MapTypeError (package, area, limits, disk space, no
    key while blocks are missing) comes before any request. FetchError (Bilo-Kort, key-free) or OSError end the run
    with the manifest entry marked incomplete; running it again continues. `stop()` is asked before each block."""
    folder = Path(folder)
    try:
        m = package.read_manifest(folder)
    except package.PackageError as e:
        raise MapTypeError(str(e)) from None
    if m.get("complete") is not True:
        raise MapTypeError(f"{folder} is not a complete race package; run `fetch` until it is complete first")
    try:
        area = checked_area(m.get("area"))
    except ValueError as e:
        raise MapTypeError(f"the package's area cannot be used: {e}") from None
    bl, per_level = plan(t, area)
    total = sum(per_level.values())
    todo = [b for b in bl if not block_done(folder, t, b)]
    if todo and not api_key:
        raise MapTypeError(f"no Datafordeler API key: {len(todo):,} blocks of {t.label} are still to be fetched")
    need = len(todo) * len(block_tiles(t, bl[0])) * EST_BYTES_PER_TILE + package.DISK_MARGIN if todo else 0
    try:
        free = free_bytes(folder)
    except OSError:
        free = None
    if free is not None and need > free:
        raise MapTypeError(f"not enough disk space for {t.label}: about {need / 1e9:,.1f} GB needed, "
                           f"{free / 1e9:,.1f} GB free")

    old = (m.get("maps") or {}).get(t.name) if isinstance(m.get("maps"), dict) else None
    v = old.get("fetch_seconds") if isinstance(old, dict) else None
    previous = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 \
        else 0.0                                  # S7 security review L4: a broken entry is not read
    start = clock()
    _save_entry(folder, t, _manifest_entry(t, per_level, total, _bytes_on_disk(folder, t), previous, False))
    todo_set = set(todo)
    done = made = 0
    stopped = False
    stores = _VectorStores(folder, t, api_key, stop) if t.kind == "vector" else None

    def finish(complete):
        seconds = clock() - start
        size = _bytes_on_disk(folder, t)
        _save_entry(folder, t, _manifest_entry(t, per_level, total, size, previous + seconds, complete))
        return Summary(t.name, len(bl), made, total, size, seconds, complete)

    try:
        if stores is not None and todo:
            vbs = list(dict.fromkeys(vector_block_of(b) for b in todo))
            if draw_block is draw_vector_block:            # a faked drawing (tests, demo) needs no data
                stores.fetch(vbs, vector_progress, clock)
        for b in bl:
            if b in todo_set:
                if stop is not None and stop():
                    stopped = True
                    break
                if t.kind == "raster":
                    image = raster_block(folder, t, b, api_key)
                else:
                    image = draw_block(stores.get(vector_block_of(b)), t, b)
                write_block_tiles(folder, t, b, image)
                made += 1
            done += 1
            if progress is not None:
                progress(Progress(t.name, done, len(bl), made, clock() - start))
    except BaseException:
        try:
            finish(False)
        except (OSError, package.PackageError):
            pass
        raise
    finally:
        if stores is not None:
            stores.close()
    return finish(not stopped and done == len(bl))
