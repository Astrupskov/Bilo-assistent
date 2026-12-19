"""S7: DTK50, DTK100 and Vektor tiles in the race package (HTTP mocked at orens.fetch.wms.urlopen; no network)."""
import io
import json
import urllib.parse

import numpy as np
import pytest
from PIL import Image

from bilo_observator import maptypes, package, tilegrid
from bilo_observator.maptypes import TYPES, MapTypeError, fetch_type
from fake_wms import FAKE_KEY, http_error, png_bytes

AREA = tilegrid.bbox_from_centre(575_000, 6_225_000, 3)      # 3 x 3 km


class SizedWms:
    """Answers each GetMap with a PNG of the asked size; the colour is the request's number (so blocks differ)."""

    def __init__(self):
        self.requests = []
        self.failures = []

    def __call__(self, url, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.requests.append(q)
        if self.failures:
            raise self.failures.pop(0)
        w, h = int(q["WIDTH"]), int(q["HEIGHT"])
        return io.BytesIO(png_bytes(w, h, value=len(self.requests) % 200 + 20))


@pytest.fixture
def wms(monkeypatch):
    from orens.fetch import wms as orens_wms
    fake = SizedWms()
    monkeypatch.setattr(orens_wms, "urlopen", fake)
    return fake


def _package(tmp_path, complete=True):
    """A minimal S1 package folder (manifest only; the S7 types do not read the Kort25 tiles)."""
    folder = tmp_path / "pkg"
    folder.mkdir()
    m = {"format": 1, "complete": complete, "crs": "EPSG:25832", "series": "kort25", "area": list(AREA),
         "levels": [0, 1, 2, 3, 4, 5], "objects": {"keep": "me"}}
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return folder


def _files(folder, t):
    d = maptypes.type_folder(folder, t)
    return sorted(p.name for p in d.iterdir() if p.is_file())


# --- the grid ---------------------------------------------------------------------------------------------------------

def test_types_and_names():
    assert maptypes.parse_types(["VEKTOR", "dtk50"]) == [TYPES["dtk50"], TYPES["vektor"]]
    with pytest.raises(MapTypeError, match="unknown map type hoeje"):
        maptypes.parse_types(["hoeje"])
    assert maptypes.tile_name(TYPES["dtk50"], 1, 230, 202) == "dtk50_L1_230_202.png"


def test_blocks_cover_the_area_and_hold_whole_tiles_of_every_level():
    for t in TYPES.values():
        bl = maptypes.blocks(t, AREA)
        assert min(b.bbox[0] for b in bl) <= AREA[0] and max(b.bbox[2] for b in bl) >= AREA[2]
        assert min(b.bbox[1] for b in bl) <= AREA[1] and max(b.bbox[3] for b in bl) >= AREA[3]
        for b in bl:
            assert b.bbox[2] - b.bbox[0] == t.block_m
            for level, col, row in maptypes.block_tiles(t, b):
                size = 512 * 1.25 * 2 ** level
                x0, y1 = 400_000 + col * size, 6_420_000 - row * size
                assert b.bbox[0] <= x0 and x0 + size <= b.bbox[2] + 1e-6
                assert b.bbox[1] - 1e-6 <= y1 - size and y1 <= b.bbox[3]


def test_tile_counts_for_100_km_stay_under_the_limit_per_type():
    big = tilegrid.bbox_from_centre(650_000, 6_200_000, 100)
    for t in TYPES.values():
        bl, per_level = maptypes.plan(t, big)
        assert sum(per_level.values()) <= maptypes.MAX_TILES
    _, dtk50 = maptypes.plan(TYPES["dtk50"], big)
    assert 30_000 < sum(dtk50.values()) < 36_000
    assert list(dtk50) == [0, 1, 2]
    _, dtk100 = maptypes.plan(TYPES["dtk100"], big)
    assert list(dtk100) == [2] and sum(dtk100.values()) < 2_000


def test_the_same_tile_grid_as_s1_for_kort25():
    """A DTK50 tile has the same column, row and corners as S1's Kort25 tile of the same level."""
    t = TYPES["dtk50"]
    b = maptypes.blocks(t, AREA)[0]
    keys = {(lvl, c, r) for lvl, c, r in maptypes.block_tiles(t, b)}
    kort25 = {(k.level, k.col, k.row) for lvl, ks in tilegrid.plan_tiles(b.bbox, [0, 1, 2]).items() for k in ks}
    assert keys == kort25


# --- the fetch --------------------------------------------------------------------------------------------------------

def test_dtk50_one_request_per_block_and_every_tile(tmp_path, wms):
    folder = _package(tmp_path)
    t = TYPES["dtk50"]
    s = fetch_type(folder, t, FAKE_KEY)
    bl = maptypes.blocks(t, AREA)
    assert s.complete and s.made == len(bl) and len(wms.requests) == len(bl)
    q = wms.requests[0]
    assert q["LAYERS"] == "dtk_50_2017" and q["WIDTH"] == "2048" and q["HEIGHT"] == "2048"
    assert q["CRS"] == "EPSG:25832"
    expected = sorted(maptypes.tile_name(t, *k) for b in bl for k in maptypes.block_tiles(t, b))
    assert _files(folder, t) == expected
    for name in expected[:2] + expected[-2:]:
        with Image.open(maptypes.type_folder(folder, t) / name) as im:
            assert im.format == "PNG" and im.size == (512, 512)
    assert not (maptypes.type_folder(folder, t) / "work").exists() or \
        not any((maptypes.type_folder(folder, t) / "work").iterdir())
    m = package.read_manifest(folder)
    e = m["maps"]["dtk50"]
    assert e["complete"] is True and e["label"] == "DTK50" and e["levels"] == [0, 1, 2]
    assert e["tiles"]["total"] == len(expected)
    assert e["grid"] == {"origin": [400_000.0, 6_420_000.0], "tile_px": 512,
                         "metres_per_pixel": {"0": 1.25, "1": 2.5, "2": 5.0}}
    assert e["bytes"] == sum((maptypes.type_folder(folder, t) / n).stat().st_size for n in expected)
    assert m["objects"] == {"keep": "me"} and m["area"] == list(AREA)      # the rest of the manifest is kept


def test_dtk100_is_fetched_at_5_m(tmp_path, wms):
    folder = _package(tmp_path)
    fetch_type(folder, TYPES["dtk100"], FAKE_KEY)
    q = wms.requests[0]
    assert q["LAYERS"] == "dtk_100_2017" and q["WIDTH"] == "2048"
    box = [float(v) for v in q["BBOX"].split(",")]
    assert box[2] - box[0] == 2048 * 5.0
    assert all(n.startswith("dtk100_L2_") for n in _files(folder, TYPES["dtk100"]))


def test_coarse_levels_are_made_from_the_block(tmp_path, monkeypatch):
    folder = _package(tmp_path)
    t = TYPES["dtk50"]
    img = np.zeros((2048, 2048, 3), np.uint8)
    img[:1024, :1024] = 255                               # top-left quarter white
    fetch_type(folder, t, FAKE_KEY, raster_block=lambda *a: img)
    b = maptypes.blocks(t, AREA)[0]
    d = maptypes.type_folder(folder, t)
    l2 = np.asarray(Image.open(d / maptypes.tile_name(t, 2, b.col, b.row)))
    assert l2[:256, :256].min() == 255 and l2[256:, 256:].max() == 0
    l1 = np.asarray(Image.open(d / maptypes.tile_name(t, 1, b.col * 2 + 1, b.row * 2)))
    assert l1.max() == 0


def test_a_second_run_makes_no_requests_and_a_stop_continues(tmp_path, wms):
    folder = _package(tmp_path)
    t = TYPES["dtk50"]
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] > 2
    s = fetch_type(folder, t, FAKE_KEY, stop=stop)
    assert not s.complete and s.made == 2
    assert package.read_manifest(folder)["maps"]["dtk50"]["complete"] is False
    s = fetch_type(folder, t, FAKE_KEY)
    assert s.complete and s.made == len(maptypes.blocks(t, AREA)) - 2
    n = len(wms.requests)
    s = fetch_type(folder, t, None)                    # nothing missing: no key needed
    assert s.complete and s.made == 0 and len(wms.requests) == n


def test_a_broken_tile_refetches_its_block(tmp_path, wms):
    folder = _package(tmp_path)
    t = TYPES["dtk50"]
    fetch_type(folder, t, FAKE_KEY)
    n = len(wms.requests)
    name = _files(folder, t)[5]
    (maptypes.type_folder(folder, t) / name).write_bytes(b"not a png")
    s = fetch_type(folder, t, FAKE_KEY)
    assert s.made == 1 and len(wms.requests) == n + 1


def test_errors_stop_with_an_incomplete_entry_and_no_key_in_files(tmp_path, wms, capsys):
    from orens.fetch import FetchError
    folder = _package(tmp_path)
    wms.failures = [http_error(403)]
    with pytest.raises(FetchError) as e:
        fetch_type(folder, TYPES["dtk50"], FAKE_KEY)
    assert FAKE_KEY not in str(e.value)
    assert package.read_manifest(folder)["maps"]["dtk50"]["complete"] is False
    for p in folder.rglob("*"):
        if p.is_file():
            assert FAKE_KEY.encode() not in p.read_bytes()
    assert not list(folder.rglob("*.tmp"))


def test_the_package_must_be_complete_and_the_key_given(tmp_path, wms):
    with pytest.raises(MapTypeError, match="not a complete race package"):
        fetch_type(_package(tmp_path, complete=False), TYPES["dtk50"], FAKE_KEY)
    folder = tmp_path / "other"
    folder.mkdir()
    with pytest.raises(MapTypeError, match="manifest"):
        fetch_type(folder, TYPES["dtk50"], FAKE_KEY)
    (tmp_path / "pkg").rename(tmp_path / "pkg-old")
    with pytest.raises(MapTypeError, match="no Datafordeler API key"):
        fetch_type(_package(tmp_path), TYPES["dtk50"], None)
    assert wms.requests == []


def test_disk_space_is_checked_first(tmp_path, wms):
    with pytest.raises(MapTypeError, match="not enough disk space"):
        fetch_type(_package(tmp_path), TYPES["dtk50"], FAKE_KEY, free_bytes=lambda f: 10)
    assert wms.requests == []


def test_a_wrong_block_image_is_refused(tmp_path):
    folder = _package(tmp_path)
    with pytest.raises(MapTypeError, match="not 2048 x 2048"):
        fetch_type(folder, TYPES["dtk50"], FAKE_KEY, raster_block=lambda *a: np.zeros((100, 100, 3), np.uint8))


def test_nothing_is_written_outside_the_package_maps_folder_and_manifest(tmp_path, wms):
    folder = _package(tmp_path)
    before = {p for p in tmp_path.rglob("*")}
    fetch_type(folder, TYPES["dtk100"], FAKE_KEY)
    new = {p for p in tmp_path.rglob("*")} - before
    for p in new:
        rel = p.relative_to(folder)
        assert rel.parts[0] == "maps", rel
