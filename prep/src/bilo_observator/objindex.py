"""The map-object index of a race package (S3): `objects/index.json` and `objects/objects.bin`.

The index is a grid of cells, one per level-0 Kort25 tile of the package (640 x 640 m, the tile grid of
`orens.fetch.tiles`), so the iPad can read the cells around the car only. A cell holds a list of parts; a part is one
object's geometry inside that cell: a point, a piece of line (lines are cut at cell edges) or a list of corners.

`objects.bin` is a fixed little-endian layout (threat model T1: plain numbers only, sizes checked before use):

    header      32 bytes   magic b"BILOOBJ1", then u32: cols, rows, parts, vertices, objects, types
    cell table  8 bytes per cell, row by row from the north-west cell: u32 first part, u32 part count
    parts       12 bytes each: u32 object number, u8 type, u8 shape, u16 vertex count, u32 first vertex
    vertices    4 bytes each: u16 x, u16 y in decimetres east and north of the cell's south-west corner (0-6400)

`index.json` repeats the counts and gives the type table, the grid and the byte offsets of each section.
The reader here is the reference for the iPad's reader (S4).
"""
import json
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from orens.fetch.tiles import GRID_ORIGIN, TILE_PX, TileKey
from orens.geo import replaced_on_success

FORMAT = 1
INDEX_JSON = "index.json"
OBJECTS_BIN = "objects.bin"
MAGIC = b"BILOOBJ1"
HEADER_BYTES = 32
CELL_BYTES = 8
PART_BYTES = 12
VERTEX_BYTES = 4
CELL_M = TILE_PX * TileKey("kort25", 0, 0, 0).mpp       # 640 m: a level-0 tile
UNIT_M = 0.1                                              # vertex unit: decimetres
CELL_UNITS = int(round(CELL_M / UNIT_M))                  # 6400
MAX_BYTES = 500 * 2 ** 20      # ASSUMPTION - confirm: 500 MB; the S3 plan estimates 50-200 MB for 100 x 100 km
MAX_CELLS = 400 * 400          # far above a 100 x 100 km area (157 x 157 cells)
MAX_VERTICES_PER_PART = 65_535
INDEX_JSON_MAX_BYTES = 2 ** 20
POINT, LINE, CORNERS = 0, 1, 2
SHAPE_NAMES = {POINT: "point", LINE: "line", CORNERS: "corners"}

_HEADER = np.dtype([("magic", "S8"), ("cols", "<u4"), ("rows", "<u4"), ("parts", "<u4"), ("vertices", "<u4"),
                    ("objects", "<u4"), ("types", "<u4")])
_CELL = np.dtype([("first", "<u4"), ("count", "<u4")])
_PART = np.dtype([("object", "<u4"), ("type", "u1"), ("shape", "u1"), ("n", "<u2"), ("first", "<u4")])
assert _HEADER.itemsize == HEADER_BYTES and _CELL.itemsize == CELL_BYTES and _PART.itemsize == PART_BYTES


class IndexError_(ValueError):
    """The object index cannot be written or read; the message says why."""


@dataclass(frozen=True)
class CellGrid:
    """The cells of a package: level-0 tiles col0..col0+cols-1, row0..row0+rows-1 (rows counted southwards)."""
    col0: int
    row0: int
    cols: int
    rows: int

    def cell_sw(self, i, j):
        """(x, y) of the south-west corner of cell (i, j), EPSG:25832."""
        return GRID_ORIGIN[0] + (self.col0 + i) * CELL_M, GRID_ORIGIN[1] - (self.row0 + j + 1) * CELL_M

    def cell_of(self, x, y):
        """(i, j) of the cell holding the point, or None outside the grid."""
        i = math.floor((x - GRID_ORIGIN[0]) / CELL_M) - self.col0
        j = math.floor((GRID_ORIGIN[1] - y) / CELL_M) - self.row0
        return (i, j) if 0 <= i < self.cols and 0 <= j < self.rows else None


@dataclass(frozen=True)
class Part:
    object: int
    type: int
    shape: int
    xy: np.ndarray        # N x 2 float, EPSG:25832 metres


def to_cell_units(xy, sw):
    """N x 2 metres (EPSG:25832) to uint16 decimetres from the cell's south-west corner, clipped to the cell."""
    d = np.rint((np.asarray(xy, np.float64) - np.asarray(sw, np.float64)) / UNIT_M)
    return np.clip(d, 0, CELL_UNITS).astype(np.uint16)


def from_cell_units(v, sw):
    return np.asarray(v, np.float64) * UNIT_M + np.asarray(sw, np.float64)


class IndexWriter:
    """Writes the index cell by cell (any order, each cell once) without holding it in memory; `finish` puts
    objects.bin and index.json in place, `abort` removes what was written. A failed write leaves no file behind."""

    def __init__(self, folder, grid, types, max_bytes=MAX_BYTES):
        if grid.cols < 1 or grid.rows < 1 or grid.cols * grid.rows > MAX_CELLS:
            raise IndexError_(f"the object grid of {grid.cols} x {grid.rows} cells is outside 1-{MAX_CELLS:,} cells")
        if not 0 < len(types) < 256:
            raise IndexError_("the object index needs 1-255 types")
        self.folder = Path(folder)
        self.grid, self.types, self.max_bytes = grid, list(types), max_bytes
        self.cells = np.zeros(grid.cols * grid.rows, _CELL)
        self.seen = np.zeros(grid.cols * grid.rows, bool)
        self.n_parts = self.n_vertices = 0
        self.max_object = -1
        self.folder.mkdir(parents=True, exist_ok=True)
        self._files = []
        try:
            self._parts = self._temp("parts")
            self._verts = self._temp("vertices")
        except BaseException:
            self.abort()
            raise

    def _temp(self, what):
        fd, name = tempfile.mkstemp(prefix=f".objects.{what}.", suffix=".tmp", dir=self.folder)
        f = os.fdopen(fd, "wb")
        self._files.append((f, Path(name)))
        return f

    def _size(self, parts, vertices):
        return HEADER_BYTES + self.cells.size * CELL_BYTES + parts * PART_BYTES + vertices * VERTEX_BYTES

    def add_cell(self, i, j, parts):
        """parts: (object number, type, shape, N x 2 uint16 vertices in cell units)."""
        try:
            self._add_cell(i, j, parts)
        except BaseException:
            self.abort()
            raise

    def _add_cell(self, i, j, parts):
        if not (0 <= i < self.grid.cols and 0 <= j < self.grid.rows):
            raise IndexError_(f"cell ({i}, {j}) is outside the object grid")
        k = j * self.grid.cols + i
        if self.seen[k]:
            raise IndexError_(f"cell ({i}, {j}) was written twice")
        self.seen[k] = True
        rec = np.zeros(len(parts), _PART)
        verts = []
        first = self.n_vertices
        for n, (obj, typ, shape, v) in enumerate(parts):
            v = np.asarray(v)
            if v.ndim != 2 or v.shape[1] != 2 or v.dtype != np.uint16:
                raise IndexError_("a part's vertices must be N x 2 uint16")
            if not (isinstance(obj, (int, np.integer)) and 0 <= obj < 2 ** 32):
                raise IndexError_(f"bad object number {obj!r}")
            if not 0 <= typ < len(self.types):
                raise IndexError_(f"no object type {typ!r}")
            need = {POINT: (1, 1), LINE: (2, MAX_VERTICES_PER_PART), CORNERS: (1, MAX_VERTICES_PER_PART)}.get(shape)
            if need is None:
                raise IndexError_(f"no shape {shape!r}")
            if not need[0] <= len(v) <= need[1]:
                raise IndexError_(f"a {SHAPE_NAMES[shape]} cannot have {len(v)} vertices")
            if v.size and int(v.max()) > CELL_UNITS:
                raise IndexError_("a vertex lies outside its cell")
            rec[n] = (obj, typ, shape, len(v), first)
            first += len(v)
            verts.append(v)
            self.max_object = max(self.max_object, int(obj))
        if self._size(self.n_parts + len(parts), first) > self.max_bytes:
            raise IndexError_(f"the object index would be larger than {self.max_bytes / 2 ** 20:,.0f} MB")
        self.cells[k] = (self.n_parts, len(parts))
        self._parts.write(rec.tobytes())
        for v in verts:
            self._verts.write(v.astype("<u2").tobytes())
        self.n_parts += len(parts)
        self.n_vertices = first

    def finish(self, n_objects, extra=None):
        """Write objects.bin and index.json; returns the index.json content as a dict."""
        try:
            return self._finish(n_objects, extra or {})
        finally:
            self.abort()

    def _finish(self, n_objects, extra):
        if self.max_object >= n_objects:
            raise IndexError_(f"object number {self.max_object} is not below the object count {n_objects}")
        for f, _ in self._files:
            f.close()
        header = np.zeros(1, _HEADER)
        header[0] = (MAGIC, self.grid.cols, self.grid.rows, self.n_parts, self.n_vertices, n_objects,
                     len(self.types))
        size = self._size(self.n_parts, self.n_vertices)
        with replaced_on_success(self.folder / OBJECTS_BIN) as tmp:
            with open(tmp, "wb") as out:
                out.write(header.tobytes())
                out.write(self.cells.tobytes())
                for _, name in self._files:
                    with open(name, "rb") as src:
                        while chunk := src.read(2 ** 22):
                            out.write(chunk)
            if tmp.stat().st_size != size:
                raise IndexError_("the object index was not written whole")
        cell_table = HEADER_BYTES
        parts_at = cell_table + self.cells.size * CELL_BYTES
        index = {
            "format": FORMAT,
            "crs": "EPSG:25832",
            "cell_m": CELL_M,
            "vertex_unit_m": UNIT_M,
            "grid": {"col0": self.grid.col0, "row0": self.grid.row0, "cols": self.grid.cols, "rows": self.grid.rows,
                     "origin": [float(v) for v in GRID_ORIGIN]},
            "types": [{"id": n, "name": name, "shape": shape} for n, (name, shape) in enumerate(self.types)],
            "counts": {"objects": n_objects, "parts": self.n_parts, "vertices": self.n_vertices},
            "layout": {"header": HEADER_BYTES, "cell_table": cell_table, "parts": parts_at,
                       "vertices": parts_at + self.n_parts * PART_BYTES},
            "bytes": size,
            **extra,
        }
        with replaced_on_success(self.folder / INDEX_JSON) as tmp:
            tmp.write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
        return index

    def abort(self):
        """Close and remove the temporary files (objects.bin / index.json already in place are kept)."""
        for f, name in self._files:
            try:
                f.close()
            except OSError:
                pass
            try:
                name.unlink()
            except OSError:
                pass
        self._files = []


class ObjectIndex:
    """A read object index: `cell(i, j)` gives the parts of one cell with metre coordinates."""

    def __init__(self, folder, meta, data):
        g = meta["grid"]
        self.grid = CellGrid(g["col0"], g["row0"], g["cols"], g["rows"])
        self.types = [t["name"] for t in meta["types"]]
        self.meta = meta
        h = np.frombuffer(data, _HEADER, 1)[0]
        self.n_parts, self.n_vertices, self.n_objects = int(h["parts"]), int(h["vertices"]), int(h["objects"])
        lay = meta["layout"]
        n_cells = self.grid.cols * self.grid.rows
        self.cells = np.frombuffer(data, _CELL, n_cells, lay["cell_table"])
        self.parts = np.frombuffer(data, _PART, self.n_parts, lay["parts"])
        self.vertices = np.frombuffer(data, "<u2", 2 * self.n_vertices, lay["vertices"]).reshape(-1, 2)
        self._check()

    def _check(self):
        c, p = self.cells, self.parts
        if np.any(c["first"].astype(np.int64) + c["count"] > self.n_parts):
            raise IndexError_("the object index has a cell pointing past its parts")
        ends = p["first"].astype(np.int64) + p["n"]
        if (np.any(ends > self.n_vertices) or np.any(p["type"] >= len(self.types)) or np.any(p["shape"] > CORNERS)
                or np.any(p["object"] >= self.n_objects) or np.any(p["n"] == 0)
                or np.any((p["shape"] == POINT) & (p["n"] != 1)) or np.any((p["shape"] == LINE) & (p["n"] < 2))):
            raise IndexError_("the object index has a broken part")
        if self.vertices.size and int(self.vertices.max()) > CELL_UNITS:
            raise IndexError_("the object index has a vertex outside its cell")

    def cell(self, i, j):
        if not (0 <= i < self.grid.cols and 0 <= j < self.grid.rows):
            raise IndexError_(f"cell ({i}, {j}) is outside the object grid")
        first, count = (int(v) for v in self.cells[j * self.grid.cols + i])
        sw = self.grid.cell_sw(i, j)
        out = []
        for rec in self.parts[first:first + count]:
            a, n = int(rec["first"]), int(rec["n"])
            out.append(Part(int(rec["object"]), int(rec["type"]), int(rec["shape"]),
                            from_cell_units(self.vertices[a:a + n], sw)))
        return out

    def all_parts(self):
        for j in range(self.grid.rows):
            for i in range(self.grid.cols):
                yield from self.cell(i, j)


def _read_meta(folder):
    path = Path(folder) / INDEX_JSON
    try:
        with open(path, "rb") as f:
            raw = f.read(INDEX_JSON_MAX_BYTES + 1)
    except OSError as e:
        raise IndexError_(f"cannot read the object index {path}: {e.strerror or e}") from None
    if len(raw) > INDEX_JSON_MAX_BYTES:
        raise IndexError_(f"the object index {path} is larger than {INDEX_JSON_MAX_BYTES:,} bytes")
    try:
        m = json.loads(raw.decode("utf-8"))
        g, lay, counts = m["grid"], m["layout"], m["counts"]
        ok = (m["format"] == FORMAT and all(isinstance(g[k], int) and g[k] >= 0 for k in ("col0", "row0"))
              and all(isinstance(g[k], int) and g[k] > 0 for k in ("cols", "rows"))
              and g["cols"] * g["rows"] <= MAX_CELLS
              and isinstance(m["types"], list) and 0 < len(m["types"]) < 256
              and all(isinstance(t.get("name"), str) for t in m["types"])
              and all(isinstance(counts[k], int) and counts[k] >= 0 for k in ("objects", "parts", "vertices")))
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        raise IndexError_(f"{path} is not a format {FORMAT} object index")
    n_cells = g["cols"] * g["rows"]
    parts_at = HEADER_BYTES + n_cells * CELL_BYTES
    expect = {"header": HEADER_BYTES, "cell_table": HEADER_BYTES, "parts": parts_at,
              "vertices": parts_at + counts["parts"] * PART_BYTES}
    if not isinstance(lay, dict) or any(lay.get(k) != v for k, v in expect.items()):
        raise IndexError_(f"{path} has a wrong byte layout")
    m["_size"] = expect["vertices"] + counts["vertices"] * VERTEX_BYTES
    return m


def read_index(folder, max_bytes=MAX_BYTES):
    """Read and check a package's object index folder (`<package>/objects`); IndexError_ with a readable message."""
    folder = Path(folder)
    meta = _read_meta(folder)
    size = meta.pop("_size")
    if size > max_bytes:
        raise IndexError_(f"the object index is larger than {max_bytes / 2 ** 20:,.0f} MB")
    path = folder / OBJECTS_BIN
    try:
        actual = path.stat().st_size
        if actual != size:
            raise IndexError_(f"{path} has {actual:,} bytes, its index.json says {size:,}; it is damaged or cut off")
        data = path.read_bytes()
    except OSError as e:
        raise IndexError_(f"cannot read the object index {path}: {e.strerror or e}") from None
    h = np.frombuffer(data, _HEADER, 1)[0]
    g, c = meta["grid"], meta["counts"]
    if (bytes(h["magic"]) != MAGIC or int(h["cols"]) != g["cols"] or int(h["rows"]) != g["rows"]
            or int(h["parts"]) != c["parts"] or int(h["vertices"]) != c["vertices"]
            or int(h["objects"]) != c["objects"] or int(h["types"]) != len(meta["types"])):
        raise IndexError_(f"{path} does not match its index.json; it is damaged")
    return ObjectIndex(folder, meta, data)
