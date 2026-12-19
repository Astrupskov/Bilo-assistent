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
    with pytest.raises(MapTypeError, match="unknown map type hoje"):
        maptypes.parse_types(["hoje"])
    assert [t.name for t in maptypes.parse_types(["LAVE", "hoeje"])] == ["hoeje", "lave"]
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


@pytest.mark.parametrize("name, layer, host", [("hoeje", "dtk_hoeje_maalebordsblade", "HoejeMaalebordsblade"),
                                               ("lave", "dtk_lave_maalebordsblade", "LaveMaalebordsblade")])
def test_maalebordsblade_are_fetched_at_2_5_m_from_their_own_service(tmp_path, monkeypatch, name, layer, host):
    from orens.fetch import wms as orens_wms
    urls = []
    fake = SizedWms()

    def opener(url, timeout):
        urls.append(url)
        return fake(url, timeout)
    monkeypatch.setattr(orens_wms, "urlopen", opener)
    folder = _package(tmp_path)
    t = TYPES[name]
    s = fetch_type(folder, t, FAKE_KEY)
    q = fake.requests[0]
    assert q["LAYERS"] == layer and q["WIDTH"] == "2048"
    box = [float(v) for v in q["BBOX"].split(",")]
    assert box[2] - box[0] == 2048 * 2.5
    assert box == list(maptypes.blocks(t, AREA)[0].bbox)                  # review L2: exactly the block, not snapped
    assert all(abs(v / 2.0 - round(v / 2.0)) < 1e-9 for v in box)       # every edge on the 2.0 m grid
    assert f"/{host}/" in urls[0]
    names = _files(folder, t)
    assert s.complete and names and all(n.startswith(f"{name}_L1_") or n.startswith(f"{name}_L2_") for n in names)
    assert package.read_manifest(folder)["maps"][name]["grid"]["metres_per_pixel"] == {"1": 2.5, "2": 5.0}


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


# --- Vektor -----------------------------------------------------------------------------------------------------------

class VectorWfs:
    """A fake GeoDanmark WFS for every Vektor layer: `features` {layer: [GeoJSON feature]}; other layers are empty."""

    def __init__(self, features):
        self.features = features
        self.requests = []

    def __call__(self, url, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.requests.append(q)
        layer = q["typeNames"].split(":")[1].removesuffix("_current")
        box = [float(v) for v in q["bbox"].split(",")[:4]]
        feats = [f for f in self.features.get(layer, []) if _touches(f, box)]
        start, count = int(q["startIndex"]), int(q["count"])
        page = feats[start:start + count]
        doc = {"type": "FeatureCollection", "features": page, "numberReturned": len(page), "numberMatched": len(feats)}
        return io.BytesIO(json.dumps(doc).encode())


def _touches(f, box):
    c = f["geometry"]["coordinates"]
    pts = c if f["geometry"]["type"] == "LineString" else c[0]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs) <= box[2] and max(xs) >= box[0] and min(ys) <= box[3] and max(ys) >= box[1]


def _road(fid, *pts):
    return {"type": "Feature", "id": fid, "geometry": {"type": "LineString",
                                                       "coordinates": [[x, y, 10.0] for x, y in pts]},
            "properties": {"vejmidtetype": "Vej", "vejkategori": "Mellem vej", "status": "Gældende"}}


def _building(fid, x, y, s=20.0):
    ring = [[x, y, 10.0], [x + s, y, 10.0], [x + s, y + s, 10.0], [x, y + s, 10.0], [x, y, 10.0]]
    return {"type": "Feature", "id": fid, "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {"status": "Gældende"}}


@pytest.fixture
def vector_area():
    """A road across the whole test area (east-west through the middle) and a building."""
    cx, cy = (AREA[0] + AREA[2]) / 2, (AREA[1] + AREA[3]) / 2
    return {"vejmidte": [_road("r1", (AREA[0] - 1000, cy), (AREA[2] + 1000, cy))],
            "bygning": [_building("b1", cx + 300, cy + 300)]}, (cx, cy)


def test_vektor_is_fetched_per_vector_block_and_drawn_block_by_block(tmp_path, monkeypatch, vector_area):
    from orens.fetch import wms as orens_wms
    features, (cx, cy) = vector_area
    fake = VectorWfs(features)
    monkeypatch.setattr(orens_wms, "urlopen", fake)
    folder = _package(tmp_path)
    t = TYPES["vektor"]
    drawn = []
    real_draw = maptypes.draw_vector_block

    def draw(store, t_, b):
        img = real_draw(store, t_, b)
        drawn.append((b, img.shape))
        return img
    s = fetch_type(folder, t, FAKE_KEY, draw_block=draw)
    bl = maptypes.blocks(t, AREA)
    assert s.complete and s.made == len(bl) and len(drawn) == len(bl)
    assert all(shape == (2048, 2048) for _, shape in drawn)              # one block at a time, never the whole area
    vblocks = {maptypes.vector_block_of(b) for b in bl}
    layers = {q["typeNames"] for q in fake.requests}
    assert "geodkv_v001:vejmidte_current" in layers and "geodkv_v001:bygning_current" in layers
    for vb in vblocks:
        assert maptypes.vector_file(folder, t, *vb).is_file()
    # the road's black edges are on the level-0 tile it crosses, in the right rows (white middle, Kort25 widths)
    lvl, col, row = 0, int((cx - 400_000) // 640), int((6_420_000 - cy) // 640)
    tile = np.asarray(Image.open(maptypes.type_folder(folder, t) / maptypes.tile_name(t, lvl, col, row)))
    y = int(round((6_420_000 - row * 640 - cy) / 1.25))
    assert tile.ndim == 2 and tile[max(0, y - 10):y + 11, :].min() == 0
    assert tile[y, :].min() == 255
    # the building (20 x 20 m) is filled black at its place, and the ground between road and building is white
    bx, by = cx + 310, cy + 310
    col, row = int((bx - 400_000) // 640), int((6_420_000 - by) // 640)
    tile = np.asarray(Image.open(maptypes.type_folder(folder, t) / maptypes.tile_name(t, 0, col, row)))
    px, py = int((bx - 400_000 - col * 640) / 1.25), int((6_420_000 - row * 640 - by) / 1.25)
    assert tile[py, px] == 0
    gx, gy = cx + 310, cy + 150
    col, row = int((gx - 400_000) // 640), int((6_420_000 - gy) // 640)
    tile = np.asarray(Image.open(maptypes.type_folder(folder, t) / maptypes.tile_name(t, 0, col, row)))
    assert tile[int((6_420_000 - row * 640 - gy) / 1.25), int((gx - 400_000 - col * 640) / 1.25)] == 255
    # a second run fetches and draws nothing
    n = len(fake.requests)
    s = fetch_type(folder, t, None)
    assert s.made == 0 and len(fake.requests) == n


def test_vektor_blocks_join_without_a_seam(tmp_path, monkeypatch, vector_area):
    """Two neighbouring blocks drawn one at a time give the same pixels as one drawing of both."""
    from orens import vector_store
    from orens.core import vector_map
    from orens.fetch import fetch_vector
    from orens.fetch import wms as orens_wms
    features, (cx, cy) = vector_area
    monkeypatch.setattr(orens_wms, "urlopen", VectorWfs(features))
    t = TYPES["vektor"]
    b = [x for x in maptypes.blocks(t, AREA) if x.bbox[1] <= cy < x.bbox[3]][:2]
    assert b[0].bbox[2] == b[1].bbox[0]
    path = tmp_path / "v.sqlite"
    fetch_vector(maptypes.vector_bbox(t, *maptypes.vector_block_of(b[0])), path, FAKE_KEY)
    with vector_store.open_store(path) as store:
        left = maptypes.draw_vector_block(store, t, b[0])
        right = maptypes.draw_vector_block(store, t, b[1])
        both = vector_map.preview_image(store, vector_map.original_groups(),
                                        (b[0].bbox[0], b[0].bbox[1], b[1].bbox[2], b[1].bbox[3]), mpp=1.25)
    assert np.array_equal(np.hstack([left, right]), both)


def test_vector_fetch_box_has_a_margin():
    t = TYPES["vektor"]
    b = maptypes.blocks(t, AREA)[0]
    box = maptypes.vector_bbox(t, *maptypes.vector_block_of(b))
    assert box[0] <= b.bbox[0] - maptypes.VECTOR_MARGIN_M and box[3] >= b.bbox[3] + maptypes.VECTOR_MARGIN_M
    assert box[2] - box[0] <= 50_000


def test_a_broken_fetch_time_in_the_manifest_is_not_read(tmp_path, wms):
    folder = _package(tmp_path)
    m = package.read_manifest(folder)
    m["maps"] = {"dtk100": {"fetch_seconds": "nan"}}
    package._write_manifest(folder, m)
    s = fetch_type(folder, TYPES["dtk100"], FAKE_KEY)
    e = package.read_manifest(folder)["maps"]["dtk100"]
    assert s.complete and isinstance(e["fetch_seconds"], float) and e["fetch_seconds"] < 60


def test_vektor_fetch_reports_progress_per_page_layer_and_block(tmp_path, monkeypatch, vector_area):
    from orens.fetch import wms as orens_wms
    features, _ = vector_area
    monkeypatch.setattr(orens_wms, "urlopen", VectorWfs(features))
    seen = []
    fetch_type(_package(tmp_path), TYPES["vektor"], FAKE_KEY, vector_progress=seen.append)
    vbs = {maptypes.vector_block_of(b) for b in maptypes.blocks(TYPES["vektor"], AREA)}
    assert {p.blocks for p in seen} == {len(vbs)}
    assert any(p.layer == "vejmidte" and p.features == 1 for p in seen)
    done = [p for p in seen if p.layers_done == p.layers and p.layers > 0]
    assert sorted({p.block for p in done}) == list(range(1, len(vbs) + 1))
    assert all(b.seconds >= a.seconds for a, b in zip(seen, seen[1:]))


def test_only_the_planned_resample_warning_is_hidden(tmp_path, monkeypatch):
    """S7 step 2 security review L3: a different warning from the fetch still reaches the user."""
    import warnings
    import orens.fetch

    def fake_fetch(bbox, out, key, **kw):
        warnings.warn("2.5 m/px is not 2.0/n, so the server will resample (softer edges, more colors)", UserWarning)
        warnings.warn("something else", UserWarning)
        raise RuntimeError("stop here")
    monkeypatch.setattr(orens.fetch, "fetch_area", fake_fetch)
    t = TYPES["hoeje"]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        with pytest.raises(RuntimeError):
            maptypes._raster_block(_package(tmp_path), t, maptypes.blocks(t, AREA)[0], FAKE_KEY)
    assert [str(w.message) for w in seen] == ["something else"]


def _fake_vector_fetch(monkeypatch, behave):
    import orens.fetch
    monkeypatch.setattr(orens.fetch, "fetch_vector", behave)


def test_vektor_fetches_3_blocks_at_a_time_and_reports_from_one_thread_at_a_time(tmp_path, monkeypatch):
    """Product owner, 2026-12-19: 3 vector blocks at the same time (GeoDanmark is the wait)."""
    import threading
    import time as _time
    lock, running, most, inside = threading.Lock(), [0], [0], [0]

    def fetch(bbox, out, key, progress=None, layer_progress=None, stop=None):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        for layer in range(3):
            layer_progress(layer, 3, "vejmidte", layer)
            _time.sleep(0.02)
            progress(layer + 1, 3)
        with lock:
            running[0] -= 1
    _fake_vector_fetch(monkeypatch, fetch)
    seen = []

    def progress(p):
        inside[0] += 1
        assert inside[0] == 1                        # never two callbacks at once
        seen.append(p)
        _time.sleep(0.001)
        inside[0] -= 1
    stores = maptypes._VectorStores(_package(tmp_path), TYPES["vektor"], FAKE_KEY, None)
    assert stores.fetch([(c, 0) for c in range(7)], progress) == 7
    assert most[0] == maptypes.VECTOR_PARALLEL == 3
    assert [p.fetched for p in seen if p.layers_done == p.layers and not p.layer] == list(range(1, 8))
    assert all(b.seconds >= a.seconds for a, b in zip(seen, seen[1:]))


def test_a_failing_vector_block_stops_the_others_and_its_error_is_raised(tmp_path, monkeypatch):
    import threading
    from orens.fetch import FetchError
    started = []
    lock = threading.Lock()

    def fetch(bbox, out, key, progress=None, layer_progress=None, stop=None):
        with lock:
            started.append(bbox)
            n = len(started)
        if n == 1:
            raise FetchError("server said no")
        for _ in range(200):
            if stop():
                raise FetchError("stopped")
            threading.Event().wait(0.005)
    _fake_vector_fetch(monkeypatch, fetch)
    stores = maptypes._VectorStores(_package(tmp_path), TYPES["vektor"], FAKE_KEY, None)
    with pytest.raises(FetchError, match="server said no"):
        stores.fetch([(c, 0) for c in range(9)])
    assert len(started) <= 3                          # the queued blocks were not started
