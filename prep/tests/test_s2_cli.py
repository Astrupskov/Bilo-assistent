"""S2: the `intersections` command (fake WFS at orens.fetch.wms.urlopen; the key from a fake key helper)."""
import json
import urllib.error

import pytest

from bilo_observator import cli, roads, tilegrid
from fake_wfs import FAKE_KEY, FakeWfs, road

X0, Y0 = 575_000.0, 6_225_000.0
AREA = tilegrid.bbox_from_centre(X0, Y0, 2)


@pytest.fixture
def wfs(monkeypatch):
    from orens.fetch import wms
    monkeypatch.setattr(wms, "_pause", lambda s: None)
    fake = FakeWfs([road("v.1", (X0 - 500, Y0), (X0, Y0)), road("v.2", (X0, Y0), (X0 + 500, Y0)),
                    road("v.3", (X0, Y0), (X0, Y0 + 400)), road("v.4", (X0, Y0), (X0, Y0 - 300), cls=("Sti", "Sti"))])
    monkeypatch.setattr(wms, "urlopen", fake)
    return fake


@pytest.fixture
def key(monkeypatch):
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (FAKE_KEY, "store"))


@pytest.fixture
def no_key(monkeypatch):
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (None, None))


def _package(tmp_path):
    folder = tmp_path / "pkg"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "area": list(AREA), "levels": [5]}),
                                          encoding="utf-8")
    return folder


def _run(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


def test_help_lists_the_intersections_command(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["intersections", "--help"])
    assert e.value.code == 0 and "--package" in capsys.readouterr().out


def test_intersections_fetches_finds_and_reports(tmp_path, wfs, key, capsys):
    folder = _package(tmp_path)
    code, text = _run(["intersections", "--package", str(folder)], capsys)
    assert code == 0, text
    doc = json.loads((folder / "intersections" / "intersections.json").read_text(encoding="utf-8"))
    assert doc["points"] == [[X0, Y0, 3]]                       # the path does not count
    assert "1 intersections" in text and "Vej/Lille vej: 3" in text and "Sti/Sti: 1" in text
    assert "Time:" in text and FAKE_KEY not in text
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert m["intersections"]["count"] == 1 and m["levels"] == [5]


def test_a_second_run_works_offline_without_a_key(tmp_path, wfs, key, capsys, monkeypatch):
    folder = _package(tmp_path)
    assert _run(["intersections", "--package", str(folder)], capsys)[0] == 0
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (None, None))
    n = len(wfs.requests)
    code, text = _run(["intersections", "--package", str(folder)], capsys)
    assert code == 0, text
    assert len(wfs.requests) == n and "0 of 1 blocks to fetch" in text


def test_no_key_when_roads_must_be_fetched_is_exit_code_2(tmp_path, wfs, no_key, capsys):
    code, text = _run(["intersections", "--package", str(_package(tmp_path))], capsys)
    assert code == 2 and "API key" in text and wfs.requests == []


def test_a_folder_without_a_package_is_exit_code_2(tmp_path, wfs, key, capsys):
    code, text = _run(["intersections", "--package", str(tmp_path / "none")], capsys)
    assert code == 2 and "Error" in text and wfs.requests == []


def test_a_refused_key_is_exit_code_1_with_a_message_without_the_key(tmp_path, wfs, key, capsys):
    wfs.failures = [urllib.error.HTTPError("https://x/", 401, "Unauthorized", {}, None)]
    code, text = _run(["intersections", "--package", str(_package(tmp_path))], capsys)
    assert code == 1 and "run the same command again" in text and FAKE_KEY not in text


def test_ctrl_c_stops_with_exit_code_3(tmp_path, wfs, key, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_stop_requested", lambda: True)
    folder = _package(tmp_path)
    code, text = _run(["intersections", "--package", str(folder)], capsys)
    assert code == 3 and "run the same command again" in text
    assert not (folder / "intersections" / "intersections.json").exists()
    assert roads.missing_blocks(folder, AREA) == roads.blocks(AREA)


def test_an_answer_o_rens_cannot_store_is_exit_code_1_not_a_crash(tmp_path, wfs, key, capsys):
    rings = [[[X0, Y0, 1.0], [X0 + 1, Y0, 1.0], [X0, Y0 + 1, 1.0], [X0, Y0, 1.0]]] * 100_001
    wfs.features = [{"type": "Feature", "id": "big", "properties": {"vejmidtetype": "Vej", "vejkategori": "x"},
                     "geometry": {"type": "Polygon", "coordinates": rings}}]
    code, text = _run(["intersections", "--package", str(_package(tmp_path))], capsys)
    assert code == 1 and "could not be stored" in text and "Traceback" not in text and FAKE_KEY not in text


def test_control_codes_in_class_names_are_not_printed(tmp_path, wfs, key, capsys):
    wfs.features = [road("v.9", (X0, Y0), (X0 + 10, Y0), cls=("Vej", "x\x1b[2Jy"))]
    code, text = _run(["intersections", "--package", str(_package(tmp_path))], capsys)
    assert code == 0 and "\x1b" not in text and "Vej/x?[2Jy: 1" in text
