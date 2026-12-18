"""S3 test helpers: synthetic Kort25 maps drawn with the exact legend colours, and race packages made from an image."""
import json
from pathlib import Path

import cv2
import numpy as np
from orens.fetch.tiles import GRID_ORIGIN, TILE_PX
from PIL import Image

MPP = 1.25
COL = {   # Kort25 legend colours (orens.core.groups, specs/signatures.md in O-Rens)
    "hedge": "#64b464", "water": "#00b4fa", "contour": "#d7a58c", "boundary": "#ff0000", "path": "#a05000",
    "building": "#191919", "grey_building": "#919191", "built_up": "#c8c8c8", "wood": "#c8f0c8",
    "wetland": "#d7f5ff", "road": "#282828",
}
CROPS = Path(__file__).resolve().parents[3] / "O-Rens" / "tests" / "data" / "crops"


def rgb_of(name):
    h = COL[name]
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))     # drawn with OpenCV on RGB arrays, so RGB order


def white(h, w):
    return np.full((h, w, 3), 255, np.uint8)


def dashed(img, p0, p1, colour, thickness=2, dash=8, gap=4):
    p0, p1 = np.array(p0, float), np.array(p1, float)
    length = np.linalg.norm(p1 - p0)
    d = (p1 - p0) / length
    t = 0.0
    while t < length:
        a, b = p0 + d * t, p0 + d * min(t + dash, length)
        cv2.line(img, tuple(int(round(v)) for v in a), tuple(int(round(v)) for v in b), colour, thickness,
                 cv2.LINE_8)
        t += dash + gap


def world(x0, y0, row, col):
    """EPSG:25832 of a pixel centre in an image whose top-left corner is (x0, y0)."""
    return x0 + (col + 0.5) * MPP, y0 - (row + 0.5) * MPP


def tile_origin(col, row):
    """Top-left corner (x, y) of level-0 tile (col, row)."""
    size = TILE_PX * MPP
    return GRID_ORIGIN[0] + col * size, GRID_ORIGIN[1] - row * size


def make_package(folder, img, col0, row0, complete=True):
    """A race package (S1 layout) whose level-0 tiles are `img` cut into 512 px tiles from tile (col0, row0); the
    image's size must be whole tiles. The area is the image's extent (shrunk 1 m, so no extra tile is listed)."""
    folder = Path(folder)
    tiles = folder / "tiles"
    tiles.mkdir(parents=True)
    h, w = img.shape[:2]
    assert h % TILE_PX == 0 and w % TILE_PX == 0
    for r in range(h // TILE_PX):
        for c in range(w // TILE_PX):
            part = img[r * TILE_PX:(r + 1) * TILE_PX, c * TILE_PX:(c + 1) * TILE_PX]
            Image.fromarray(part).save(tiles / f"kort25_L0_{col0 + c}_{row0 + r}.png")
    x0, y1 = tile_origin(col0, row0)
    x1, y0 = x0 + w * MPP, y1 - h * MPP
    manifest = {"format": 1, "created": "2026-12-10T00:00:00+00:00", "complete": complete, "crs": "EPSG:25832",
                "series": "kort25", "area": [x0 + 1, y0 + 1, x1 - 1, y1 - 1], "levels": [0],
                "tiles": {"total": (h // TILE_PX) * (w // TILE_PX)}, "bytes": 0, "fetch_seconds": 1.0,
                "prep_version": "test", "orens_commit": None}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return x0, y1


def crop(name):
    return np.array(Image.open(CROPS / f"{name}.png").convert("RGB"))


def crop_world(name):
    """Top-left corner (x, y) of a crop, from its world file (which gives the top-left pixel centre)."""
    lines = (CROPS / f"{name}.pgw").read_text(encoding="utf-8").split()
    return float(lines[4]) - MPP / 2, float(lines[5]) + MPP / 2
