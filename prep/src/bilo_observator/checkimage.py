"""Check image of a race package's intersections (S2): the level-0 Kort25 tiles around a point joined into one
picture, with the road centre lines (thin blue) and the intersections (red circles, the number of arms beside them)
drawn on top, to compare with the map by eye.

Each tile is read back as untrusted input through O-Rens's tile check (`TileCache.get`: PNG only, exact size); a
missing tile is red. The picture is at most MAX_SIDE_PX on a side (CLAUDE.md memory rule).
"""
from pathlib import Path

import cv2
import numpy as np

from orens.fetch import TileCache
from orens.fetch.tiles import TileKey

from .package import TILES, PackageError, read_manifest
from .tilegrid import SERIES, tiles_in

LEVEL = 0
MPP = 1.25
MAX_SIDE_PX = 8000                 # 10 km at 1.25 m/px
MISSING = (255, 0, 0)
ROAD = (0, 0, 255)
POINT = (255, 0, 0)
RADIUS_PX = 6


def check_image(folder, east, north, size_m, points, roads):
    """(H x W x 3 uint8) of a size_m square around (east, north) at level 0 with `roads` and `points` drawn."""
    folder = Path(folder)
    m = read_manifest(folder)
    if LEVEL not in m.get("levels", []):
        raise PackageError(f"the package has no level 0 tiles (levels {m.get('levels')}); the check image needs them")
    side = int(round(size_m / MPP))
    if not 0 < side <= MAX_SIDE_PX:
        raise PackageError(f"the check image may be at most {MAX_SIDE_PX * MPP / 1000:,.0f} km on a side")
    x0, y1 = east - side * MPP / 2, north + side * MPP / 2
    img = np.empty((side, side, 3), np.uint8)
    img[:] = MISSING
    cache = TileCache(folder / TILES, max_bytes=2 ** 62)
    for t in tiles_in((x0, y1 - side * MPP, x0 + side * MPP, y1), LEVEL):
        rgb = cache.get(TileKey(SERIES, LEVEL, t.col, t.row))
        if rgb is None:
            continue
        tx0, _, _, ty1 = t.bbox
        c0, r0 = int(round((tx0 - x0) / MPP)), int(round((y1 - ty1) / MPP))
        a0, b0 = max(0, r0), max(0, c0)
        a1, b1 = min(side, r0 + rgb.shape[0]), min(side, c0 + rgb.shape[1])
        if a0 < a1 and b0 < b1:
            img[a0:a1, b0:b1] = rgb[a0 - r0:a1 - r0, b0 - c0:b1 - c0]

    def px(x, y):
        return np.stack([(np.asarray(x) - x0) / MPP, (y1 - np.asarray(y)) / MPP], axis=-1)

    for r in roads:
        p = np.round(px(r.xy[:, 0], r.xy[:, 1]) * 16).astype(np.int32)
        cv2.polylines(img, [p], False, ROAD, 1, cv2.LINE_AA, shift=4)
    for p in points:
        cx, cy = (int(round(v)) for v in px(p.x, p.y))
        if -50 < cx < side + 50 and -50 < cy < side + 50:
            cv2.circle(img, (cx, cy), RADIUS_PX, POINT, 2)
            cv2.putText(img, str(p.arms), (cx + RADIUS_PX + 2, cy - RADIUS_PX), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                        POINT, 1, cv2.LINE_AA)
    return img
