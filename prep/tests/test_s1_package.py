"""S1: fetching a race package's map tiles (HTTP mocked at orens.fetch.wms.urlopen; no network)."""

import numpy as np
import pytest
from PIL import Image

from bilo_observator import package, tilegrid
from bilo_observator.package import PackageError, fetch_package, read_manifest
from fake_wms import FAKE_KEY, FakeWms, http_error, network_error, png_bytes

AREA = tilegrid.bbox_from_centre(575_000, 6_225_000, 2)      # 2 x 2 km
LEVELS = [0, 1, 2, 3, 4, 5]


@pytest.fixture
def wms(monkeypatch):
    from orens.fetch import wms as orens_wms
    fake = FakeWms()
    monkeypatch.setattr(orens_wms, "urlopen", fake)
    return fake


def _expected_tiles(levels=LEVELS):
    return {lvl: tiles for lvl, tiles in tilegrid.plan_tiles(AREA, levels).items()}


def _fetch(out, **kw):
    kw.setdefault("pause", lambda s: None)
    return fetch_package(out, AREA, LEVELS, FAKE_KEY, **kw)


def _tile_files(out):
    return sorted(p.name for p in (out / "tiles").iterdir())


def test_a_small_area_writes_every_tile_and_a_complete_manifest(tmp_path, wms):
    out = tmp_path / "pkg"
    s = _fetch(out)
    expected = _expected_tiles()
    total = sum(len(v) for v in expected.values())
    assert s.complete and s.total == total and s.fetched == total and s.reused == 0
    assert len(wms.requests) == total
    assert _tile_files(out) == sorted(t.file_name for v in expected.values() for t in v)
    for name in _tile_files(out)[:3]:
        with Image.open(out / "tiles" / name) as im:
            assert im.format == "PNG" and im.size == (512, 512)
    m = read_manifest(out)
    assert m["format"] == 1 and m["complete"] is True
    assert m["crs"] == "EPSG:25832" and m["series"] == "kort25"
    assert m["area"] == list(AREA)
    assert m["levels"] == LEVELS
    assert m["tiles"]["total"] == total
    assert m["tiles"]["per_level"] == {str(k): len(v) for k, v in expected.items()}
    assert m["grid"]["tile_px"] == 512 and m["grid"]["origin"] == [400_000.0, 6_420_000.0]
    assert m["grid"]["metres_per_pixel"] == {str(k): 1.25 * 2 ** k for k in LEVELS}
    assert m["bytes"] == sum(p.stat().st_size for p in (out / "tiles").iterdir())
    assert m["fetch_seconds"] >= 0 and m["created"] and m["prep_version"]
    assert "orens_commit" in m


def test_requests_ask_for_the_tile_bbox_as_png_in_utm32(tmp_path, wms):
    _fetch(tmp_path / "pkg")
    q = wms.requests[0]
    assert q["CRS"] == "EPSG:25832" and q["FORMAT"] == "image/png" and q["LAYERS"] == "dtk25"
    assert q["WIDTH"] == "512" and q["HEIGHT"] == "512"


def test_a_second_run_makes_no_requests(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    n = len(wms.requests)
    s = _fetch(out)
    assert len(wms.requests) == n
    assert s.complete and s.fetched == 0 and s.reused == s.total


def test_a_broken_or_cut_off_tile_on_disk_is_fetched_again(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    names = _tile_files(out)
    (out / "tiles" / names[0]).write_bytes(png_bytes()[:200])            # cut off
    (out / "tiles" / names[1]).write_bytes(b"not a png at all")
    (out / "tiles" / names[2]).write_bytes(png_bytes(256, 256))           # wrong size
    n = len(wms.requests)
    s = _fetch(out)
    assert len(wms.requests) == n + 3 and s.fetched == 3 and s.complete
    for name in names[:3]:
        with Image.open(out / "tiles" / name) as im:
            assert im.size == (512, 512)


def test_a_stop_half_way_leaves_an_incomplete_manifest_and_the_next_run_finishes(tmp_path, wms):
    out = tmp_path / "pkg"
    calls = []

    def stop():
        calls.append(1)
        return len(calls) > 5

    s = _fetch(out, stop=stop)
    assert not s.complete and s.fetched == 5
    m = read_manifest(out)
    assert m["complete"] is False and m["tiles"]["total"] == s.total
    s2 = _fetch(out)
    assert s2.complete and s2.reused == 5 and s2.fetched == s.total - 5
    assert read_manifest(out)["complete"] is True


def test_a_network_error_is_retried_then_succeeds(tmp_path, wms):
    pauses = []
    wms.failures = [network_error(), http_error(503)]
    s = _fetch(tmp_path / "pkg", pause=pauses.append)
    assert s.complete
    assert pauses == [package.RETRY_PAUSE, package.RETRY_PAUSE]


def test_a_tile_failing_every_retry_stops_the_fetch_with_an_incomplete_manifest(tmp_path, wms):
    from orens.fetch import FetchError
    wms.failures = [network_error()] * (package.TILE_RETRIES + 1)
    out = tmp_path / "pkg"
    with pytest.raises(FetchError):
        _fetch(out)
    assert read_manifest(out)["complete"] is False


@pytest.mark.parametrize("failure", [http_error(403), http_error(401)])
def test_a_refused_key_stops_at_once(tmp_path, wms, failure):
    from orens.fetch import FetchError
    wms.failures = [failure]
    pauses = []
    with pytest.raises(FetchError) as e:
        _fetch(tmp_path / "pkg", pause=pauses.append)
    assert e.value.kind == "key" and pauses == [] and len(wms.requests) == 1
    assert FAKE_KEY not in str(e.value)


@pytest.mark.parametrize("body", [b"<ServiceExceptionReport>bad layer</ServiceExceptionReport>", b"GIF89a....",
                                  png_bytes(256, 256)])
def test_a_wrong_answer_stops_without_retry(tmp_path, wms, body):
    from orens.fetch import FetchError
    wms.failures = [body]
    with pytest.raises(FetchError):
        _fetch(tmp_path / "pkg")
    assert len(wms.requests) == 1


def test_no_temporary_files_are_left_after_a_failure(tmp_path, wms):
    from orens.fetch import FetchError
    out = tmp_path / "pkg"
    good = png_bytes()
    wms.failures = [good, good, b"x"]
    with pytest.raises(FetchError):
        _fetch(out)
    assert len(_tile_files(out)) == 2
    assert [p.name for p in out.rglob("*") if p.name.endswith(".tmp")] == []


def test_the_key_is_in_no_file_of_the_package(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    for p in out.rglob("*"):
        if p.is_file():
            assert FAKE_KEY.encode() not in p.read_bytes(), p


def test_nothing_is_written_outside_the_package_folder(tmp_path, wms):
    out = tmp_path / "a" / "pkg"
    _fetch(out)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a"]
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["pkg"]
    assert sorted(p.name for p in out.iterdir()) == ["manifest.json", "tiles"]


def test_another_area_in_the_same_folder_is_refused(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    other = tilegrid.bbox_from_centre(580_000, 6_225_000, 2)
    n = len(wms.requests)
    with pytest.raises(PackageError, match="another area"):
        fetch_package(out, other, LEVELS, FAKE_KEY, pause=lambda s: None)
    with pytest.raises(PackageError, match="another area"):
        fetch_package(out, AREA, [5], FAKE_KEY, pause=lambda s: None)
    assert len(wms.requests) == n


def test_a_folder_holding_other_files_is_refused(tmp_path, wms):
    out = tmp_path / "pkg"
    out.mkdir()
    (out / "notes.txt").write_text("mine")
    with pytest.raises(PackageError, match="not a race package"):
        _fetch(out)
    assert wms.requests == []


def test_too_little_disk_space_is_refused_before_any_request(tmp_path, wms):
    with pytest.raises(PackageError, match="disk"):
        _fetch(tmp_path / "pkg", free_bytes=lambda folder: 10)
    assert wms.requests == []


def test_a_broken_manifest_gives_a_readable_error(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    for text in ["{", "[]", '{"format": 99}', "x" * 10]:
        (out / "manifest.json").write_text(text)
        with pytest.raises(PackageError, match="manifest"):
            _fetch(out)


def test_a_huge_manifest_is_not_read(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    (out / "manifest.json").write_text(" " * (package.MANIFEST_MAX_BYTES + 1) + "{}")
    with pytest.raises(PackageError, match="manifest"):
        read_manifest(out)


def test_progress_is_reported_and_ends_at_the_total(tmp_path, wms, monkeypatch):
    monkeypatch.setattr(package, "PROGRESS_EVERY", 4)
    seen = []
    s = _fetch(tmp_path / "pkg", progress=seen.append)
    assert seen and seen[-1].done == s.total and seen[-1].total == s.total
    assert all(p.bytes >= 0 and p.seconds >= 0 for p in seen)
    assert [p.done for p in seen] == sorted(p.done for p in seen)


def test_tiles_saved_are_the_pixels_received(tmp_path, wms):
    out = tmp_path / "pkg"
    _fetch(out)
    with Image.open(out / "tiles" / _tile_files(out)[0]) as im:
        assert np.asarray(im.convert("RGB")).min() == 200


def test_an_interrupt_mid_way_leaves_an_incomplete_manifest(tmp_path, wms):
    out = tmp_path / "pkg"

    def stop():
        if len(wms.requests) >= 2:
            raise KeyboardInterrupt
        return False

    with pytest.raises(KeyboardInterrupt):
        _fetch(out, stop=stop)
    m = read_manifest(out)
    assert m["complete"] is False and m["bytes"] > 0
    assert _fetch(out).complete
