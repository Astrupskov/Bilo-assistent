"""S1: the check image puts each tile in its place and marks missing tiles."""
import io
import urllib.parse

import numpy as np
import pytest
from PIL import Image

from bilo_observator import overview, tilegrid
from bilo_observator.package import PackageError, fetch_package
from fake_wms import FAKE_KEY

AREA = tilegrid.bbox_from_centre(575_000, 6_225_000, 30)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _tile_for(url, timeout):
    """A tile whose colour says where it is: red = column, green = row (mod 256), from the requested bbox."""
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    minx, miny, maxx, maxy = map(float, q["BBOX"].split(","))
    size = maxx - minx
    col, row = round((minx - 400_000) / size), round((6_420_000 - maxy) / size)
    rgb = np.zeros((512, 512, 3), np.uint8)
    rgb[..., 0], rgb[..., 1], rgb[..., 2] = col % 256, row % 256, 100
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return _Resp(buf.getvalue())


@pytest.fixture
def package_dir(tmp_path, monkeypatch):
    from orens.fetch import wms as orens_wms
    monkeypatch.setattr(orens_wms, "urlopen", _tile_for)
    out = tmp_path / "pkg"
    fetch_package(out, AREA, [4, 5], FAKE_KEY, pause=lambda s: None)
    return out


def test_each_tile_is_in_its_place(package_dir):
    img, found, missing = overview.overview_image(package_dir, 4)
    tiles = tilegrid.tiles_in(AREA, 4)
    c0, r0 = min(t.col for t in tiles), min(t.row for t in tiles)
    assert missing == 0 and found == len(tiles)
    for t in tiles:
        px = img[(t.row - r0) * 512 + 256, (t.col - c0) * 512 + 256]
        assert tuple(px) == (t.col % 256, t.row % 256, 100)


def test_missing_tiles_are_red(package_dir):
    tiles = tilegrid.tiles_in(AREA, 4)
    (package_dir / "tiles" / tiles[0].file_name).write_bytes(b"broken")
    img, found, missing = overview.overview_image(package_dir, 4)
    assert missing == 1 and found == len(tiles) - 1
    assert tuple(img[256, 256]) == overview.MISSING


def test_a_level_not_in_the_package_or_too_large_is_refused(package_dir, monkeypatch):
    with pytest.raises(PackageError, match="no level 0"):
        overview.overview_image(package_dir, 0)
    monkeypatch.setattr(overview, "MAX_PIXELS", 512 * 512)
    with pytest.raises(PackageError, match="coarser"):
        overview.overview_image(package_dir, 4)
