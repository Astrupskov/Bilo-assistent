"""S8: the road lines for the iPad (roads/roads.bin), written by `intersections` and packed by `pack`."""
import json
import struct
import tarfile

import numpy as np
import pytest

from bilo_observator import cli, pack, roadlines as rl, tilegrid
from bilo_observator.roads import Road
from fake_wfs import FAKE_KEY, FakeWfs, road
from s3_maps import make_package, white

X0, Y0 = 575_000.0, 6_225_000.0
AREA = (X0 - 1000, Y0 - 1000, X0 + 1000, Y0 + 1000)


def rd(*pts, cls="Vej/Lille vej", status="Gældende"):
    return Road(cls, np.array([[X0 + p[0], Y0 + p[1]] for p in pts], float), None, status)


def test_the_grid_covers_the_area_and_the_road_margin():
    ox, oy, cols, rows = rl.grid(AREA)
    assert (ox, oy) == (X0 - 1500, Y0 - 1500)
    assert cols == rows == 5                        # 3,000 m / 640 m -> 5 cells
    assert ox + cols * rl.CELL_M >= X0 + 1500 and oy + rows * rl.CELL_M >= Y0 + 1500


def test_lines_read_back_to_a_tenth_of_a_metre_with_their_cells():
    roads = [rd((0, 0), (100.04, 0), (100.04, 50)), rd((-1400, -1400), (-1390, -1400))]
    d = rl.read(rl.build(roads, AREA))
    assert d["line_start"].tolist() == [0, 3, 5]
    assert np.allclose(d["vertices"][:3], [[X0, Y0], [X0 + 100.0, Y0], [X0 + 100.0, Y0 + 50]], atol=0.051)
    ox, oy = d["origin"]
    cell = lambda x, y: int((y - oy) // 640) * d["cols"] + int((x - ox) // 640)
    in_cell = lambda k: d["refs"][d["cell_start"][k]:d["cell_start"][k + 1]].tolist()
    assert in_cell(cell(X0 + 50, Y0)) == [0]
    assert in_cell(cell(X0 - 1395, Y0 - 1400)) == [1]


def test_a_long_segment_is_in_every_cell_its_box_touches_and_each_line_once_per_cell():
    d = rl.read(rl.build([rd((-1400, 0), (0, 0), (1400, 0))], AREA))
    cells = [k for k in range(d["cols"] * d["rows"]) if d["cell_start"][k + 1] > d["cell_start"][k]]
    assert len(cells) == 5                                    # one row of 5 cells
    assert all(d["cell_start"][k + 1] - d["cell_start"][k] == 1 for k in cells)


def test_paths_planned_roads_and_one_point_lines_are_left_out():
    roads = [rd((0, 0), (100, 0)), rd((0, 0), (0, 100), cls="Sti/Sti"), rd((0, 0), (0, -100), status="Under anlæg"),
             rd((5, 5), (5.01, 5.01))]
    d = rl.read(rl.build(roads, AREA))
    assert len(d["line_start"]) == 2


def test_a_line_outside_the_grid_is_left_out_but_a_line_partly_inside_is_whole():
    roads = [rd((5000, 5000), (5100, 5000)), rd((-1400, 0), (-4000, 0))]
    d = rl.read(rl.build(roads, AREA))
    assert len(d["line_start"]) == 2
    assert np.allclose(d["vertices"][1], [X0 - 4000, Y0])


def test_an_empty_road_list_gives_a_valid_file():
    d = rl.read(rl.build([], AREA))
    assert len(d["line_start"]) == 1 and len(d["refs"]) == 0


@pytest.mark.parametrize("damage", ["magic", "size", "line_table", "ref"])
def test_a_damaged_file_is_refused(damage):
    b = bytearray(rl.build([rd((0, 0), (100, 0)), rd((0, 0), (0, 100))], AREA))
    if damage == "magic":
        b[0:8] = b"NOTROADS"
    elif damage == "size":
        b += b"\0\0\0\0"
    elif damage == "line_table":
        struct.pack_into("<I", b, rl.HEADER + 4, 1)           # line 0 with one point
    else:
        struct.pack_into("<I", b, len(b) - 4, 7)              # a ref to line 7 of 2
    with pytest.raises(rl.RoadLinesError):
        rl.read(bytes(b))


def test_too_many_points_are_refused(monkeypatch):
    monkeypatch.setattr(rl, "MAX_VERTICES", 3)
    with pytest.raises(rl.RoadLinesError):
        rl.build([rd((0, 0), (100, 0)), rd((0, 0), (0, 100))], AREA)


def test_write_roads_writes_the_file_and_the_manifest_key_only(tmp_path):
    folder = tmp_path / "pkg"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "area": list(AREA), "levels": [5]}),
                                          encoding="utf-8")
    path = rl.write_roads(folder, AREA, [rd((0, 0), (100, 0))])
    assert path == folder / "roads" / "roads.bin"
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert m["roads"] == {"file": "roads/roads.bin", "format": 1, "lines": 1, "vertices": 2,
                          "bytes": path.stat().st_size}
    assert m["levels"] == [5]


# ---------- the `intersections` command writes it, `pack` packs it ----------

@pytest.fixture
def wfs(monkeypatch):
    from orens.fetch import wms
    monkeypatch.setattr(wms, "_pause", lambda s: None)
    fake = FakeWfs([road("v.1", (X0 - 500, Y0), (X0, Y0)), road("v.2", (X0, Y0), (X0 + 500, Y0)),
                    road("v.3", (X0, Y0), (X0, Y0 + 400)), road("v.4", (X0, Y0), (X0, Y0 - 300), cls=("Sti", "Sti"))])
    monkeypatch.setattr(wms, "urlopen", fake)
    from orens import keystore
    monkeypatch.setattr(keystore, "current_key", lambda: (FAKE_KEY, "store"))
    return fake


def test_the_intersections_command_also_writes_the_road_lines(tmp_path, wfs, capsys):
    folder = tmp_path / "pkg"
    folder.mkdir()
    area = tilegrid.bbox_from_centre(X0, Y0, 2)
    (folder / "manifest.json").write_text(json.dumps({"format": 1, "area": list(area), "levels": [5]}),
                                          encoding="utf-8")
    assert cli.main(["intersections", "--package", str(folder)]) == 0
    text = capsys.readouterr().out
    d = rl.read((folder / "roads" / "roads.bin").read_bytes())
    assert len(d["line_start"]) == 4                     # 3 roads; the path is left out
    assert "3 road lines for the iPad" in text and FAKE_KEY not in text


def _names(path):
    with tarfile.open(path) as t:
        return [m.name for m in t.getmembers()]


def test_pack_puts_the_road_lines_after_the_intersections(tmp_path):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    (folder / "intersections").mkdir()
    (folder / "intersections" / "intersections.json").write_text('{"format": 1}', encoding="utf-8")
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["intersections"] = {"file": "intersections/intersections.json", "count": 0}
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    rl.write_roads(folder, m["area"], [rd((0, 0), (100, 0))])
    names = _names(pack.pack_package(folder).path)
    assert names[:3] == ["manifest.json", "intersections/intersections.json", "roads/roads.bin"]
    assert names[-1] == "checksums.json"


def test_pack_without_road_lines_still_works(tmp_path):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    assert "roads/roads.bin" not in _names(pack.pack_package(folder).path)


def test_pack_refuses_road_lines_over_the_ipad_limit(tmp_path, monkeypatch):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    rl.write_roads(folder, m["area"], [rd((0, 0), (100, 0))])
    monkeypatch.setitem(pack.PART_MAX_BYTES, "roads/roads.bin", 10)
    with pytest.raises(pack.PackError, match="roads/roads.bin"):
        pack.pack_package(folder)


# ---------- security review (2026-12-19): bounded work on the iPad, no silent bad points ----------

def test_a_cell_with_too_many_road_points_is_refused(monkeypatch):
    monkeypatch.setattr(rl, "MAX_CELL_VERTICES", 5)
    with pytest.raises(rl.RoadLinesError, match="road points"):
        rl.build([rd((0, 0), (10, 0), (20, 0)), rd((0, 5), (10, 5), (20, 5))], AREA)


def test_a_line_reaching_far_outside_the_area_is_refused():
    with pytest.raises(rl.RoadLinesError, match="outside"):
        rl.build([rd((0, 0), (0, 60_000))], AREA)


def test_a_line_with_a_non_finite_point_is_left_out():
    d = rl.read(rl.build([rd((0, 0), (100, 0)), rd((0, 0), (float("nan"), 50))], AREA))
    assert len(d["line_start"]) == 2


@pytest.mark.parametrize("damage", ["short", "reserved", "cells", "cell_down", "repeated", "far", "cell_points"])
def test_more_damaged_files_are_refused(damage, monkeypatch):
    b = bytearray(rl.build([rd((0, 0), (100, 0)), rd((0, 0), (0, 100))], AREA))
    cols = rows = 5
    cell_at = rl.HEADER + 4 * 3 + 8 * 4
    if damage == "short":
        b = b[:40]
    elif damage == "reserved":
        struct.pack_into("<I", b, 56, 1)
    elif damage == "cells":
        struct.pack_into("<II", b, 12, 401, 401)
    elif damage == "cell_down":
        struct.pack_into("<I", b, cell_at + 4 * 24, 0)              # a cell table that goes down
    elif damage == "repeated":
        b[rl.HEADER + 12 + 8:rl.HEADER + 12 + 16] = b[rl.HEADER + 12:rl.HEADER + 12 + 8]
    elif damage == "far":
        struct.pack_into("<i", b, rl.HEADER + 12 + 8, 2_000_000_000)
    else:
        monkeypatch.setattr(rl, "MAX_CELL_VERTICES", 3)
    assert cols * rows == 25
    with pytest.raises(rl.RoadLinesError):
        rl.read(bytes(b))
