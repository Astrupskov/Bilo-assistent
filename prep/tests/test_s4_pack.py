"""S4: `pack` writes a complete race package as one `.bilo` file (plain tar, fixed names only) for the iPad."""
import json
import os
import tarfile

import pytest

from bilo_observator import cli, pack
from s3_maps import make_package, white


def _run(args, capsys):
    code = cli.main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.fixture
def pkg(tmp_path):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    return folder


def _names(path):
    with tarfile.open(path) as t:
        return [m.name for m in t.getmembers()]


def _add_objects_and_intersections(folder):
    (folder / "objects").mkdir()
    (folder / "objects" / "index.json").write_text('{"format": 1}', encoding="utf-8")
    (folder / "objects" / "objects.bin").write_bytes(b"\x01\x02\x03")
    (folder / "intersections" / "roads").mkdir(parents=True)
    (folder / "intersections" / "intersections.json").write_text('{"format": 1}', encoding="utf-8")
    (folder / "intersections" / "roads" / "vejmidte_0_0.sqlite").write_bytes(b"roads on the PC only")
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["objects"] = {"format": 1, "complete": True, "folder": "objects"}
    m["intersections"] = {"file": "intersections/intersections.json", "count": 0}
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")


def test_a_complete_package_gives_one_tar_with_the_same_bytes(pkg):
    s = pack.pack_package(pkg)
    assert s.path == pkg.parent / "trial.bilo"
    assert s.path.is_file() and s.bytes == s.path.stat().st_size
    names = _names(s.path)
    assert names[0] == "manifest.json" and names[-1] == "checksums.json"     # checksums: S5
    assert sorted(names[1:-1]) == sorted(f"tiles/kort25_L0_{c}_{r}.png" for c in (300, 301) for r in (300, 301))
    assert s.tiles == 4
    with tarfile.open(s.path) as t:
        for name in names[:-1]:
            assert t.extractfile(name).read() == (pkg / name).read_bytes()


def test_the_tar_is_plain_ustar_with_no_owner_or_time(pkg):
    s = pack.pack_package(pkg)
    with tarfile.open(s.path) as t:
        for m in t.getmembers():
            assert m.isfile() and m.mtime == 0 and m.uid == 0 and m.gid == 0 and m.uname == "" and m.gname == ""
    head = s.path.read_bytes()[:512]
    assert head[257:263] == b"ustar\x00"


def test_two_runs_give_the_same_file(pkg):
    a = pack.pack_package(pkg).path.read_bytes()
    b = pack.pack_package(pkg).path.read_bytes()
    assert a == b


def test_coarse_levels_come_first(tmp_path):
    folder = tmp_path / "p"
    make_package(folder, white(512, 512), 300, 300)
    (folder / "tiles" / "kort25_L3_37_37.png").write_bytes((folder / "tiles" / "kort25_L0_300_300.png").read_bytes())
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["levels"], m["tiles"]["total"] = [0, 3], 2
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    names = _names(pack.pack_package(folder).path)
    assert names == ["manifest.json", "tiles/kort25_L3_37_37.png", "tiles/kort25_L0_300_300.png", "checksums.json"]


def test_objects_and_intersections_go_in_but_the_road_folder_stays(pkg):
    _add_objects_and_intersections(pkg)
    names = _names(pack.pack_package(pkg).path)
    assert names[:4] == ["manifest.json", "intersections/intersections.json", "objects/index.json",
                         "objects/objects.bin"]
    assert not any("roads" in n or n.endswith(".sqlite") for n in names)


def test_unfinished_objects_are_left_out(pkg):
    _add_objects_and_intersections(pkg)
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m["objects"]["complete"] = False
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    s = pack.pack_package(pkg)
    assert not any(n.startswith("objects/") for n in _names(s.path))
    assert "objects" in s.left_out


def test_other_files_are_left_out(pkg):
    (pkg / "notes.txt").write_text("mine", encoding="utf-8")
    (pkg / "tiles" / "kort25_L0_300_300.png.tmp").write_bytes(b"x")
    (pkg / "tiles" / "other.png").write_bytes(b"x")
    s = pack.pack_package(pkg)
    assert len(_names(s.path)) == 6         # manifest, 4 tiles, checksums
    assert s.skipped == 2           # the two in tiles/; notes.txt is simply not a package file


def test_an_incomplete_package_is_refused(tmp_path):
    folder = tmp_path / "p"
    make_package(folder, white(512, 512), 300, 300, complete=False)
    with pytest.raises(pack.PackError, match="not complete"):
        pack.pack_package(folder)
    assert not (tmp_path / "p.bilo").exists()


def test_a_missing_tile_is_refused(pkg):
    (pkg / "tiles" / "kort25_L0_301_301.png").unlink()
    with pytest.raises(pack.PackError, match="3 tiles.*manifest says 4"):
        pack.pack_package(pkg)


def test_a_folder_without_a_manifest_is_refused(tmp_path):
    with pytest.raises(pack.PackError):
        pack.pack_package(tmp_path)


def test_the_size_limit_is_checked_before_writing(pkg, monkeypatch):
    monkeypatch.setattr(pack, "MAX_BYTES", 4096)
    with pytest.raises(pack.PackError, match="larger than"):
        pack.pack_package(pkg)
    assert os.listdir(pkg.parent) == ["trial"]


def test_a_failure_while_writing_leaves_no_file(pkg, monkeypatch):
    def broken(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(pack, "_write_member", broken)
    with pytest.raises(OSError):
        pack.pack_package(pkg)
    assert os.listdir(pkg.parent) == ["trial"]


def test_an_old_bilo_file_is_replaced_only_on_success(pkg, monkeypatch):
    old = pkg.parent / "trial.bilo"
    old.write_bytes(b"old")
    monkeypatch.setattr(pack, "_write_member", lambda *a, **k: (_ for _ in ()).throw(OSError(5, "boom")))
    with pytest.raises(OSError):
        pack.pack_package(pkg)
    assert old.read_bytes() == b"old"


def test_nothing_is_written_inside_the_package(pkg):
    before = sorted(p.relative_to(pkg) for p in pkg.rglob("*"))
    pack.pack_package(pkg)
    assert sorted(p.relative_to(pkg) for p in pkg.rglob("*")) == before


# ---------- command ----------

def test_help_lists_pack(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    assert "pack" in capsys.readouterr().out


def test_pack_prints_the_file_size_and_time(pkg, capsys):
    code, out = _run(["pack", "--package", str(pkg)], capsys)
    assert code == 0
    assert "trial.bilo" in out and "4 tiles" in out and "MB" in out and "Time:" in out


def test_pack_of_an_incomplete_package_gives_exit_code_2(tmp_path, capsys):
    folder = tmp_path / "p"
    make_package(folder, white(512, 512), 300, 300, complete=False)
    code, out = _run(["pack", "--package", str(folder)], capsys)
    assert code == 2 and "Error:" in out and "Traceback" not in out


def test_pack_of_a_missing_folder_gives_exit_code_2(tmp_path, capsys):
    code, out = _run(["pack", "--package", str(tmp_path / "nothing")], capsys)
    assert code == 2 and "Error:" in out


# ---------- security review of S4 ----------

@pytest.mark.parametrize("tiles", [[1], "x", 5, None, {"total": True}, {"total": "4"}, {"total": 0}])
def test_a_manifest_without_a_good_tile_count_is_refused(pkg, tiles):
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m["tiles"] = tiles
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(pack.PackError, match="tile count"):
        pack.pack_package(pkg)


def test_a_tile_that_is_not_a_png_is_refused(pkg):
    (pkg / "tiles" / "kort25_L0_300_300.png").write_bytes(b"GIF89a" + bytes(100))
    with pytest.raises(pack.PackError, match="not a 512 x 512 PNG"):
        pack.pack_package(pkg)


def test_a_png_of_another_size_is_refused(pkg):
    """A small file that says it is a huge picture (a decompression bomb) never reaches the iPad."""
    from PIL import Image
    Image.new("L", (30000, 1)).save(pkg / "tiles" / "kort25_L0_300_300.png")
    with pytest.raises(pack.PackError, match="not a 512 x 512 PNG"):
        pack.pack_package(pkg)


def test_a_tile_over_the_size_cap_is_refused(pkg, monkeypatch):
    monkeypatch.setattr(pack, "TILE_MAX_BYTES", 10)
    with pytest.raises(pack.PackError, match="bytes"):
        pack.pack_package(pkg)


def test_a_part_over_the_ipad_limit_is_refused(pkg, monkeypatch):
    _add_objects_and_intersections(pkg)
    monkeypatch.setitem(pack.PART_MAX_BYTES, "objects/objects.bin", 2)
    with pytest.raises(pack.PackError, match="objects.bin"):
        pack.pack_package(pkg)


def test_more_tiles_than_the_limit_are_refused(pkg, monkeypatch):
    from bilo_observator import tilegrid
    monkeypatch.setattr(tilegrid, "MAX_TILES", 3)
    with pytest.raises(pack.PackError, match="at most 3"):
        pack.pack_package(pkg)


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need extra rights on Windows")
def test_links_are_not_followed(pkg, tmp_path):
    secret = tmp_path / "secret.png"
    secret.write_bytes((pkg / "tiles" / "kort25_L0_300_300.png").read_bytes())
    (pkg / "tiles" / "kort25_L0_300_300.png").unlink()
    (pkg / "tiles" / "kort25_L0_300_300.png").symlink_to(secret)
    with pytest.raises(pack.PackError, match="3 tiles"):
        pack.pack_package(pkg)
