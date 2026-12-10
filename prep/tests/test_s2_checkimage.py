"""S2: the check image, intersections drawn over the package's level-0 Kort25 tiles."""
import io
import json

import numpy as np
import pytest
from PIL import Image

from bilo_observator import checkimage, tilegrid
from bilo_observator.intersections import Intersection
from bilo_observator.package import PackageError
from bilo_observator.roads import Road

# a point in the middle of a level-0 tile: tiles are 640 m, the grid starts at (400000, 6420000)
TILE = (273, 304)                                    # col, row
X0 = 400_000 + TILE[0] * 640 + 320.0
Y0 = 6_420_000 - TILE[1] * 640 - 320.0


def _package(tmp_path, grey=200):
    folder = tmp_path / "pkg"
    (folder / "tiles").mkdir(parents=True)
    area = tilegrid.bbox_from_centre(X0, Y0, 2)
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "area": list(area), "levels": [0]}),
                                          encoding="utf-8")
    for t in tilegrid.tiles_in(area, 0):
        buf = io.BytesIO()
        Image.fromarray(np.full((512, 512, 3), grey, np.uint8)).save(buf, format="PNG")
        (folder / "tiles" / t.file_name).write_bytes(buf.getvalue())
    return folder


def test_an_intersection_is_drawn_on_its_pixel(tmp_path):
    folder = _package(tmp_path)
    img = checkimage.check_image(folder, X0, Y0, 400.0, [Intersection(X0 + 50.0, Y0 - 25.0, 3)], [])
    assert img.shape == (320, 320, 3) and img.dtype == np.uint8        # 400 m at 1.25 m/px
    px, py = 160 + 40, 160 + 20                                        # 50 m east, 25 m south
    r, g, b = img[py - 6, px].astype(int)                              # on the circle (radius 6 px)
    assert r > 200 and g < 80 and b < 80
    assert tuple(img[5, 5]) == (200, 200, 200)                         # the map elsewhere


def test_road_centre_lines_are_drawn_in_blue(tmp_path):
    folder = _package(tmp_path)
    rd = Road("Vej/Lille vej", np.array([[X0 - 100, Y0 + 50], [X0 + 100, Y0 + 50]]), None, "Gældende")
    img = checkimage.check_image(folder, X0, Y0, 400.0, [], [rd])
    r, g, b = img[160 - 40, 160].astype(int)
    assert b > 200 and r < 80


def test_a_missing_tile_is_red_and_a_package_without_level_0_is_refused(tmp_path):
    folder = _package(tmp_path)
    for p in (folder / "tiles").iterdir():
        p.unlink()
    img = checkimage.check_image(folder, X0, Y0, 400.0, [], [])
    assert tuple(img[5, 5]) == (255, 0, 0)
    m = json.loads((folder / "manifest.json").read_text())
    m["levels"] = [5]
    (folder / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(PackageError, match="level 0"):
        checkimage.check_image(folder, X0, Y0, 400.0, [], [])


def test_the_image_size_is_limited(tmp_path):
    folder = _package(tmp_path)
    with pytest.raises(PackageError, match="at most"):
        checkimage.check_image(folder, X0, Y0, 20_000.0, [], [])
