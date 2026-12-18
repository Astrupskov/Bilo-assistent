"""S3: the `objects` command (offline; no key, no network)."""
import cv2
import pytest

from bilo_observator import cli, objects
from s3_maps import make_package, rgb_of, white


def _run(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.fixture
def pkg(tmp_path):
    img = white(1024, 1024)
    cv2.circle(img, (100, 100), 7, rgb_of("hedge"), -1, cv2.LINE_8)
    cv2.rectangle(img, (480, 100), (559, 159), rgb_of("building"), -1)
    folder = tmp_path / "pkg"
    make_package(folder, img, 300, 300)
    return folder


def test_help_lists_objects(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    assert "objects" in capsys.readouterr().out


def test_objects_on_a_package_prints_the_counts(pkg, capsys):
    code, out = _run(["objects", "--package", str(pkg)], capsys)
    assert code == 0
    assert "Done: 2 objects" in out
    assert "Trægruppe: 1" in out and "Bygning: 1" in out
    assert (pkg / "objects" / "objects.bin").is_file()


def test_a_missing_package_gives_exit_code_2(tmp_path, capsys):
    code, out = _run(["objects", "--package", str(tmp_path / "nothing")], capsys)
    assert code == 2 and "Error:" in out and "Traceback" not in out


def test_an_incomplete_package_gives_exit_code_2(tmp_path, capsys):
    folder = tmp_path / "pkg"
    make_package(folder, white(512, 512), 300, 300, complete=False)
    code, out = _run(["objects", "--package", str(folder)], capsys)
    assert code == 2 and "not complete" in out


def test_ctrl_c_stops_after_the_current_block(pkg, capsys, monkeypatch):
    monkeypatch.setattr(objects, "BLOCK_TILES", 1)
    monkeypatch.setattr(cli, "_stop_requested", lambda: True)
    code, out = _run(["objects", "--package", str(pkg)], capsys)
    assert code == 3 and "Run the same command again" in out
    monkeypatch.setattr(cli, "_stop_requested", lambda: False)
    code, out = _run(["objects", "--package", str(pkg)], capsys)
    assert code == 0
