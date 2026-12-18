"""S2: road centre lines of a race area, fetched in blocks through O-Rens's `fetch_vector` (fake WFS; no network)."""
import json
import urllib.error

import numpy as np
import pytest

from bilo_observator import roads, tilegrid
from bilo_observator.roads import RoadsError
from fake_wfs import FAKE_KEY, FakeWfs, road

X0, Y0 = 575_000.0, 6_225_000.0
AREA = tilegrid.bbox_from_centre(X0, Y0, 2)               # 2 x 2 km


@pytest.fixture
def no_pause(monkeypatch):
    from orens.fetch import wms
    monkeypatch.setattr(wms, "_pause", lambda s: None)


@pytest.fixture
def wfs(monkeypatch, no_pause):
    from orens.fetch import wms
    fake = FakeWfs([
        road("v.1", (X0 - 500, Y0), (X0, Y0)),
        road("v.2", (X0, Y0), (X0 + 500, Y0)),
        road("v.3", (X0, Y0), (X0, Y0 + 400), cls=("Sti", "Gangsti")),
        road("v.4", (X0 - 900, Y0 - 900), (X0 + 900, Y0 - 900)),          # long: crosses block edges
    ])
    monkeypatch.setattr(wms, "urlopen", fake)
    return fake


def _package(tmp_path):
    folder = tmp_path / "pkg"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "area": list(AREA)}), encoding="utf-8")
    return folder


# --- blocks ---

def test_a_100_km_area_is_16_blocks_of_about_25_km_covering_the_area_and_its_margin():
    area = tilegrid.bbox_from_centre(575_000, 6_225_000, 100)
    bs = roads.blocks(area)
    assert len(bs) == 16
    assert sorted((b.col, b.row) for b in bs) == [(c, r) for c in range(4) for r in range(4)]
    for b in bs:
        assert b.bbox[2] - b.bbox[0] <= 25_250 + 1e-6 and b.bbox[3] - b.bbox[1] <= 25_250 + 1e-6
    assert min(b.bbox[0] for b in bs) == area[0] - 500 and min(b.bbox[1] for b in bs) == area[1] - 500
    assert max(b.bbox[2] for b in bs) == area[2] + 500 and max(b.bbox[3] for b in bs) == area[3] + 500
    total = sum((b.bbox[2] - b.bbox[0]) * (b.bbox[3] - b.bbox[1]) for b in bs)
    assert total == pytest.approx((area[2] - area[0] + 1000) * (area[3] - area[1] + 1000))   # no gaps or overlaps


def test_every_block_passes_o_rens_race_area_check():
    from orens.fetch import checked_race_area
    for b in roads.blocks(tilegrid.bbox_from_centre(575_000, 6_225_000, 100)):
        checked_race_area(b.bbox)


def test_a_small_area_is_one_block():
    (b,) = roads.blocks(AREA)
    assert b.bbox == (AREA[0] - 500, AREA[1] - 500, AREA[2] + 500, AREA[3] + 500)


def test_the_margin_stays_inside_denmark():
    from orens.geo import DENMARK_BBOX
    area = (DENMARK_BBOX[0], DENMARK_BBOX[1], DENMARK_BBOX[0] + 2000, DENMARK_BBOX[1] + 2000)
    (b,) = roads.blocks(area)
    assert b.bbox[0] == DENMARK_BBOX[0] and b.bbox[1] == DENMARK_BBOX[1]


@pytest.mark.parametrize("area", [(0.0, 0.0, 1000.0, 1000.0),                               # outside Denmark
                                  tilegrid.bbox_from_centre(575_000, 6_225_000, 101),     # over 100 km
                                  (575_000.0, 6_225_000.0, float("nan"), 6_226_000.0)])
def test_a_bad_area_is_refused_before_any_request(area, tmp_path, wfs):
    with pytest.raises(tilegrid.AreaError):
        roads.blocks(area)
    with pytest.raises(tilegrid.AreaError):
        roads.fetch_roads(_package(tmp_path), area, FAKE_KEY)
    assert wfs.requests == []


# --- fetch ---

def test_fetch_asks_for_current_road_centre_lines_of_each_block_once(tmp_path, wfs, monkeypatch):
    monkeypatch.setattr(roads, "BLOCK_M", 1000.0)
    folder = _package(tmp_path)
    s = roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert s.blocks == 9 and s.fetched == 9
    boxes = {q["bbox"] for q in wfs.requests}
    assert len(boxes) == 9
    q = wfs.requests[0]
    assert q["_url"] == "https://wfs.datafordeler.dk/GEODKV/GEODKV_WFS/1.0.0/WFS"
    assert q["typeNames"] == "geodkv_v001:vejmidte_current" and q["apikey"] == FAKE_KEY
    files = sorted(p.name for p in (folder / "intersections" / "roads").iterdir())
    assert files == sorted(f"vejmidte_{c}_{r}.sqlite" for c in range(3) for r in range(3))
    assert roads.missing_blocks(folder, AREA) == []


def test_a_second_fetch_makes_no_requests(tmp_path, wfs):
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    n = len(wfs.requests)
    s = roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert len(wfs.requests) == n and s.fetched == 0 and s.blocks == 1


def test_a_broken_block_file_is_fetched_again(tmp_path, wfs):
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    (b,) = roads.blocks(AREA)
    roads.block_file(folder, b).write_bytes(b"not a database")
    assert roads.missing_blocks(folder, AREA) == [b]
    s = roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert s.fetched == 1 and roads.missing_blocks(folder, AREA) == []


def test_a_stopped_fetch_keeps_the_finished_blocks_and_continues(tmp_path, wfs, monkeypatch):
    from orens.fetch import FetchStopped
    monkeypatch.setattr(roads, "BLOCK_M", 1000.0)
    folder = _package(tmp_path)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 4
    with pytest.raises(FetchStopped):
        roads.fetch_roads(folder, AREA, FAKE_KEY, stop=stop)
    assert len(roads.missing_blocks(folder, AREA)) == 5
    s = roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert s.fetched == 5 and roads.missing_blocks(folder, AREA) == []


def test_progress_is_told_after_each_block(tmp_path, wfs, monkeypatch):
    monkeypatch.setattr(roads, "BLOCK_M", 1000.0)
    seen = []
    roads.fetch_roads(_package(tmp_path), AREA, FAKE_KEY, progress=lambda done, total: seen.append((done, total)))
    assert seen[-1] == (9, 9) and len(seen) == 9


def test_a_network_error_is_tried_again(tmp_path, wfs):
    wfs.failures = [urllib.error.URLError("connection refused")]
    s = roads.fetch_roads(_package(tmp_path), AREA, FAKE_KEY)
    assert s.fetched == 1


def test_a_refused_key_stops_at_once_with_a_message_without_the_key(tmp_path, wfs):
    from orens.fetch import FetchError
    wfs.failures = [urllib.error.HTTPError("https://x/?apikey=" + FAKE_KEY, 403, "Forbidden", {}, None)]
    folder = _package(tmp_path)
    with pytest.raises(FetchError) as e:
        roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert FAKE_KEY not in str(e.value)
    assert len(wfs.requests) == 1
    assert roads.missing_blocks(folder, AREA) == roads.blocks(AREA)


def test_the_key_is_in_no_file_of_the_package(tmp_path, wfs):
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    for p in folder.rglob("*"):
        if p.is_file():
            assert FAKE_KEY.encode() not in p.read_bytes(), p


def test_nothing_is_written_outside_the_package_folder(tmp_path, wfs):
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pkg"]
    assert sorted(p.name for p in folder.iterdir()) == ["intersections", "manifest.json"]


# --- reading the roads back ---

def test_read_roads_gives_each_line_once_with_class_status_and_heights(tmp_path, wfs, monkeypatch):
    monkeypatch.setattr(roads, "BLOCK_M", 1000.0)
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    rs = roads.read_roads(folder, AREA)
    assert sorted(r.cls for r in rs) == ["Sti/Gangsti", "Vej/Lille vej", "Vej/Lille vej", "Vej/Lille vej"]
    long = [r for r in rs if r.xy[0, 1] == Y0 - 900]
    assert len(long) == 1                                       # fetched in 3 blocks, kept once
    np.testing.assert_allclose(long[0].xy, [[X0 - 900, Y0 - 900], [X0 + 900, Y0 - 900]])
    np.testing.assert_allclose(long[0].z, [10.0, 10.0])
    assert all(r.status == "Gældende" for r in rs)


def test_read_roads_refuses_when_a_block_is_missing(tmp_path):
    with pytest.raises(RoadsError, match="not fetched"):
        roads.read_roads(_package(tmp_path), AREA)


def test_a_truncated_block_file_is_fetched_again_and_read_refuses_it_with_a_message(tmp_path, wfs):
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    (b,) = roads.blocks(AREA)
    path = roads.block_file(folder, b)
    data = path.read_bytes()
    path.write_bytes(data[:len(data) // 2])
    assert roads.missing_blocks(folder, AREA) == [b]                 # not a crash
    with pytest.raises(RoadsError):
        roads.read_roads(folder, AREA)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert roads.missing_blocks(folder, AREA) == []


def test_twin_lines_with_another_status_are_both_kept(tmp_path, monkeypatch, no_pause):
    from orens.fetch import wms
    monkeypatch.setattr(wms, "urlopen", FakeWfs([road("v.1", (X0, Y0), (X0 + 100, Y0)),
                                                 road("v.2", (X0, Y0), (X0 + 100, Y0), status="Projekt godkendt")]))
    folder = _package(tmp_path)
    roads.fetch_roads(folder, AREA, FAKE_KEY)
    assert sorted(r.status for r in roads.read_roads(folder, AREA)) == ["Gældende", "Projekt godkendt"]
