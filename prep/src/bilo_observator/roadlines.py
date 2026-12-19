"""The road lines of a race package (S8): the S2 road centre lines in one binary file for the iPad.

The iPad uses them to tell when the car leaves the road and to follow the road ahead to the next junctions. Only the
roads S2 counts for intersections are written (`intersections.kept`: `Vej/*`, not paths, not planned roads).

File `<package>/roads/roads.bin`, little-endian, written through a temporary file:
    header (HEADER bytes):
        0  8s   magic b"BILOROAD"
        8  u32  format (FORMAT)
        12 u32  cols, 16 u32 rows             the cell grid (CELL_M cells, from the origin going east and north)
        20 u32  lines, 24 u32 vertices, 28 u32 refs
        32 f64  origin east, 40 f64 origin north (metres, EPSG:25832): the grid's south-west corner
        48 f64  cell size in metres
        56 u32  0, 60 u32 0                   reserved
    line_start  u32[lines + 1]     line k has the vertices line_start[k] .. line_start[k+1] - 1 (at least 2)
    vertices    i32[2 * vertices]  east, north in whole decimetres from the origin (a whole line, also outside the grid)
    cell_start  u32[cols * rows + 1]   cell k = row * cols + col has refs cell_start[k] .. cell_start[k+1] - 1
    refs        u32[refs]          the lines with a segment whose box touches the cell, each once, ascending
The grid covers the race area plus MARGIN_M (S2's road margin). The manifest gets the key "roads". Nothing else in
the package is changed.
"""
import json
import math
import struct
from pathlib import Path

import numpy as np

from orens.geo import replaced_on_success

from . import intersections, roads as roads_mod
from .package import MANIFEST, read_manifest

MAGIC = b"BILOROAD"
FORMAT = 1
HEADER = 64
CELL_M = 640.0                      # the same cell size as the map things (S3 objindex.CELL_M)
UNIT_M = 0.1
MARGIN_M = roads_mod.MARGIN_M
MAX_LINES = 5_000_000
MAX_VERTICES = 40_000_000
MAX_CELLS = 400 * 400
MAX_CELL_VERTICES = 50_000          # road points of the lines in one cell (bounds the iPad's work per GPS reading)
REACH_M = 50_000.0                  # every point within this of the grid (a road line is split at its junctions)
MAX_BYTES = 100 * 2 ** 20           # the iPad's limit for roads/roads.bin (ipad/pkglib.js LIMITS.roads)
KEY = "roads"
FILE = Path("roads") / "roads.bin"
_HEAD = struct.Struct("<8sIIIIIIdddII")


class RoadLinesError(ValueError):
    """The road lines cannot be written or read; the message says why."""


def grid(area):
    """(origin east, origin north, cols, rows) of the cell grid over the area plus MARGIN_M."""
    minx, miny, maxx, maxy = (float(v) for v in area)
    ox, oy = minx - MARGIN_M, miny - MARGIN_M
    cols = max(1, math.ceil((maxx + MARGIN_M - ox) / CELL_M - 1e-9))
    rows = max(1, math.ceil((maxy + MARGIN_M - oy) / CELL_M - 1e-9))
    return ox, oy, cols, rows


def _cells_of_line(xy, ox, oy, cols, rows):
    """The cell numbers touched by the boxes of the line's segments, inside the grid (a set)."""
    a, b = xy[:-1], xy[1:]
    lo = np.floor((np.minimum(a, b) - (ox, oy)) / CELL_M).astype(np.int64)
    hi = np.floor((np.maximum(a, b) - (ox, oy)) / CELL_M).astype(np.int64)
    lo = np.maximum(lo, 0)
    hi[:, 0] = np.minimum(hi[:, 0], cols - 1)
    hi[:, 1] = np.minimum(hi[:, 1], rows - 1)
    out = set()
    for (c0, r0), (c1, r1) in zip(lo, hi):
        if c0 > c1 or r0 > r1:
            continue
        for r in range(r0, r1 + 1):
            out.update(range(r * cols + c0, r * cols + c1 + 1))
    return out


def build(road_lines, area):
    """The bytes of roads.bin for the kept roads touching the grid. RoadLinesError over the limits."""
    ox, oy, cols, rows = grid(area)
    if cols * rows > MAX_CELLS:
        raise RoadLinesError(f"the area needs {cols * rows:,} cells; at most {MAX_CELLS:,}")
    lines, per_cell = [], [[] for _ in range(cols * rows)]
    for r in road_lines:
        if not intersections.kept(r):
            continue
        xy = np.asarray(r.xy, float).reshape(-1, 2)
        if not np.isfinite(xy).all():                               # never a point at the origin by mistake
            continue
        dm = np.round((xy - (ox, oy)) / UNIT_M).astype(np.int64)
        keep = np.r_[True, (dm[1:] != dm[:-1]).any(axis=1)]       # repeated points (to 0.1 m) once
        dm, xy = dm[keep], xy[keep]
        if len(dm) < 2:
            continue
        cells = _cells_of_line(xy, ox, oy, cols, rows)
        if not cells:
            continue
        reach = REACH_M / UNIT_M
        if (dm.min() < -reach or dm[:, 0].max() > (cols * CELL_M + REACH_M) / UNIT_M
                or dm[:, 1].max() > (rows * CELL_M + REACH_M) / UNIT_M):
            raise RoadLinesError(f"a road line reaches more than {REACH_M / 1000:.0f} km outside the race area")
        for k in cells:
            per_cell[k].append(len(lines))
        lines.append(dm)
    if len(lines) > MAX_LINES:
        raise RoadLinesError(f"{len(lines):,} road lines; at most {MAX_LINES:,}")
    counts = np.array([len(v) for v in lines], np.int64)
    n_vertices = int(counts.sum())
    if n_vertices > MAX_VERTICES:
        raise RoadLinesError(f"{n_vertices:,} road points; at most {MAX_VERTICES:,}")
    line_start = np.r_[0, np.cumsum(counts)].astype("<u4")
    vertices = (np.concatenate(lines) if lines else np.empty((0, 2), np.int64)).astype("<i4")
    for k, ids in enumerate(per_cell):
        if sum(len(lines[i]) for i in ids) > MAX_CELL_VERTICES:
            raise RoadLinesError(f"cell {k} holds more than {MAX_CELL_VERTICES:,} road points")
    cell_counts = np.array([len(v) for v in per_cell], np.int64)
    cell_start = np.r_[0, np.cumsum(cell_counts)].astype("<u4")
    refs = np.array([i for v in per_cell for i in v], np.int64).astype("<u4")
    head = _HEAD.pack(MAGIC, FORMAT, cols, rows, len(lines), n_vertices, len(refs), ox, oy, CELL_M, 0, 0)
    body = b"".join((head, line_start.tobytes(), vertices.tobytes(), cell_start.tobytes(), refs.tobytes()))
    if len(body) > MAX_BYTES:
        raise RoadLinesError(f"the road lines take {len(body):,} bytes; at most {MAX_BYTES:,}")
    return body


def read(data):
    """Check and read roads.bin bytes (the same checks as the iPad): dict with the header values and
    line_start, vertices (N x 2 metres, EPSG:25832), cell_start, refs. RoadLinesError when anything is wrong."""
    if len(data) < HEADER:
        raise RoadLinesError("too short")
    magic, fmt, cols, rows, n_lines, n_vertices, n_refs, ox, oy, cell, r1, r2 = _HEAD.unpack_from(data)
    if magic != MAGIC or fmt != FORMAT or r1 or r2:
        raise RoadLinesError("not a road file of this format")
    if not (0 < cols * rows <= MAX_CELLS and n_lines <= MAX_LINES and n_vertices <= MAX_VERTICES
            and cell == CELL_M and math.isfinite(ox) and math.isfinite(oy)):
        raise RoadLinesError("bad header")
    size = HEADER + 4 * (n_lines + 1) + 8 * n_vertices + 4 * (cols * rows + 1) + 4 * n_refs
    if size != len(data):
        raise RoadLinesError("the file size does not match its header")
    at = HEADER
    line_start = np.frombuffer(data, "<u4", n_lines + 1, at).astype(np.int64)
    at += 4 * (n_lines + 1)
    vertices = np.frombuffer(data, "<i4", 2 * n_vertices, at).astype(np.int64).reshape(-1, 2)
    at += 8 * n_vertices
    cell_start = np.frombuffer(data, "<u4", cols * rows + 1, at).astype(np.int64)
    at += 4 * (cols * rows + 1)
    refs = np.frombuffer(data, "<u4", n_refs, at).astype(np.int64)
    if line_start[0] != 0 or line_start[-1] != n_vertices or (np.diff(line_start) < 2).any():
        raise RoadLinesError("bad line table")
    if cell_start[0] != 0 or cell_start[-1] != n_refs or (np.diff(cell_start) < 0).any():
        raise RoadLinesError("bad cell table")
    if n_refs and refs.max() >= n_lines:
        raise RoadLinesError("a cell names a line that is not there")
    lengths = np.diff(line_start)
    for k in range(cols * rows):
        if lengths[refs[cell_start[k]:cell_start[k + 1]]].sum() > MAX_CELL_VERTICES:
            raise RoadLinesError(f"cell {k} holds too many road points")
    reach = REACH_M / UNIT_M
    if n_vertices and (vertices.min() < -reach or vertices[:, 0].max() > (cols * cell + REACH_M) / UNIT_M
                       or vertices[:, 1].max() > (rows * cell + REACH_M) / UNIT_M):
        raise RoadLinesError("a road point lies far outside the area")
    same = (np.diff(vertices, axis=0) == 0).all(axis=1)
    same[line_start[1:-1] - 1] = False                              # a line's first point may equal the last one's
    if same.any():
        raise RoadLinesError("a road point is repeated")
    return {"cols": cols, "rows": rows, "origin": (ox, oy), "cell_m": cell, "line_start": line_start,
            "vertices": vertices * UNIT_M + (ox, oy), "cell_start": cell_start, "refs": refs}


def write_roads(folder, area, road_lines):
    """Write roads/roads.bin and the manifest key into the race package `folder`; the file's path.
    PackageError (from read_manifest) when `folder` holds no race package; RoadLinesError over the limits."""
    folder = Path(folder)
    manifest = read_manifest(folder)
    body = build(road_lines, area)
    _, _, _, _, n_lines, n_vertices, _, _, _, _, _, _ = _HEAD.unpack_from(body)
    path = folder / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with replaced_on_success(path) as tmp:
        tmp.write_bytes(body)
    manifest[KEY] = {"file": FILE.as_posix(), "format": FORMAT, "lines": n_lines, "vertices": n_vertices,
                     "bytes": len(body)}
    with replaced_on_success(folder / MANIFEST) as tmp:
        tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path
