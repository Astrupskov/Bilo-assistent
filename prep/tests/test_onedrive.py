"""Standard (product owner, 2026-12-19): every `.bilo` file `pack` writes is also copied to <OneDrive>\\Bilo-Assistent."""
import os

import pytest

from bilo_observator import onedrive


def _file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_the_default_folder_is_bilo_pakker_in_the_onedrive_folder(tmp_path):
    root = tmp_path / "OneDrive"
    root.mkdir()
    assert onedrive.default_folder({"OneDrive": str(root)}) == root / "Bilo-Assistent"


def test_a_personal_or_work_onedrive_is_used_when_the_default_is_not_set(tmp_path):
    work = tmp_path / "OneDrive - Firma"
    work.mkdir()
    assert onedrive.default_folder({"OneDriveCommercial": str(work)}) == work / "Bilo-Assistent"


def test_no_onedrive_gives_none(tmp_path):
    assert onedrive.default_folder({}) is None
    assert onedrive.default_folder({"OneDrive": str(tmp_path / "missing")}) is None
    assert onedrive.default_folder({"OneDrive": "  "}) is None


def test_the_files_are_copied_under_their_own_names_into_a_new_folder(tmp_path):
    a = _file(tmp_path / "packages" / "trial.bilo", b"package")
    b = _file(tmp_path / "packages" / "trial.dtk50.bilo", b"map type")
    folder = tmp_path / "OneDrive" / "Bilo-Assistent"
    copied = onedrive.copy_files([a, b], folder)
    assert [c.path for c in copied] == [folder / "trial.bilo", folder / "trial.dtk50.bilo"]
    assert all(c.changed for c in copied)
    assert (folder / "trial.bilo").read_bytes() == b"package"
    assert (folder / "trial.dtk50.bilo").read_bytes() == b"map type"
    assert sorted(os.listdir(folder)) == ["trial.bilo", "trial.dtk50.bilo"]      # no temp files left


def test_an_unchanged_file_is_not_copied_again_and_a_changed_one_is_replaced(tmp_path):
    a = _file(tmp_path / "trial.bilo", b"version 1")
    folder = tmp_path / "Bilo-Assistent"
    onedrive.copy_files([a], folder)
    before = (folder / "trial.bilo").stat().st_mtime_ns
    assert onedrive.copy_files([a], folder)[0].changed is False
    assert (folder / "trial.bilo").stat().st_mtime_ns == before
    a.write_bytes(b"version 2")                                                    # same size, other bytes
    assert onedrive.copy_files([a], folder)[0].changed is True
    assert (folder / "trial.bilo").read_bytes() == b"version 2"


def test_other_files_in_the_folder_are_left_alone(tmp_path):
    folder = tmp_path / "Bilo-Assistent"
    other = _file(folder / "last-year.bilo", b"old race")
    onedrive.copy_files([_file(tmp_path / "trial.bilo", b"x")], folder)
    assert other.read_bytes() == b"old race"


def test_a_failed_copy_leaves_no_temp_file_and_gives_a_readable_error(tmp_path, monkeypatch):
    folder = tmp_path / "Bilo-Assistent"
    folder.mkdir()

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(onedrive.shutil, "copyfileobj", full)
    with pytest.raises(onedrive.OneDriveError, match="No space left"):
        onedrive.copy_files([_file(tmp_path / "trial.bilo", b"x")], folder)
    assert os.listdir(folder) == []


def test_a_target_that_is_not_a_plain_file_is_refused(tmp_path):
    folder = tmp_path / "Bilo-Assistent"
    (folder / "trial.bilo").mkdir(parents=True)
    with pytest.raises(onedrive.OneDriveError, match="not a plain file"):
        onedrive.copy_files([_file(tmp_path / "trial.bilo", b"x")], folder)


def test_the_tests_never_see_the_real_onedrive():
    assert not any(os.environ.get(n) for n in onedrive.ENV_NAMES)


# The `pack` command: the packing itself is S4/S7's (tested there); here a fake pack writes the files, so these tests
# check only what the command does with them.
def _fake_pack(monkeypatch, tmp_path, types=()):
    import sys
    import types as pytypes
    from dataclasses import dataclass, field
    from pathlib import Path

    import bilo_observator
    from bilo_observator import cli

    @dataclass(frozen=True)
    class TypeFile:
        type: str
        path: Path
        tiles: int
        bytes: int

    @dataclass(frozen=True)
    class Summary:
        path: Path
        tiles: int
        bytes: int
        seconds: float
        skipped: int = 0
        left_out: list = field(default_factory=list)
        maps: list = field(default_factory=list)

    def pack_package(package):
        package = Path(package)
        main = _file(package.parent / f"{package.name}.bilo", b"package")
        maps = [TypeFile(t, _file(package.parent / f"{package.name}.{t}.bilo", t.encode()), 1, len(t)) for t in types]
        return Summary(main, 4, 7, 0.1, maps=maps)

    fake = pytypes.SimpleNamespace(pack_package=pack_package, PackError=type("PackError", (ValueError,), {}))
    monkeypatch.setitem(sys.modules, "bilo_observator.pack", fake)
    monkeypatch.setattr(bilo_observator, "pack", fake, raising=False)
    monkeypatch.setattr(cli.orens_link, "ensure_importable", lambda: None)
    return tmp_path / "packages" / "trial"


def _run(args, capsys):
    from bilo_observator import cli
    code = cli.main(args)
    return code, capsys.readouterr().out


def test_pack_copies_the_package_and_every_map_type_file_to_onedrive(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path, types=("dtk50", "vektor"))
    root = tmp_path / "OneDrive"
    root.mkdir()
    monkeypatch.setenv("OneDrive", str(root))
    code, out = _run(["pack", "--package", str(pkg)], capsys)
    assert code == 0, out
    assert sorted(os.listdir(root / "Bilo-Assistent")) == ["trial.bilo", "trial.dtk50.bilo", "trial.vektor.bilo"]
    assert (pkg.parent / "trial.bilo").is_file()                       # the file next to the package stays
    assert str(root / "Bilo-Assistent") in out and "trial.vektor.bilo: copied" in out


def test_pack_says_when_a_file_was_already_in_onedrive(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path)
    root = tmp_path / "OneDrive"
    root.mkdir()
    monkeypatch.setenv("OneDrive", str(root))
    _run(["pack", "--package", str(pkg)], capsys)
    code, out = _run(["pack", "--package", str(pkg)], capsys)
    assert code == 0 and "trial.bilo: already there, unchanged" in out


def test_pack_with_another_folder(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path)
    other = tmp_path / "elsewhere"
    code, out = _run(["pack", "--package", str(pkg), "--onedrive", str(other)], capsys)
    assert code == 0 and os.listdir(other) == ["trial.bilo"]


def test_pack_with_no_onedrive_copies_nothing(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path)
    root = tmp_path / "OneDrive"
    root.mkdir()
    monkeypatch.setenv("OneDrive", str(root))
    code, out = _run(["pack", "--package", str(pkg), "--no-onedrive"], capsys)
    assert code == 0 and os.listdir(root) == [] and "--no-onedrive" in out


def test_pack_without_onedrive_on_the_pc_still_packs_and_says_so(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path)
    code, out = _run(["pack", "--package", str(pkg)], capsys)
    assert code == 0 and (pkg.parent / "trial.bilo").is_file() and "no OneDrive folder found" in out


def test_a_failed_copy_is_an_error_but_the_packed_file_stays(tmp_path, monkeypatch, capsys):
    pkg = _fake_pack(monkeypatch, tmp_path)
    blocked = tmp_path / "blocked"
    blocked.write_text("a file, not a folder")
    code, out = _run(["pack", "--package", str(pkg), "--onedrive", str(blocked / "Bilo-Assistent")], capsys)
    assert code == 1 and "Error: OneDrive" in out and (pkg.parent / "trial.bilo").is_file()
