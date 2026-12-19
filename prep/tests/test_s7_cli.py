"""S7: the `maps` command (fake WMS at orens.fetch.wms.urlopen; the key from a fake key helper)."""
import re
import io
import json
import urllib.parse

import pytest

from bilo_observator import cli, maptypes, package, tilegrid
from fake_wms import FAKE_KEY, http_error, png_bytes

AREA = tilegrid.bbox_from_centre(575_000, 6_225_000, 2)


class SizedWms:
    def __init__(self):
        self.requests = []
        self.failures = []

    def __call__(self, url, timeout):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.requests.append(q)
        if self.failures:
            raise self.failures.pop(0)
        return io.BytesIO(png_bytes(int(q["WIDTH"]), int(q["HEIGHT"])))


@pytest.fixture
def wms(monkeypatch):
    from orens.fetch import wms as orens_wms
    fake = SizedWms()
    monkeypatch.setattr(orens_wms, "urlopen", fake)
    monkeypatch.setattr(orens_wms, "_pause", lambda s: None)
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
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "complete": True, "area": list(AREA),
                                                      "levels": [0]}), encoding="utf-8")
    return folder


def test_help_lists_the_types(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["maps", "--help"])
    assert e.value.code == 0
    assert "dtk50 dtk100 vektor hoeje lave" in capsys.readouterr().out


def test_maps_fetches_the_types_and_says_so(tmp_path, wms, key, capsys):
    folder = _package(tmp_path)
    assert cli.main(["maps", "--package", str(folder), "--types", "dtk50", "DTK100"]) == 0
    out = capsys.readouterr().out
    assert "DTK50:" in out and "DTK100:" in out and "Done: dtk50, dtk100" in out
    assert FAKE_KEY not in out
    m = package.read_manifest(folder)
    assert m["maps"]["dtk50"]["complete"] and m["maps"]["dtk100"]["complete"]


def test_offline_rerun_needs_no_key(tmp_path, wms, key, no_key, monkeypatch, capsys):
    folder = _package(tmp_path)
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (FAKE_KEY, "store"))
    assert cli.main(["maps", "--package", str(folder), "--types", "dtk100"]) == 0
    monkeypatch.setattr(keystore, "current_key", lambda: (None, None))
    n = len(wms.requests)
    assert cli.main(["maps", "--package", str(folder), "--types", "dtk100"]) == 0
    assert len(wms.requests) == n


def test_exit_codes(tmp_path, wms, no_key, capsys):
    folder = _package(tmp_path)
    assert cli.main(["maps", "--package", str(folder), "--types", "hoje"]) == 2
    assert "unknown map type" in capsys.readouterr().out
    assert cli.main(["maps", "--package", str(folder), "--types", "dtk50"]) == 2
    assert "no Datafordeler API key" in capsys.readouterr().out
    assert cli.main(["maps", "--package", str(tmp_path / "none"), "--types", "dtk50"]) == 2
    assert wms.requests == []


def test_a_403_stops_with_exit_1_and_no_key_in_the_output(tmp_path, wms, key, capsys):
    folder = _package(tmp_path)
    wms.failures = [http_error(403)]
    assert cli.main(["maps", "--package", str(folder), "--types", "dtk50"]) == 1
    out = capsys.readouterr().out
    assert "Fetch stopped" in out and FAKE_KEY not in out


def test_vektor_prints_its_fetch_progress(tmp_path, key, monkeypatch, capsys):
    from orens.fetch import wms as orens_wms
    from test_s7_maptypes import VectorWfs
    monkeypatch.setattr(orens_wms, "urlopen", VectorWfs({}))
    folder = _package(tmp_path)
    assert cli.main(["maps", "--package", str(folder), "--types", "vektor"]) == 0
    out = capsys.readouterr().out
    assert "First the GeoDanmark data is fetched" in out
    assert "3 blocks at a time" in out
    assert re.search(r"Vektor data: (\d+) of \1 blocks fetched", out)
    assert "blocks made" in out and FAKE_KEY not in out
