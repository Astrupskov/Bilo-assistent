"""S1: the `fetch` command (HTTP mocked at orens.fetch.wms.urlopen; the key comes from a fake key helper)."""
import json

import pytest

from bilo_observator import cli, package
from fake_wms import FAKE_KEY, FakeWms, http_error

CENTRE = ["575000", "6225000"]


@pytest.fixture
def wms(monkeypatch):
    from orens.fetch import wms as orens_wms
    fake = FakeWms()
    monkeypatch.setattr(orens_wms, "urlopen", fake)
    return fake


@pytest.fixture
def key(monkeypatch):
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (FAKE_KEY, "store"))


@pytest.fixture
def no_key(monkeypatch):
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (None, None))


def _run(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


def test_help_lists_fetch(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0 and "fetch" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["fetch", "--help"])
    text = capsys.readouterr().out
    assert e.value.code == 0 and "--centre" in text and "--bbox" in text and "--out" in text


def test_fetch_by_centre_writes_a_package_and_reports_size_and_time(tmp_path, wms, key, capsys):
    out = tmp_path / "pkg"
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(out)], capsys)
    assert code == 0, text
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert m["complete"] is True and m["levels"] == [0, 1, 2, 3, 4, 5]
    assert m["area"] == [574_000.0, 6_224_000.0, 576_000.0, 6_226_000.0]
    assert f"{m['tiles']['total']:,} tiles" in text
    assert "MB" in text and "Time:" in text
    assert FAKE_KEY not in text


def test_fetch_by_bbox_and_levels(tmp_path, wms, key, capsys):
    out = tmp_path / "pkg"
    code, text = _run(["fetch", "--bbox", "574000", "6224000", "576000", "6226000", "--levels", "4-5",
                       "--out", str(out)], capsys)
    assert code == 0, text
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8"))["levels"] == [4, 5]


def test_centre_and_bbox_together_are_refused(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["fetch", "--centre", *CENTRE, "--bbox", "1", "2", "3", "4", "--out", str(tmp_path / "p")])
    assert e.value.code == 2


def test_an_area_is_required(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["fetch", "--out", str(tmp_path / "p")])
    assert e.value.code == 2


@pytest.mark.parametrize("args", [
    ["--centre", "nan", "6225000"],
    ["--centre", "100000", "6225000"],
    ["--centre", *CENTRE, "--size-km", "101"],
    ["--centre", *CENTRE, "--levels", "0-9"],
])
def test_a_bad_area_gives_exit_code_2_and_makes_no_request(tmp_path, wms, key, capsys, args):
    code, text = _run(["fetch", *args, "--out", str(tmp_path / "p")], capsys)
    assert code == 2 and "Error" in text
    assert wms.requests == []
    assert not (tmp_path / "p").exists()


def test_no_key_gives_a_clear_message_and_exit_code_2(tmp_path, wms, no_key, capsys):
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 2 and "key" in text.lower()
    assert wms.requests == []


def test_a_key_store_that_cannot_be_read_counts_as_no_key(tmp_path, wms, monkeypatch, capsys):
    from orens import keystore

    def broken():
        raise keystore.KeyStoreError("Windows Credential Manager is only available on Windows")
    monkeypatch.setattr(keystore, "current_key", broken)
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 2 and "key" in text.lower()


def test_a_refused_key_gives_exit_code_1_without_the_key(tmp_path, wms, key, capsys):
    wms.failures = [http_error(403)]
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 1 and "403" in text and FAKE_KEY not in text
    assert "again" in text.lower()


def test_a_stopped_fetch_gives_exit_code_3_and_says_how_to_continue(tmp_path, wms, key, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_stop_requested", lambda: len(wms.requests) >= 3)
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 3 and "same command" in text.lower()
    assert len(wms.requests) == 3


def test_another_area_in_the_package_folder_gives_exit_code_2(tmp_path, wms, key, capsys):
    out = str(tmp_path / "p")
    assert _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", out], capsys)[0] == 0
    code, text = _run(["fetch", "--centre", "580000", "6225000", "--size-km", "2", "--out", out], capsys)
    assert code == 2 and "another area" in text


def test_progress_lines_are_printed(tmp_path, wms, key, monkeypatch, capsys):
    monkeypatch.setattr(package, "PROGRESS_EVERY", 5)
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 0 and text.count("left") >= 2


def test_ctrl_c_asks_to_stop_and_a_second_one_stops_at_once(capsys):
    cli._stop["asked"] = False
    cli._on_ctrl_c(2, None)
    assert cli._stop_requested() and "Stopping" in capsys.readouterr().out
    with pytest.raises(KeyboardInterrupt):
        cli._on_ctrl_c(2, None)
    cli._stop["asked"] = False


def test_an_interrupted_fetch_gives_exit_code_3(tmp_path, wms, key, monkeypatch, capsys):
    def interrupt():
        if len(wms.requests) >= 2:
            raise KeyboardInterrupt
        return False
    monkeypatch.setattr(cli, "_stop_requested", interrupt)
    code, text = _run(["fetch", "--centre", *CENTRE, "--size-km", "2", "--out", str(tmp_path / "p")], capsys)
    assert code == 3 and "same command" in text
