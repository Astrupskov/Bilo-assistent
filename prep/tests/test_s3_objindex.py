"""S3: the map-object index of a race package (objects/index.json + objects/objects.bin), written and read back."""
import json

import numpy as np
import pytest

from bilo_observator import objindex
from bilo_observator.objindex import CELL_M, CellGrid, IndexError_, IndexWriter, read_index

TYPES = [("Trægruppe", "point"), ("Levende hegn", "line"), ("Bygning", "area")]
GRID = CellGrid(col0=274, row0=300, cols=3, rows=2)       # 3 x 2 level-0 tiles


def _write(folder, cells, n_objects=3, **kw):
    w = IndexWriter(folder, GRID, TYPES, **kw)
    for (i, j), parts in cells.items():
        w.add_cell(i, j, parts)
    return w.finish(n_objects)


def _parts():
    return {
        (0, 0): [(0, 0, objindex.POINT, np.array([[10, 20]], np.uint16)),
                 (1, 1, objindex.LINE, np.array([[0, 0], [6400, 6400], [100, 50]], np.uint16))],
        (2, 1): [(2, 2, objindex.CORNERS, np.array([[1, 2], [3, 4], [5, 6], [7, 8]], np.uint16))],
    }


def test_cell_grid_corners_are_on_the_level0_tile_grid():
    # GRID_ORIGIN (400000, 6420000), tiles of 640 m: cell (0, 0) is tile col 274, row 300
    assert CELL_M == 640.0
    assert GRID.cell_sw(0, 0) == (400_000 + 274 * 640.0, 6_420_000 - 301 * 640.0)
    assert GRID.cell_sw(2, 1) == (400_000 + 276 * 640.0, 6_420_000 - 302 * 640.0)
    assert GRID.cell_of(400_000 + 274 * 640.0 + 1, 6_420_000 - 300 * 640.0 - 1) == (0, 0)
    assert GRID.cell_of(0, 0) is None


def test_vertices_in_decimetres_from_the_cell_corner():
    sw = GRID.cell_sw(1, 1)
    xy = np.array([[sw[0] + 12.34, sw[1] + 0.0], [sw[0] + 640.0, sw[1] + 639.96]])
    v = objindex.to_cell_units(xy, sw)
    assert v.dtype == np.uint16
    assert v.tolist() == [[123, 0], [6400, 6400]]
    back = objindex.from_cell_units(v, sw)
    assert np.allclose(back, [[sw[0] + 12.3, sw[1]], [sw[0] + 640.0, sw[1] + 640.0]])


def test_write_then_read_gives_every_part_back(tmp_path):
    info = _write(tmp_path, _parts())
    idx = read_index(tmp_path)
    assert idx.types == [t for t, _ in TYPES]
    assert idx.n_objects == 3 and idx.n_parts == 3 and idx.n_vertices == 8
    assert info["bytes"] == (tmp_path / "objects.bin").stat().st_size
    p = idx.cell(0, 0)
    assert [(q.object, q.type, q.shape) for q in p] == [(0, 0, objindex.POINT), (1, 1, objindex.LINE)]
    sw = GRID.cell_sw(0, 0)
    assert np.allclose(p[0].xy, [[sw[0] + 1.0, sw[1] + 2.0]])
    assert len(p[1].xy) == 3
    assert idx.cell(1, 0) == [] and idx.cell(0, 1) == []
    assert [q.object for q in idx.cell(2, 1)] == [2]
    with pytest.raises(IndexError_):
        idx.cell(3, 0)


def test_index_json_describes_the_binary_layout(tmp_path):
    _write(tmp_path, _parts())
    j = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert j["format"] == objindex.FORMAT and j["crs"] == "EPSG:25832"
    assert j["cell_m"] == 640.0 and j["vertex_unit_m"] == 0.1
    assert j["grid"] == {"col0": 274, "row0": 300, "cols": 3, "rows": 2, "origin": [400000.0, 6420000.0]}
    assert [t["name"] for t in j["types"]] == ["Trægruppe", "Levende hegn", "Bygning"]
    layout = j["layout"]
    assert layout["header"] == 32 and layout["cell_table"] == 32
    assert layout["parts"] == 32 + 6 * 8 and layout["vertices"] == layout["parts"] + 3 * 12


def test_a_cell_written_twice_is_refused(tmp_path):
    w = IndexWriter(tmp_path, GRID, TYPES)
    w.add_cell(0, 0, [])
    with pytest.raises(IndexError_):
        w.add_cell(0, 0, [])
    w.abort()


@pytest.mark.parametrize("bad", [
    (0, 9, objindex.POINT, np.array([[1, 1]], np.uint16)),            # no such type
    (0, 0, 7, np.array([[1, 1]], np.uint16)),                          # no such shape
    (0, 0, objindex.POINT, np.array([[1, 1], [2, 2]], np.uint16)),    # a point has one vertex
    (0, 0, objindex.LINE, np.array([[1, 1]], np.uint16)),             # a line has two or more
    (0, 0, objindex.LINE, np.array([[1, 1], [6401, 2]], np.uint16)),  # outside its cell
    (5, 0, objindex.POINT, np.array([[1, 1]], np.uint16)),            # object number not below n_objects
])
def test_bad_parts_are_refused(tmp_path, bad):
    with pytest.raises(IndexError_):
        _write(tmp_path, {(0, 0): [bad]}, n_objects=5 if bad[0] < 5 else 3)
    assert not (tmp_path / "objects.bin").exists()
    assert [p.name for p in tmp_path.iterdir()] == []        # no temp files left


def test_the_size_limit_stops_the_writer(tmp_path):
    with pytest.raises(IndexError_, match="larger than"):
        _write(tmp_path, _parts(), max_bytes=100)
    assert [p.name for p in tmp_path.iterdir()] == []


@pytest.mark.parametrize("damage", ["truncate", "extend", "magic", "json", "json_counts", "big_json", "part"])
def test_a_damaged_index_gives_a_readable_error(tmp_path, damage):
    _write(tmp_path, _parts())
    b, j = tmp_path / "objects.bin", tmp_path / "index.json"
    data = bytearray(b.read_bytes())
    if damage == "truncate":
        b.write_bytes(data[:-3])
    elif damage == "extend":
        b.write_bytes(data + b"\0")
    elif damage == "magic":
        data[0] ^= 0xFF
        b.write_bytes(data)
    elif damage == "json":
        j.write_text("{not json", encoding="utf-8")
    elif damage == "json_counts":
        d = json.loads(j.read_text(encoding="utf-8"))
        d["counts"]["vertices"] += 1
        j.write_text(json.dumps(d), encoding="utf-8")
    elif damage == "big_json":
        j.write_text(" " * (objindex.INDEX_JSON_MAX_BYTES + 1), encoding="utf-8")
    elif damage == "part":                       # first part's first vertex pointing past the end
        off = json.loads(j.read_text(encoding="utf-8"))["layout"]["parts"]
        data[off + 8:off + 12] = (10 ** 6).to_bytes(4, "little")
        b.write_bytes(data)
    with pytest.raises(IndexError_):
        read_index(tmp_path).cell(0, 0)


def test_the_reader_never_unpickles(tmp_path):
    src = (objindex.__file__)
    text = open(src, encoding="utf-8").read()
    for word in ("pickle", "eval(", "exec(", "allow_pickle=True"):
        assert word not in text


def test_a_layout_that_is_not_a_table_gives_a_readable_error(tmp_path):
    _write(tmp_path, _parts())
    j = tmp_path / "index.json"
    d = json.loads(j.read_text(encoding="utf-8"))
    d["layout"] = []
    j.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(IndexError_):
        read_index(tmp_path)


@pytest.mark.parametrize("n", [2, 1])
def test_a_part_whose_vertex_count_does_not_fit_its_shape_is_refused(tmp_path, n):
    """The first part is a point (must have 1 vertex), the second a line of 3 (must have 2 or more)."""
    _write(tmp_path, _parts())
    b = tmp_path / "objects.bin"
    off = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))["layout"]["parts"]
    data = bytearray(b.read_bytes())
    k = off + 6 if n == 2 else off + 12 + 6                # u16 vertex count of part 0 or part 1
    data[k:k + 2] = n.to_bytes(2, "little")
    b.write_bytes(data)
    with pytest.raises(IndexError_):
        read_index(tmp_path)
