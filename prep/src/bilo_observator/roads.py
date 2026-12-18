"""The road centre lines of a race area (S2): GeoDanmark `vejmidte`, fetched in blocks through O-Rens.

O-Rens's `orens.fetch.fetch_vector` does the fetch (Datafordeler WFS, `vejmidte_current` as GeoJSON in EPSG:25832:
paging, same-host HTTPS, size and time caps, retries, the key removed from every error, the geometry checked) and
writes O-Rens's checked SQLite vector file (`orens.vector_store`). It refuses areas over 50 km on a side, so the race
area plus a MARGIN_M margin (so the roads of an intersection on the edge are all there) is split into equal blocks of
at most BLOCK_M on a side, one file each:
    <package>/intersections/roads/vejmidte_<col>_<row>.sqlite
Names come from the block grid only (threat model T2). A block whose file is there and readable is not fetched again;
a stopped or failed block is fetched again from its start (O-Rens resumes per layer, and there is one layer).
The key is passed to `fetch_vector` only; it is never written, printed or logged.
"""
import math
import sqlite3
import time
from collections import namedtuple
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from orens import vector_store
from orens.fetch import fetch_vector
from orens.geo import DENMARK_BBOX

from .tilegrid import checked_area

LAYER = "vejmidte"
BLOCK_M = 30_000.0         # a block is at most this on a side (O-Rens allows 50 km); 100 km + margin: 4 x 4 blocks
MARGIN_M = 500.0           # roads fetched this far outside the area, so intersections on its edge are whole
GRID_M = 1.25              # block edges on O-Rens's 1.25 m grid (fetch_vector snaps to it)
FOLDER = Path("intersections") / "roads"
COORD_M = 0.01             # two lines whose points agree to this are the same line (fetched in two blocks)

Road = namedtuple("Road", "cls xy z status")
# cls: "vejmidtetype/vejkategori" (e.g. "Vej/Lille vej"), xy: N x 2 float (EPSG:25832), z: N heights or None
# (GeoDanmark's -999 where unknown), status: GeoDanmark's status text ("" when not given)


class RoadsError(ValueError):
    """The roads of the package cannot be read; the message says why."""


@dataclass(frozen=True)
class Block:
    col: int
    row: int
    bbox: tuple


@dataclass(frozen=True)
class RoadFetch:
    blocks: int        # blocks of the area
    fetched: int       # fetched in this run
    seconds: float     # this run


def _snap_out(bbox):
    lo = lambda v: math.floor(v / GRID_M + 1e-9) * GRID_M
    hi = lambda v: math.ceil(v / GRID_M - 1e-9) * GRID_M
    return lo(bbox[0]), lo(bbox[1]), hi(bbox[2]), hi(bbox[3])


def _edges(lo, hi, n):
    return [lo] + [lo + round((hi - lo) * i / n / GRID_M) * GRID_M for i in range(1, n)] + [hi]


def blocks(area):
    """The blocks of the area (checked as S1's: AreaError) plus its margin, clipped to Denmark: equal blocks of at
    most BLOCK_M on a side, edges on the 1.25 m grid, no gaps or overlaps."""
    minx, miny, maxx, maxy = checked_area(area)
    dminx, dminy, dmaxx, dmaxy = DENMARK_BBOX
    minx, miny, maxx, maxy = _snap_out((max(dminx, minx - MARGIN_M), max(dminy, miny - MARGIN_M),
                                        min(dmaxx, maxx + MARGIN_M), min(dmaxy, maxy + MARGIN_M)))
    xs = _edges(minx, maxx, max(1, math.ceil((maxx - minx) / BLOCK_M - 1e-9)))
    ys = _edges(miny, maxy, max(1, math.ceil((maxy - miny) / BLOCK_M - 1e-9)))
    return [Block(c, r, (xs[c], ys[r], xs[c + 1], ys[r + 1])) for c in range(len(xs) - 1) for r in range(len(ys) - 1)]


def block_file(folder, block):
    return Path(folder) / FOLDER / f"{LAYER}_{block.col}_{block.row}.sqlite"


def _readable(path, block):
    """True when the block's file is a vector file of this block's area."""
    if not path.is_file():
        return False
    try:
        with vector_store.open_store(path) as s:
            return tuple(s.area) == tuple(float(v) for v in block.bbox)
    except (OSError, ValueError, sqlite3.Error):  # VectorFileError is a ValueError; a damaged page is DatabaseError
        return False


def missing_blocks(folder, area):
    """The blocks of the area whose road file is not there or not readable."""
    return [b for b in blocks(area) if not _readable(block_file(folder, b), b)]


def fetch_roads(folder, area, api_key, *, progress=None, stop=None, clock=time.monotonic):
    """Fetch the missing road blocks of the area into the package folder; RoadFetch. AreaError before any request.
    FetchError (O-Rens, key-free) or FetchStopped (`stop()` true, asked before each page) end the fetch; the blocks
    already finished are kept. progress(blocks done, blocks total) after each block."""
    all_blocks = blocks(area)
    missing = set(missing_blocks(folder, area))
    start = clock()
    fetched = 0
    for i, b in enumerate(all_blocks):
        if b in missing:
            fetch_vector(b.bbox, block_file(folder, b), api_key, layers=(LAYER,), stop=stop)
            fetched += 1
        if progress is not None:
            progress(i + 1, len(all_blocks))
    return RoadFetch(len(all_blocks), fetched, clock() - start)


def _line_key(cls, status, xy, z):
    zk = None if z is None else np.round(np.asarray(z, float) / COORD_M).astype(np.int64).tobytes()
    return cls, status, np.round(xy / COORD_M).astype(np.int64).tobytes(), zk


def read_roads(folder, area):
    """Every road line of the area's blocks, each once (a line crossing a block edge is in both files; the same class,
    status, points and heights to COORD_M is the same line).
    RoadsError when a block is missing or its file is broken."""
    out, seen = [], set()
    for b in blocks(area):
        path = block_file(folder, b)
        if not _readable(path, b):
            raise RoadsError(f"the roads of block {b.col},{b.row} are not fetched (or the file is broken): {path}")
        try:
            with vector_store.open_store(path) as s:
                for f in s.items(LAYER):
                    if f.kind != "line":
                        continue
                    status = f.props.get("status") if isinstance(f.props, dict) else None
                    for k, part in enumerate(f.parts):
                        xy = np.asarray(part, float).reshape(-1, 2)
                        if len(xy) < 2:
                            continue
                        z = None if f.z is None else np.asarray(f.z[k], float)
                        st = status if isinstance(status, str) else ""
                        key = _line_key(f.cls, st, xy, z)
                        if key in seen:
                            continue
                        seen.add(key)
                        out.append(Road(f.cls, xy, z, st))
        except (OSError, ValueError, sqlite3.Error) as e:
            raise RoadsError(f"the roads of block {b.col},{b.row} cannot be read: {e}") from None
    return out
