"""S5 demo package: S4's fake package with numbered tiles, plus a few road intersections, road lines (S8) and map
objects written with S2's, S8's and S3's own writers, packed into one .bilo file for the local browser check.

Usage (from the repository folder):
    .\\env\\Scripts\\python.exe tools\\s5_demo_package.py
Writes packages\\s5-demo\\, packages\\s5-demo.bilo and packages\\s5-demo.expected.json (git ignores packages\\).
No map data, no network, no key.

The expected file holds, worked out here in Python apart from the app's JavaScript:
  - every part of the object index as S3's Python reader gives it (the app's reader must give the same),
  - the drive the browser check makes, and at two checkpoints the counter, the junctions ahead along the road (S8)
    and the 3 nearest objects with their angle and distance (T9: hand-checkable numbers, see CHECKPOINTS below).
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prep" / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from bilo_observator import orens_link  # noqa: E402

CENTRE = (695546.0, 6160361.0)     # near Havdrup, as S4's demo
SIZE_KM = 4.0

# All places relative to CENTRE, in metres east and north (EPSG:25832).
INTERSECTIONS = [(0, 0, 4), (300, -300, 3), (0, 500, 3), (0, 900, 3), (0, 1300, 3)]   # the second is off the route
# S8: the road north through the crossing (split at each junction, as GeoDanmark is), the road east-west through it,
# and side roads at y = 500, 900 and 1300. The route leaves the road at (0, 150) along a field track (no road).
ROADS = [[(0, -1000), (0, 0)], [(0, 0), (0, 500)], [(0, 500), (0, 900)], [(0, 900), (0, 1300)], [(0, 1300), (0, 1500)],
         [(-1000, 0), (0, 0)], [(0, 0), (1000, 0)], [(0, 500), (-300, 500)], [(0, 900), (300, 900)],
         [(0, 1300), (-300, 1300)], [(300, -300), (300, -600)], [(300, -300), (600, -300)], [(300, -300), (0, -300)]]
ROUTE = [(0, -400), (0, 0), (0, 150), (300, 150)]    # north through the crossing, then right off the road
OBJECTS = [   # (type name, shape, vertices)
    ("Trægruppe", "point", [(-60, 80)]),
    ("Trægruppe", "point", [(320, 200)]),
    ("Bygning", "corners", [(80, 40), (100, 40), (100, 60), (80, 60)]),
    ("Bygning", "corners", [(260, 90), (280, 90), (280, 110), (260, 110)]),
    ("Levende hegn", "line", [(100, -100), (400, -100)]),          # crosses a cell edge: two parts, one object
    ("Sti", "line", [(450, 0), (450, 400)]),
    ("Vandløb/grøft", "line", [(-1500, 250), (1500, 250)]),        # crosses the path at (450, 250); ends far away
    ("Højdekurve", "line", [(250, 170), (350, 170)]),               # a contour: never a landmark
    ("Trægruppe", "point", [(310, 160)]),                           # 14 m from checkpoint 2: too near to show
    ("Skov", "corners", [(-900, 900), (-700, 900), (-700, 1100)]),  # far away
]
CHECKPOINTS = [
    # (place, driving direction in grid degrees, what the panel should say)
    # Junctions ahead: along the road north from (0, 100) to y = 500, 900 and 1300; then the road ends at 1500.
    {"at": (0, 100), "heading": 0, "since_kind": "kryds", "since_m": 100, "ahead": "400 · 800 · 1.200 m"},
    # Off the road since (0, 150): 300 m along the field track; no junctions ahead.
    {"at": (300, 150), "heading": 90, "since_kind": "vej", "since_m": 300, "ahead": "–"},
]


def _cell_grid(bbox):
    from orens.fetch.tiles import GRID_ORIGIN

    from bilo_observator.objindex import CELL_M, CellGrid
    col0 = math.floor((bbox[0] - GRID_ORIGIN[0]) / CELL_M)
    col1 = math.ceil((bbox[2] - GRID_ORIGIN[0]) / CELL_M)
    row0 = math.floor((GRID_ORIGIN[1] - bbox[3]) / CELL_M)
    row1 = math.ceil((GRID_ORIGIN[1] - bbox[1]) / CELL_M)
    return CellGrid(col0, row0, col1 - col0, row1 - row0)


def _clip_line(xy, x0, y0, x1, y1):
    """Cut a straight 2-point line to a cell box (enough for the demo's straight lines)."""
    (ax, ay), (bx, by) = xy
    t0, t1 = 0.0, 1.0
    dx, dy = bx - ax, by - ay
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0:
            if q < 0:
                return None
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
    if t0 >= t1:
        return None
    return [(ax + t0 * dx, ay + t0 * dy), (ax + t1 * dx, ay + t1 * dy)]


def write_objects(folder, bbox):
    import numpy as np

    from bilo_observator import objects, objindex
    grid = _cell_grid(bbox)
    types = [(t.name, objindex.SHAPE_NAMES[t.shape]) for t in objects.TYPES]
    type_no = {name: n for n, (name, _) in enumerate(types)}
    shape_no = {"point": objindex.POINT, "line": objindex.LINE, "corners": objindex.CORNERS}
    cells = {}
    for number, (name, shape, verts) in enumerate(OBJECTS):
        xy = [(CENTRE[0] + x, CENTRE[1] + y) for x, y in verts]
        for j in range(grid.rows):
            for i in range(grid.cols):
                sw = grid.cell_sw(i, j)
                box = (sw[0], sw[1], sw[0] + objindex.CELL_M, sw[1] + objindex.CELL_M)
                if shape == "line":
                    piece = _clip_line(xy, *box)
                    if piece is None:
                        continue
                else:
                    piece = [p for p in xy if box[0] <= p[0] < box[2] and box[1] <= p[1] < box[3]]
                    if not piece:
                        continue
                v = objindex.to_cell_units(np.array(piece), sw)
                cells.setdefault((i, j), []).append((number, type_no[name], shape_no[shape], v))
    out = folder / "objects"
    writer = objindex.IndexWriter(out, grid, types)
    for j in range(grid.rows):
        for i in range(grid.cols):
            writer.add_cell(i, j, cells.get((i, j), []))
    index = writer.finish(len(OBJECTS), {"per_type": {}, "prep": "s5 demo"})
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    m["objects"] = {"format": 1, "complete": True, "folder": "objects", "types": len(types),
                    "objects": len(OBJECTS), "bytes": index["bytes"]}
    (folder / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    idx = objindex.read_index(out)
    return [{"cell": [i, j], "object": p.object, "type": p.type, "shape": p.shape,
             "xy": [[round(float(x), 2), round(float(y), 2)] for x, y in p.xy]}
            for j in range(idx.grid.rows) for i in range(idx.grid.cols) for p in idx.cell(i, j)], types


NEVER = {"Højdekurve"}       # product owner, 2026-12-18
MIN_M, MAX_M = 20, 2000


def _landmarks():
    """(key, name, place) of every landmark: points, area corners, line ends, and where two lines cross (the demo's
    lines are straight, so they have no bends)."""
    out = []
    lines = []
    for n, (name, shape, verts) in enumerate(OBJECTS):
        if name in NEVER:
            continue
        if shape == "line":
            out += [(f"o{n}", name, verts[0]), (f"o{n}", name, verts[-1])]
            lines.append((n, name, verts))
        else:
            out += [(f"o{n}", name, v) for v in verts]
    for a in range(len(lines)):
        for b in range(a + 1, len(lines)):
            (na, A, (p1, p2)), (nb, B, (p3, p4)) = lines[a], lines[b]
            den = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
            if den == 0:
                continue
            t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / den
            u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / den
            if 0 < t < 1 and 0 < u < 1:
                q = (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))
                out.append((f"x{na}_{nb}", f"{A} × {B}", q))
    return out


def expected_at(cp):
    """The 3 nearest landmarks at a checkpoint, one per object, worked out from OBJECTS directly (not the index)."""
    p = cp["at"]
    best = {}
    for key, name, q in _landmarks():
        d = math.dist(p, q)
        if MIN_M <= d <= MAX_M and (key not in best or d < best[key][0]):
            best[key] = (d, name, q)
    found = sorted(best.values())
    rows = []
    for d, name, q in found[:3]:
        bearing = math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) % 360
        rel = (bearing - cp["heading"] + 180) % 360 - 180
        r = round(rel)
        angle = "Ligeud" if r == 0 else "Bagud" if abs(r) >= 180 else (f"H {r}°" if r > 0 else f"V {-r}°")
        rows.append({"name": name, "d": round(d, 2), "angle": angle, "rel": round(rel, 2)})
    return rows


def main():
    import s4_demo_package as s4
    orens_link.ensure_importable()
    import numpy as np

    from bilo_observator import intersections, pack, roadlines
    from bilo_observator.roads import Road
    from bilo_observator.tilegrid import bbox_from_centre

    out = ROOT / "packages" / "s5-demo"     # fixed: the script removes and remakes only this folder
    total = s4.make_demo(out, CENTRE, SIZE_KM)
    bbox = bbox_from_centre(CENTRE[0], CENTRE[1], SIZE_KM)
    pts = [intersections.Intersection(CENTRE[0] + x, CENTRE[1] + y, a) for x, y, a in INTERSECTIONS]
    intersections.write_intersections(out, bbox, pts, {"Vej/Lille vej": len(ROADS)}, fetch_seconds=0)
    roadlines.write_roads(out, bbox, [Road("Vej/Lille vej", np.array([(CENTRE[0] + x, CENTRE[1] + y) for x, y in r],
                                                                      float), None, "Gældende") for r in ROADS])
    parts, types = write_objects(out, bbox)
    s = pack.pack_package(out)
    expected = {
        "centre": CENTRE,
        "route": [[CENTRE[0] + x, CENTRE[1] + y] for x, y in ROUTE],
        "parts": parts,
        "types": [t[0] for t in types],
        "checkpoints": [dict(cp, at=[CENTRE[0] + cp["at"][0], CENTRE[1] + cp["at"][1]], objects=expected_at(cp))
                        for cp in CHECKPOINTS],
    }
    (ROOT / "packages" / "s5-demo.expected.json").write_text(json.dumps(expected, indent=1, ensure_ascii=False),
                                                             encoding="utf-8")
    print(f"{total} tiles, {len(parts)} object parts; {s.path} ({s.bytes / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
