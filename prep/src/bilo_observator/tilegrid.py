"""The Kort25 tiles of a race area (S1), on O-Rens's tile grid (`orens.fetch.tiles`).

O-Rens's `tiles_for` lists at most 120 tiles (it is made for one screen view), so the tiles of a whole race area are
listed here with the same formula on the same grid: level k has tiles of 512 px at 1.25 m x 2**k, counted from
GRID_ORIGIN (top-left, EPSG:25832). A tile is listed when it overlaps the area.

The area is checked before anything is listed (threat model T1): four finite numbers, min < max, inside Denmark's box,
at most MAX_SIDE_M on each side, and at most MAX_TILES tiles for the chosen levels.
"""
import math
import re

from orens.fetch.tiles import GRID_ORIGIN, LEVELS, TILE_PX, TileKey
from orens.geo import DENMARK_BBOX

SERIES = "kort25"
KORT25_LEVELS = list(LEVELS[SERIES])
MAX_SIDE_M = 100_000         # ASSUMPTION - confirm: the race area is at most 100 x 100 km (product owner, 2026-11-17)
MAX_TILES = 40_000           # ASSUMPTION - confirm: about 33,000 for 100 x 100 km at levels 0-5, plus a margin


class AreaError(ValueError):
    """The area or the levels cannot be fetched; the message says why."""


def bbox_from_centre(east, north, size_km):
    """(minx, miny, maxx, maxy) of a size_km x size_km square around the centre (EPSG:25832, metres)."""
    e, n, size = (_number(v, what) for v, what in ((east, "the centre"), (north, "the centre"),
                                                    (size_km, "the size")))
    if size <= 0:
        raise AreaError(f"the size must be more than 0 km (got {size_km})")
    half = size * 500
    return e - half, n - half, e + half, n + half


def _number(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise AreaError(f"{what} must be finite numbers (got {v!r})")
    return float(v)


def checked_area(bbox):
    """bbox as four floats, or AreaError."""
    if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
        raise AreaError("the area must be four numbers: min east, min north, max east, max north")
    minx, miny, maxx, maxy = (_number(v, "the area") for v in bbox)
    if not (minx < maxx and miny < maxy):
        raise AreaError(f"the area is empty: {minx:.0f} {miny:.0f} {maxx:.0f} {maxy:.0f} (min must be below max)")
    dminx, dminy, dmaxx, dmaxy = DENMARK_BBOX
    if minx < dminx or miny < dminy or maxx > dmaxx or maxy > dmaxy:
        raise AreaError(f"the area {minx:.0f} {miny:.0f} {maxx:.0f} {maxy:.0f} is not inside Denmark "
                        f"({dminx:.0f} {dminy:.0f} {dmaxx:.0f} {dmaxy:.0f}, EPSG:25832)")
    if max(maxx - minx, maxy - miny) > MAX_SIDE_M:
        raise AreaError(f"the area is {(maxx - minx) / 1000:,.2f} x {(maxy - miny) / 1000:,.2f} km; at most "
                        f"{MAX_SIDE_M // 1000} km on each side")
    return minx, miny, maxx, maxy


def parse_levels(text):
    """'0-5', '5' or '0,2,5' as a sorted list of Kort25 levels; AreaError otherwise."""
    levels = set()
    for part in str(text).split(","):
        m = re.fullmatch(r"\s*(\d)\s*(?:-\s*(\d)\s*)?", part)
        if not m:
            raise AreaError(f"levels must be like 0-5 or 0,2,5 (got {text!r})")
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) is not None else a
        if a > b or a not in KORT25_LEVELS or b not in KORT25_LEVELS:
            raise AreaError(f"Kort25 levels are {KORT25_LEVELS[0]}-{KORT25_LEVELS[-1]} (got {text!r})")
        levels.update(range(a, b + 1))
    return sorted(levels)


def _range(bbox, level):
    """(c0, c1, r0, r1): the first and last tile column and row of the level that overlap bbox."""
    minx, miny, maxx, maxy = bbox
    size = TILE_PX * TileKey(SERIES, level, 0, 0).mpp
    ox, oy = GRID_ORIGIN
    return (math.floor((minx - ox) / size), math.ceil((maxx - ox) / size) - 1,
            math.floor((oy - maxy) / size), math.ceil((oy - miny) / size) - 1)


def tile_count(bbox, level):
    c0, c1, r0, r1 = _range(checked_area(bbox), level)
    return (c1 - c0 + 1) * (r1 - r0 + 1)


def tiles_in(bbox, level):
    """The tiles of one level overlapping bbox, row by row from the top-left."""
    c0, c1, r0, r1 = _range(checked_area(bbox), level)
    return [TileKey(SERIES, level, c, r) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def plan_tiles(bbox, levels):
    """{level: [TileKey, ...]} for the area; AreaError above MAX_TILES (counted before any list is made)."""
    bbox = checked_area(bbox)
    levels = sorted(set(levels))
    if not levels or any(k not in KORT25_LEVELS for k in levels):
        raise AreaError(f"Kort25 levels are {KORT25_LEVELS[0]}-{KORT25_LEVELS[-1]} (got {levels})")
    total = sum(tile_count(bbox, k) for k in levels)
    if total > MAX_TILES:
        raise AreaError(f"the area needs {total:,} tiles; at most {MAX_TILES:,} tiles are supported")
    return {k: tiles_in(bbox, k) for k in levels}
