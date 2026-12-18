"""Check image of a package's map objects (S3): the level-0 tiles of a few cells, faded, with the objects drawn on top.

Points are circles, lines are drawn in a colour per type, corners are small squares; a legend strip names the
colours. The picture is limited to MAX_PIXELS (CLAUDE.md memory rule): a few cells, not the whole area.
"""
from pathlib import Path

import cv2
import numpy as np
from orens.fetch import TileCache
from orens.fetch.tiles import TILE_PX, TileKey

from .objects import MPP, OBJECTS_DIR, SERIES, TYPES
from .objindex import CORNERS, LINE, POINT, read_index

MAX_PIXELS = 100_000_000
PALETTE = [(230, 0, 0), (0, 0, 0), (0, 120, 255), (0, 150, 0), (0, 90, 200), (160, 80, 0), (200, 120, 60),
           (255, 0, 200), (120, 0, 160), (90, 90, 90), (140, 0, 0), (60, 60, 0), (150, 190, 0), (0, 110, 50),
           (190, 100, 140), (0, 170, 170), (100, 160, 0)]
_ASCII = str.maketrans({"æ": "ae", "ø": "oe", "å": "aa", "Æ": "AE", "Ø": "OE", "Å": "AA"})


class ImageError(ValueError):
    pass


def objects_image(folder, i0, j0, cols, rows, scale=2, types=None):
    """H x W x 3 uint8 picture of cells i0..i0+cols-1, j0..j0+rows-1 of the package's object grid, `scale` screen
    pixels per map pixel; `types`: names of the types to draw (default all)."""
    folder = Path(folder)
    idx = read_index(folder / OBJECTS_DIR)
    g = idx.grid
    i1, j1 = min(i0 + cols, g.cols), min(j0 + rows, g.rows)
    i0, j0 = max(i0, 0), max(j0, 0)
    if i1 <= i0 or j1 <= j0:
        raise ImageError("no cells of the package in that range")
    w, h = (i1 - i0) * TILE_PX * scale, (j1 - j0) * TILE_PX * scale
    if w * (h + 30 * len(TYPES)) > MAX_PIXELS:
        raise ImageError(f"the picture would be {w:,} x {h:,} px; choose fewer cells or a smaller scale")
    base = np.full(((j1 - j0) * TILE_PX, (i1 - i0) * TILE_PX, 3), 255, np.uint8)
    cache = TileCache(folder / "tiles", max_bytes=2 ** 62)
    for j in range(j0, j1):
        for i in range(i0, i1):
            rgb = cache.get(TileKey(SERIES, 0, g.col0 + i, g.row0 + j))
            if rgb is not None:
                base[(j - j0) * TILE_PX:(j - j0 + 1) * TILE_PX, (i - i0) * TILE_PX:(i - i0 + 1) * TILE_PX] = rgb
    img = cv2.resize((base * 0.4 + 150).astype(np.uint8), None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    x0, ytop = g.cell_sw(i0, j0)[0], g.cell_sw(i0, j0)[1] + TILE_PX * MPP

    def px(xy):
        return np.stack([(xy[:, 0] - x0) / MPP * scale, (ytop - xy[:, 1]) / MPP * scale], 1).round().astype(np.int32)

    wanted = set(range(len(TYPES))) if types is None else {n for n, t in enumerate(TYPES) if t.name in types}
    parts = [p for j in range(j0, j1) for i in range(i0, i1) for p in idx.cell(i, j) if p.type in wanted]
    for shape in (CORNERS, LINE, POINT):                      # points on top
        for p in parts:
            if p.shape != shape:
                continue
            c = PALETTE[p.type % len(PALETTE)]
            q = px(p.xy)
            if shape == LINE:
                cv2.polylines(img, [q], False, c, 2, cv2.LINE_AA)
            elif shape == POINT:
                cv2.circle(img, tuple(int(v) for v in q[0]), 5 * scale // 2 + 2, c, 2, cv2.LINE_AA)
            else:
                for v in q:
                    cv2.rectangle(img, tuple(int(a) for a in v - 3), tuple(int(a) for a in v + 3), c, 2)
    legend = np.full((30 * ((len(wanted) + 3) // 4), img.shape[1], 3), 255, np.uint8)
    for k, t in enumerate(sorted(wanted)):
        x, y = 10 + (k % 4) * (img.shape[1] // 4), 20 + 30 * (k // 4)
        cv2.rectangle(legend, (x, y - 12), (x + 20, y + 2), PALETTE[t % len(PALETTE)], -1)
        cv2.putText(legend, TYPES[t].name.translate(_ASCII), (x + 28, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (0, 0, 0), 1, cv2.LINE_AA)
    return np.vstack([img, legend])
