"""Road intersections of a race area (S2), from GeoDanmark road centre lines (pure geometry in EPSG:25832).

Rules (S2 plan, product owner 2026-12-10):
1. Roads: every line whose class starts with ROAD_PREFIX (all road categories); paths (`Sti/...`) and roads with a
   status in STATUS_LEFT_OUT are left out, as O-Rens's drawing does. ASSUMPTION - confirm.
2. GeoDanmark splits road centre lines where roads meet. A point counts the roads that touch it: 1 for each line that
   ends there, 2 for each line that passes through it as an inner vertex (a junction not split in the data). Points
   in the same or neighbouring VERTEX_M grid cells are one point (so points less than VERTEX_M apart are always
   joined, and points up to about 3 x VERTEX_M apart may be). Lines meeting there whose heights differ by DZ_MIN or more (a bridge sharing a
   vertex with the road below; O-Rens's DZ_MIN) are not joined; an unknown height (-999 or none) joins the lowest
   known level. ASSUMPTION - confirm: GeoDanmark rarely lacks heights; a bridge with heights over a road without
   them would then count as an intersection.
3. A point with MIN_ARMS or more roads is an intersection; its number of arms is that count.
4. Nearby junctions are not joined (product owner, 2026-12-10): a roundabout gives one intersection per junction point.
5. Only intersections inside the race area are kept.

The package file `<package>/intersections/intersections.json` holds every intersection as [east, north, arms]
(metres, 0.1 m), sorted north to south; the manifest gets one key "intersections". Both are written through a
temporary file. Nothing else in the package or its manifest is changed.
"""
import json
from collections import namedtuple
from pathlib import Path

import numpy as np

from orens.geo import replaced_on_success

from .package import MANIFEST, read_manifest

ROAD_PREFIX = "Vej/"
STATUS_LEFT_OUT = ("Projekt godkendt", "Under anlæg")
VERTEX_M = 0.1
DZ_MIN = 2.0
NO_Z = -999.0
MIN_ARMS = 3
FORMAT = 1
KEY = "intersections"
FILE = Path("intersections") / "intersections.json"
SOURCE = "GeoDanmark Vejmidte (Datafordeler WFS, vejmidte_current)"

Intersection = namedtuple("Intersection", "x y arms")


def kept(road):
    """True for a road line that counts (rule 1)."""
    return (road.cls or "").startswith(ROAD_PREFIX) and road.status not in STATUS_LEFT_OUT


def class_counts(roads):
    """{class: number of road lines} of every line fetched, kept or not."""
    out = {}
    for r in roads:
        out[r.cls] = out.get(r.cls, 0) + 1
    return dict(sorted(out.items()))


def _vertices(roads):
    """(xy, z, weight) of every vertex that may be a junction point: line ends weigh 1, inner vertices 2 (a loop's
    two ends meet at one point: 2 arms there). Repeated points within one line (a zero-length segment) count once."""
    if not roads:
        return np.empty((0, 2)), np.empty(0), np.empty(0, np.int64)
    xy = np.concatenate([np.asarray(r.xy, float).reshape(-1, 2) for r in roads])
    z = np.concatenate([np.full(len(r.xy), np.nan) if r.z is None else np.asarray(r.z, float) for r in roads])
    z[z <= NO_Z] = np.nan
    line = np.repeat(np.arange(len(roads)), [len(r.xy) for r in roads])
    key = np.round(xy / VERTEX_M).astype(np.int64)
    keep = np.r_[True, (line[1:] != line[:-1]) | (key[1:] != key[:-1]).any(axis=1)]
    xy, z, line = xy[keep], z[keep], line[keep]
    first = np.r_[True, line[1:] != line[:-1]]
    last = np.r_[line[1:] != line[:-1], True]
    n = np.bincount(line, minlength=len(roads))[line]
    weight = np.where(first | last, 1, 2).astype(np.int64)
    ok = n >= 2                                          # a line left with one point is no line
    return xy[ok], z[ok], weight[ok]


def _split_by_height(z, w):
    """The arms of each height level at one point: heights DZ_MIN or more apart are separate levels; unknown heights
    join the lowest level."""
    known = ~np.isnan(z)
    if not known.any():
        return [int(w.sum())]
    order = np.argsort(z[known], kind="stable")
    zk, wk = z[known][order], w[known][order]
    levels, current = [], int(wk[0])
    for i in range(1, len(zk)):
        if zk[i] - zk[i - 1] >= DZ_MIN:
            levels.append(current)
            current = 0
        current += int(wk[i])
    levels.append(current)
    levels[0] += int(w[~known].sum())
    return levels


_NEIGHBOURS = ((1, 0), (0, 1), (1, 1), (1, -1))


def _points(xy):
    """(point number of each vertex, vertices per point): vertices in the same or neighbouring VERTEX_M cells are one
    point (rule 2), so two vertices a few cm apart on either side of a cell edge are still joined."""
    cell = np.floor(xy / VERTEX_M).astype(np.int64)
    cells, inv = np.unique(cell, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    label = np.arange(len(cells))
    lo = cells.min(axis=0) - 1
    span = cells[:, 1].max() - lo[1] + 2
    code = (cells[:, 0] - lo[0]) * span + (cells[:, 1] - lo[1])     # sorted like `cells` (np.unique sorts rows)
    a_all, b_all = [], []
    for dx, dy in _NEIGHBOURS:
        target = code + dx * span + dy
        j = np.searchsorted(code, target)
        hit = (j < len(code)) & (code[np.minimum(j, len(code) - 1)] == target)
        a_all.append(np.flatnonzero(hit))
        b_all.append(j[hit])
    a, b = np.concatenate(a_all), np.concatenate(b_all)
    while len(a):                                                    # join neighbouring cells (label propagation)
        m = np.minimum(label[a], label[b])
        before = label.copy()
        np.minimum.at(label, a, m)
        np.minimum.at(label, b, m)
        label = label[label]
        if (label == before).all():
            break
    _, point = np.unique(label, return_inverse=True)
    point = point.reshape(-1)[inv]
    return point, np.bincount(point)[point]


def find(roads, area):
    """The intersections of the kept roads inside `area` (minx, miny, maxx, maxy), by the module's rules."""
    xy, z, w = _vertices([r for r in roads if kept(r)])
    if not len(xy):
        return []
    inv, counts = _points(xy)
    arms = np.bincount(inv, weights=w)
    shared = np.flatnonzero((counts >= 2) & (arms[inv] >= MIN_ARMS))    # shared by lines, 3 or more roads
    order = shared[np.argsort(inv[shared], kind="stable")]
    if not len(order):
        return []
    starts = np.flatnonzero(np.r_[True, np.diff(inv[order]) != 0])
    sizes = np.diff(np.r_[starts, len(order)])
    gx = np.add.reduceat(xy[order, 0], starts) / sizes
    gy = np.add.reduceat(xy[order, 1], starts) / sizes
    zo = z[order]
    with np.errstate(invalid="ignore"):
        spread = np.fmax.reduceat(zo, starts) - np.fmin.reduceat(zo, starts)     # NaN when no height is known
    minx, miny, maxx, maxy = area
    inside = (gx >= minx) & (gx <= maxx) & (gy >= miny) & (gy <= maxy)
    one_level = ~(spread >= DZ_MIN)                                            # also NaN: one level
    out = []
    for k in np.flatnonzero(inside):
        if one_level[k]:
            levels = [int(arms[inv[order[starts[k]]]])]
        else:
            g = order[starts[k]:starts[k] + sizes[k]]
            levels = _split_by_height(z[g], w[g])
        out += [Intersection(float(gx[k]), float(gy[k]), a) for a in levels if a >= MIN_ARMS]
    return out


def _rounded(v):
    return round(float(v), 1)


def write_intersections(folder, area, points, roads_per_class, *, fetch_seconds):
    """Write the intersections file and the manifest key into the race package `folder`; the file's path.
    PackageError (from read_manifest) when `folder` holds no race package manifest; nothing is written then."""
    folder = Path(folder)
    manifest = read_manifest(folder)
    pts = sorted(([_rounded(p.x), _rounded(p.y), int(p.arms)] for p in points), key=lambda p: (-p[1], p[0]))
    doc = {
        "format": FORMAT,
        "crs": "EPSG:25832",
        "area": [float(v) for v in area],
        "count": len(pts),
        "rules": {"classes": f"{ROAD_PREFIX}* except status {', '.join(STATUS_LEFT_OUT)}",
                  "min_arms": MIN_ARMS, "dz_min_m": DZ_MIN, "vertex_m": VERTEX_M},
        "points": pts,
    }
    path = folder / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with replaced_on_success(path) as tmp:
        tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    manifest[KEY] = {"file": FILE.as_posix(), "count": len(pts), "roads_per_class": dict(roads_per_class),
                     "fetch_seconds": round(float(fetch_seconds), 1), "source": SOURCE}
    with replaced_on_success(folder / MANIFEST) as tmp:
        tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path
