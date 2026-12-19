"""S7: `pack` writes one extra file per complete map type, `<package>.<type>.bilo`, tied to its main package."""
import hashlib
import json
import tarfile

import numpy as np
import pytest

from bilo_observator import cli, maptypes, pack, package
from s3_maps import make_package, white

TYPES = maptypes.TYPES


@pytest.fixture(autouse=True)
def no_vector_fetch(monkeypatch):
    """The Vektor drawing is faked here, so no vector file is fetched or opened."""
    monkeypatch.setattr(maptypes._VectorStores, "get", lambda self, vb: None)


@pytest.fixture
def pkg(tmp_path):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    return folder


def _add(folder, name, value=128):
    img = np.full((2048, 2048, 3), value, np.uint8)
    return maptypes.fetch_type(folder, TYPES[name], "fake-key", raster_block=lambda *a: img,
                               draw_block=lambda *a: img[:, :, 0])


def _members(path):
    with tarfile.open(path) as t:
        return [(m.name, t.extractfile(m).read()) for m in t.getmembers()]


def test_each_complete_type_gets_its_own_file(pkg):
    _add(pkg, "dtk50")
    _add(pkg, "vektor")
    s = pack.pack_package(pkg)
    assert [f.type for f in s.maps] == ["dtk50", "vektor"]
    main = [n for n, _ in _members(s.path)]
    assert not any(n.startswith("tiles/dtk50") or n == "maptype.json" for n in main)
    m = package.read_manifest(pkg)
    for f in s.maps:
        assert f.path == pkg.parent / f"trial.{f.type}.bilo" and f.bytes == f.path.stat().st_size
        members = _members(f.path)
        names = [n for n, _ in members]
        assert names[0] == "maptype.json" and names[-1] == "checksums.json"
        head = json.loads(members[0][1])
        assert head["type"] == f.type and head["format"] == 1
        assert head["package"] == {"created": m["created"], "area": m["area"]}
        assert head["grid"] == m["maps"][f.type]["grid"] and head["levels"] == [0, 1, 2]
        tiles = names[1:-1]
        assert len(tiles) == f.tiles == m["maps"][f.type]["tiles"]["total"]
        assert all(n.startswith(f"tiles/{f.type}_L") for n in tiles)
        levels = [int(n.split("_L")[1].split("_")[0]) for n in tiles]
        assert levels == sorted(levels, reverse=True)                        # coarse levels first
        for n, data in members[1:3]:
            assert data == (maptypes.type_folder(pkg, TYPES[f.type]) / n.split("/")[1]).read_bytes()


def test_type_files_carry_checksums_like_the_main_file(pkg):
    _add(pkg, "dtk100")
    f = pack.pack_package(pkg).maps[0]
    data = f.path.read_bytes()
    members = _members(f.path)
    doc = json.loads(members[-1][1])
    covered = doc["covered_bytes"]
    pieces = [hashlib.sha256(data[i:min(i + doc["piece_bytes"], covered)]).hexdigest()
              for i in range(0, covered, doc["piece_bytes"])]
    assert doc["pieces"] == pieces


def test_work_files_and_strangers_stay_on_the_pc(pkg):
    _add(pkg, "dtk100")
    d = maptypes.type_folder(pkg, TYPES["dtk100"])
    (d / "work").mkdir(exist_ok=True)
    (d / "work" / "vektor_0_0.sqlite").write_bytes(b"PC only")
    (d / "notes.txt").write_text("mine")
    (d / "dtk50_L0_1_1.png").write_bytes(b"\x89PNG\r\n\x1a\n wrong type")
    names = [n for n, _ in _members(pack.pack_package(pkg).maps[0].path)]
    assert not any("work" in n or "notes" in n or "dtk50" in n for n in names)


def test_an_unfinished_type_is_left_out_and_said(pkg, capsys):
    _add(pkg, "dtk100")
    m = package.read_manifest(pkg)
    m["maps"]["dtk100"]["complete"] = False
    package._write_manifest(pkg, m)
    s = pack.pack_package(pkg)
    assert s.maps == [] and s.left_out == ["maps dtk100"]
    assert not (pkg.parent / "trial.dtk100.bilo").exists()


def test_a_missing_or_broken_tile_is_refused(pkg):
    _add(pkg, "dtk100")
    d = maptypes.type_folder(pkg, TYPES["dtk100"])
    victim = sorted(d.glob("*.png"))[0]
    victim.write_bytes(b"\x89PNG\r\n\x1a\nnot really")
    with pytest.raises(pack.PackError, match="not a 512 x 512 PNG"):
        pack.pack_package(pkg)
    victim.unlink()
    with pytest.raises(pack.PackError, match="run `maps` again"):
        pack.pack_package(pkg)


def test_a_linked_tile_is_not_packed(pkg, tmp_path):
    _add(pkg, "dtk100")
    d = maptypes.type_folder(pkg, TYPES["dtk100"])
    victim = sorted(d.glob("*.png"))[0]
    secret = tmp_path / "secret.png"
    secret.write_bytes(victim.read_bytes())
    victim.unlink()
    victim.symlink_to(secret)
    with pytest.raises(pack.PackError, match="run `maps` again"):
        pack.pack_package(pkg)


def test_pack_prints_the_type_files(pkg, capsys):
    _add(pkg, "dtk100")
    assert cli.main(["pack", "--package", str(pkg)]) == 0
    out = capsys.readouterr().out
    assert "Map types" in out and "trial.dtk100.bilo" in out


def test_a_folder_named_like_a_type_file_is_refused(tmp_path):
    folder = tmp_path / "packages" / "trial.dtk50"
    make_package(folder, white(1024, 1024), 300, 300)
    with pytest.raises(pack.PackError, match="ends in .dtk50"):
        pack.pack_package(folder)


def test_a_linked_maps_folder_is_refused(pkg, tmp_path):
    _add(pkg, "dtk100")
    outside = tmp_path / "elsewhere"
    (pkg / "maps").rename(outside)
    (pkg / "maps").symlink_to(outside)
    with pytest.raises(pack.PackError, match="link to another place"):
        pack.pack_package(pkg)
