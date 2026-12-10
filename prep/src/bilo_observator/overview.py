"""Check image of a race package (S1): the tiles of one level joined into one picture, with missing tiles in red.

Each tile is read back as untrusted input through O-Rens's tile check (`TileCache.get`: PNG only, exact size). The
picture is limited to MAX_PIXELS (CLAUDE.md memory rule), so it is meant for the coarse levels (level 5 of a
100 x 100 km package is about 6 x 6 tiles, 3,072 x 3,072 px).
"""
from pathlib import Path

import numpy as np

from orens.fetch import TileCache
from orens.fetch.tiles import TILE_PX, TileKey

from .package import TILES, PackageError, read_manifest
from .tilegrid import SERIES, tiles_in

MAX_PIXELS = 100_000_000
MISSING = (255, 0, 0)


def overview_image(folder, level):
    """(H x W x 3 uint8 picture, tiles found, tiles missing) of one level of the package in `folder`."""
    folder = Path(folder)
    m = read_manifest(folder)
    if level not in m.get("levels", []):
        raise PackageError(f"the package has no level {level} (levels {m.get('levels')})")
    tiles = tiles_in(tuple(m["area"]), level)
    cols = sorted({t.col for t in tiles})
    rows = sorted({t.row for t in tiles})
    w, h = len(cols) * TILE_PX, len(rows) * TILE_PX
    if w * h > MAX_PIXELS:
        raise PackageError(f"level {level} would be {w:,} x {h:,} px; choose a coarser level")
    img = np.empty((h, w, 3), np.uint8)
    img[:] = MISSING
    cache = TileCache(folder / TILES, max_bytes=2 ** 62)
    found = 0
    for t in tiles:
        rgb = cache.get(TileKey(SERIES, level, t.col, t.row))
        if rgb is None:
            continue
        y, x = (t.row - rows[0]) * TILE_PX, (t.col - cols[0]) * TILE_PX
        img[y:y + TILE_PX, x:x + TILE_PX] = rgb
        found += 1
    return img, found, len(tiles) - found
