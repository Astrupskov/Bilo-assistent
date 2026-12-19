"""Map objects of a race package (S3): points, lines and corners found in the Kort25 tiles by O-Rens's colour groups.

Per window of the map (a block of level-0 tiles with a margin from its neighbours):
1. `orens.core.shape_groups.split_shapes` repaints tree groups and spot heights in their own colours (S53a), then
   `orens.core.remove_color.group_parts` gives each group's core pixels (exact legend colours plus CIELAB ΔE76 within
   O-Rens's tolerance, anchored to exact pixels; never exact RGB matching).
2. Each object type turns its mask into geometry:
   - points: the centre of each piece (a tree disc, a spring's dot, a spot height's dot);
   - lines: a closing joins dashes and small breaks, the skeleton is traced into polylines and simplified;
   - areas: the outline is simplified and a corner is a vertex where it turns more than CORNER_DEG.
3. Only geometry inside the window's core is kept; lines are cut at the core edge. Each piece gets a label that is the
   same for every part of it in the window; the labels on the core edges (`edges`) let the package step give an object
   that crosses a block edge one object number.

All thresholds are first guesses from O-Rens's real crops (S3 plan, ASSUMPTION - confirm) and are tuned on the
check images of a real package.
"""
import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from orens.core.groups import KORT25
from orens.core.remove_color import group_parts
from orens.core.shape_groups import PAD as SHAPES_PAD
from orens.core.shape_groups import split_shapes
from orens.fetch.tiles import TILE_FILE_MAX_BYTES, TILE_PX, TileKey
from orens.geo import replaced_on_success
from PIL import Image
from skimage.morphology import skeletonize

from . import objindex
from .objindex import CORNERS, LINE, POINT, CellGrid, IndexWriter

SERIES = "kort25"
MPP = KORT25.mpp                      # 1.25 m per pixel at level 0
NO_CUT = (False, False, False, False)

# --- thresholds (ASSUMPTION - confirm; S3 plan) ---
CLOSE_PX = 5            # closing (disc) that joins small breaks in lines
DASH_CLOSE_PX = 9       # dashed lines: Havdrup's paths have gaps of up to 8 px (113 pieces at 5 px, 25 at 9)
LINE_SIMPLIFY_PX = 1.2  # polylines kept within 1.5 m
AREA_SIMPLIFY_PX = 2.0  # outlines kept within 2.5 m before corners are looked for
CORNER_DEG = 30.0       # a corner turns more than this (overview)
# S7 step 2: with Bilo-Kort c427477 (S160's forest edge), a wood's inner corner can come out cut off at 45°: two
# half turns a few pixels apart. Two neighbouring corners at most CHAMFER_PX apart, each turning less than
# CHAMFER_DEG, are one corner at their middle. A real corner of a small building turns about 90° and stays two.
CHAMFER_PX = 5.0        # 6.25 m
CHAMFER_DEG = 60.0
EDGE_PX = 2             # corners this close to the window's edge come from the cut, not the map
MIN_TREE_PX = 20
SPRING_HALF_PX = 3.5    # a spring's dot is at least 7 px across; streams are at most 5-6 px wide (Havdrup, Ejby)
SPRING_PX = (20, 250)   # area of a spring's dot
FILL_CLOSE_PX = 7       # fill areas: thin lines drawn over them (paths, contours, hedges) are bridged, never white
WHITE_HOLE = 0.5        # a hole in a fill area is kept (a clearing) when at least this share of it is white;
                        # otherwise it is what is drawn on top (buildings, text) and is filled
KOTE_JOIN_PX = 15       # joins a spot height's dot and its digits
KOTE_DOT_SIDE = (4, 10)
KOTE_DOT_AREA = (12, 50)


@dataclass(frozen=True)
class ObjType:
    name: str           # Danish, shown on the iPad
    shape: int          # POINT, LINE or CORNERS
    groups: tuple       # O-Rens Kort25 colour groups (their masks are joined)
    min_px: int = 0     # areas: smallest piece kept (px); lines: shortest skeleton kept (px)
    close_px: int = CLOSE_PX    # lines: the closing that joins breaks and dashes


TYPES = (
    ObjType("Trægruppe", POINT, ("Trees",), MIN_TREE_PX),
    ObjType("Kote", POINT, ("Spot heights",)),
    ObjType("Kilde", POINT, ("Water",)),
    ObjType("Levende hegn", LINE, ("Hedges/trees",), 8),
    ObjType("Vandløb/grøft", LINE, ("Water",), 8),
    ObjType("Sti", LINE, ("Paths",), 8, DASH_CLOSE_PX),
    ObjType("Højdekurve", LINE, ("Contours",), 20),       # 25 m: drops most height numbers
    ObjType("Grænse", LINE, ("Boundaries",), 8, DASH_CLOSE_PX),
    ObjType("Bygning", CORNERS, ("Building fill",), 20),  # black and grey buildings, silos, tanks (O-Rens S118)
    ObjType("Bebyggelse", CORNERS, ("Built-up grey",), 100),
    ObjType("Industri", CORNERS, ("Industrial grey",), 100),
    ObjType("Bykerne", CORNERS, ("Town centre",), 100),
    ObjType("Have/park", CORNERS, ("Park/garden",), 100),
    ObjType("Skov", CORNERS, ("Wood",), 100),
    ObjType("Hede", CORNERS, ("Heath",), 100),
    ObjType("Vådområde", CORNERS, ("Wetland", "Wetland stripes"), 100),
    ObjType("Sportsanlæg", CORNERS, ("Sports ground",), 100),
)
TYPE_NAMES = [t.name for t in TYPES]
_T = {t.name: n for n, t in enumerate(TYPES)}
SIDES = ("in_top", "in_bottom", "in_left", "in_right", "out_top", "out_bottom", "out_left", "out_right")


class ObjectsError(ValueError):
    """The objects of a package cannot be made; the message says why."""


@dataclass
class Found:
    label: int          # the piece in this window (same label for every part of one piece)
    type: int           # index in TYPES
    shape: int
    xy: np.ndarray      # N x 2, EPSG:25832 metres (a polyline, a list of corners, or one point)


@dataclass
class WindowResult:
    found: list
    n_labels: int
    edges: dict = field(default_factory=dict)    # type -> {side: int32 labels along that line of the core}


def pixel_to_world(rc, x0, y0):
    """(row, col) pixel centres of a window whose top-left corner is (x0, y0) to EPSG:25832 (x, y)."""
    rc = np.asarray(rc, np.float64)
    return np.stack([x0 + (rc[:, 1] + 0.5) * MPP, y0 - (rc[:, 0] + 0.5) * MPP], axis=1)


# --- masks --------------------------------------------------------------------------------------------------------

def _masks(rgb, cut):
    split = split_shapes(rgb, SERIES, cut=cut)
    names = {g for t in TYPES for g in t.groups}
    return {g: group_parts(split, g, series=SERIES, edges=False)[0] for g in sorted(names)}


def _remove_small(mask, min_px):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.view(np.uint8), connectivity=8)
    if n <= 1 or min_px <= 1:
        return mask
    keep = stats[:, cv2.CC_STAT_AREA] >= min_px
    keep[0] = False
    return keep[lab]


def _labels(mask):
    n, lab = cv2.connectedComponents(mask.view(np.uint8), connectivity=8)
    return n - 1, lab


# --- points ---------------------------------------------------------------------------------------------------------

def _centres(mask, min_px=1, max_px=None):
    n, lab, stats, cen = cv2.connectedComponentsWithStats(mask.view(np.uint8), connectivity=8)
    out = []
    for k in range(1, n):
        a = stats[k, cv2.CC_STAT_AREA]
        if a >= min_px and (max_px is None or a <= max_px):
            out.append((cen[k][1], cen[k][0]))           # (row, col)
    return out


def _spring_dots(water):
    """The dots of springs (Kilde): the parts of the water mask thicker than any stream."""
    d = cv2.distanceTransform(water.view(np.uint8), cv2.DIST_L2, 3)
    core = (d >= SPRING_HALF_PX).view(np.uint8)
    if not core.any():
        return np.zeros_like(water)
    r = int(math.ceil(SPRING_HALF_PX)) * 2 + 1
    dots = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r, r))).astype(bool) & water
    return _remove_small(dots, SPRING_PX[0]) & ~_remove_small(dots, SPRING_PX[1] + 1)


def _fill_covered_holes(mask, rgb):
    """A fill area with what is drawn on top of it filled in: thin lines (a closing that never adds white pixels)
    and holes that are mostly not white (buildings, text, symbols). White holes (clearings) are kept."""
    white = np.all(rgb >= 245, axis=2)
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (FILL_CLOSE_PX, FILL_CLOSE_PX))
    mask = mask | (cv2.morphologyEx(mask.view(np.uint8), cv2.MORPH_CLOSE, disc).astype(bool) & ~white)
    inv = (~mask).view(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    if n <= 1:
        return mask
    h, w = mask.shape
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    white_count = np.bincount(lab[white], minlength=n)
    share = white_count / np.maximum(stats[:, cv2.CC_STAT_AREA], 1)
    fill = share < WHITE_HOLE
    fill[0] = False
    fill[border] = False
    out = mask.copy()
    out[fill[lab] & (lab > 0)] = True
    return out


def _kote_points(mask):
    """One point per spot height: the centre of its dot (the round piece of dot size beside the digits), or of the
    whole spot height when no dot is seen."""
    if not mask.any():
        return []
    join = cv2.dilate(mask.view(np.uint8), np.ones((KOTE_JOIN_PX, KOTE_JOIN_PX), np.uint8))
    n_g, groups = cv2.connectedComponents(join, connectivity=8)
    n, lab, stats, cen = cv2.connectedComponentsWithStats(mask.view(np.uint8), connectivity=8)
    best = {}
    for k in range(1, n):
        x, y, w, h, a = stats[k]
        g = groups[int(cen[k][1]), int(cen[k][0])] or groups[y, x]
        lo, hi = KOTE_DOT_SIDE
        if lo <= w <= hi and lo <= h <= hi and KOTE_DOT_AREA[0] <= a <= KOTE_DOT_AREA[1] and a >= 0.5 * w * h:
            score = abs(a - 30)
            if g not in best or score < best[g][0]:
                best[g] = (score, (cen[k][1], cen[k][0]))
    out = []
    for g in range(1, n_g):
        if g in best:
            out.append(best[g][1])
        else:
            ys, xs = np.nonzero((groups == g) & mask)
            if len(ys):
                out.append((ys.mean(), xs.mean()))
    return out


# --- lines ----------------------------------------------------------------------------------------------------------

_OFFS = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def trace_skeleton(sk):
    """Polylines ((N x 2) row, col int arrays) along a one-pixel-wide skeleton: from end/branch pixel to end/branch
    pixel, plus closed loops. A diagonal step is used only where no 4-neighbour joins the two pixels."""
    h, w = sk.shape
    ys, xs = np.nonzero(sk)
    if len(ys) == 0:
        return []
    ids = np.full((h + 2, w + 2), -1, np.int64)
    ids[ys + 1, xs + 1] = np.arange(len(ys))
    on = ids >= 0
    nbrs = [[] for _ in range(len(ys))]
    for dy, dx in _OFFS:
        other = ids[ys + 1 + dy, xs + 1 + dx]
        ok = other >= 0
        if dy and dx:                                      # skip a diagonal that a 4-neighbour already joins
            ok &= ~on[ys + 1 + dy, xs + 1] & ~on[ys + 1, xs + 1 + dx]
        for i, j in zip(np.nonzero(ok)[0].tolist(), other[ok].tolist()):
            nbrs[i].append(j)
    deg = np.array([len(n) for n in nbrs])
    used = set()
    lines = []

    def walk(a, b):
        path = [a, b]
        used.add((min(a, b), max(a, b)))
        prev, cur = a, b
        while deg[cur] == 2:
            nxt = nbrs[cur][0] if nbrs[cur][0] != prev else nbrs[cur][1]
            e = (min(cur, nxt), max(cur, nxt))
            if e in used:
                break
            used.add(e)
            path.append(nxt)
            prev, cur = cur, nxt
        return path

    for a in np.nonzero(deg != 2)[0].tolist():
        for b in nbrs[a]:
            if (min(a, b), max(a, b)) not in used:
                lines.append(walk(a, b))
    for a in np.nonzero(deg == 2)[0].tolist():             # loops: every pixel has two neighbours
        b = nbrs[a][0]
        if (min(a, b), max(a, b)) not in used:
            lines.append(walk(a, b))
    return [np.stack([ys[p], xs[p]], axis=1) for p in lines if len(p) >= 2]


def _simplify(rc, eps, closed=False):
    pts = rc[:, ::-1].astype(np.float32).reshape(-1, 1, 2)          # OpenCV wants (x, y)
    out = cv2.approxPolyDP(pts, eps, closed).reshape(-1, 2)[:, ::-1]
    return out


def _line_pieces(mask, min_px, close_px=CLOSE_PX):
    """(label image, n, [(label, (N x 2) row/col polyline)]) of a line group's mask."""
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_px, close_px))
    closed = cv2.morphologyEx(mask.view(np.uint8), cv2.MORPH_CLOSE, disc)
    n, lab = _labels(closed.astype(bool))
    sk = skeletonize(closed.astype(bool))
    length = np.bincount(lab[sk], minlength=n + 1)
    pieces = []
    for poly in trace_skeleton(sk):
        label = int(lab[poly[0, 0], poly[0, 1]])
        if label and length[label] >= min_px:
            loop = len(poly) > 2 and np.array_equal(poly[0], poly[-1])
            s = _simplify(poly, LINE_SIMPLIFY_PX, closed=False) if not loop else _simplify(poly[:-1], LINE_SIMPLIFY_PX, True)
            if loop:
                s = np.vstack([s, s[:1]])
            if len(s) >= 2:
                pieces.append((label, s))
    return n, lab, pieces


def split_on_grid(xy, xs, ys):
    """Cut a polyline (N x 2 metres) where it crosses the vertical lines x = xs and horizontal lines y = ys; returns the
    pieces (each M x 2, M >= 2) in order. Crossing points are added to both neighbouring pieces."""
    xy = np.asarray(xy, np.float64)
    pieces, cur = [], [xy[0]]
    for a, b in zip(xy[:-1], xy[1:]):
        d = b - a
        ts = []
        for v in xs:
            if d[0] and min(a[0], b[0]) < v < max(a[0], b[0]):
                ts.append((v - a[0]) / d[0])
        for v in ys:
            if d[1] and min(a[1], b[1]) < v < max(a[1], b[1]):
                ts.append((v - a[1]) / d[1])
        for t in sorted(ts):
            p = a + t * d
            cur.append(p)
            pieces.append(np.array(cur))
            cur = [p]
        cur.append(b)
    pieces.append(np.array(cur))
    return [p for p in pieces if len(p) >= 2]


def _clip_to_rect(xy, rect):
    """The pieces of a polyline inside rect (xmin, ymin, xmax, ymax); a piece is kept when its middle is inside."""
    xmin, ymin, xmax, ymax = rect
    out = []
    for p in split_on_grid(xy, (xmin, xmax), (ymin, ymax)):
        m = (p[len(p) // 2 - 1] + p[len(p) // 2]) / 2 if len(p) % 2 == 0 else p[len(p) // 2]
        if len(p) == 2:
            m = (p[0] + p[1]) / 2
        if xmin <= m[0] <= xmax and ymin <= m[1] <= ymax:
            out.append(p)
    return out


# --- areas ----------------------------------------------------------------------------------------------------------

def corners_of(outline, eps=AREA_SIMPLIFY_PX, min_deg=CORNER_DEG):
    """Corners (row, col) of a closed outline ((N x 2) row/col): vertices of the simplified outline where it turns
    more than min_deg degrees."""
    s = _simplify(outline, eps, closed=True).astype(np.float64)
    if len(s) < 3:
        return np.zeros((0, 2))
    prev, nxt = np.roll(s, 1, axis=0), np.roll(s, -1, axis=0)
    a, b = s - prev, nxt - s
    na, nb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
    ok = (na > 0) & (nb > 0)
    cos = np.einsum("ij,ij->i", a, b) / np.maximum(na * nb, 1e-9)
    turn = np.degrees(np.arccos(np.clip(cos, -1, 1)))
    keep = ok & (turn > min_deg)
    pts, turns = s[keep], turn[keep]
    if len(pts) < 2:
        return pts
    def pair(i, j):
        return turns[i] < CHAMFER_DEG and turns[j] < CHAMFER_DEG and np.linalg.norm(pts[j] - pts[i]) <= CHAMFER_PX

    n = len(pts)
    # The outline starts anywhere, so a cut-off corner can straddle its start: then begin with the last point
    # (S7 step 2 security review L1).
    wrap = n > 2 and pair(n - 1, 0) and not pair(0, 1)
    order = [n - 1] + list(range(n - 1)) if wrap else list(range(n))   # the last point first, so it pairs with 0
    out, used = [], set()
    for a, b in zip(order, order[1:] + order[:1]):
        if a in used:
            continue
        if b not in used and a != b and pair(a, b) and n > 2:
            out.append((pts[a] + pts[b]) / 2)
            used.update((a, b))
        else:
            out.append(pts[a])
            used.add(a)
    return np.asarray(out)


def _area_corners(mask, lab):
    """[(label, corners (N x 2 row/col, at the outer edges of the pixels))] of an area group's cleaned mask."""
    contours, _ = cv2.findContours(mask.view(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in contours:
        c = c.reshape(-1, 2)[:, ::-1]                                 # (row, col)
        if len(c) < 4:
            continue
        cs = corners_of(c)
        if len(cs):
            # a contour runs through the centres of the outline pixels: move each corner half a pixel outwards,
            # away from the piece (towards the side with no mask pixels)
            cs = _outwards(cs, mask)
            out.append((int(lab[c[0, 0], c[0, 1]]), cs))
    return out


def _outwards(cs, mask):
    """Move each corner half a pixel diagonally towards the side with the most pixels outside the piece."""
    h, w = mask.shape

    def outside(r, c):
        return not (0 <= r < h and 0 <= c < w) or not mask[r, c]

    res = []
    for r, c in cs:
        ri, ci = int(round(r)), int(round(c))
        best, pick = -1, (r, c)
        for dr in (-1, 1):
            for dc in (-1, 1):
                score = outside(ri + dr, ci) + outside(ri, ci + dc) + outside(ri + dr, ci + dc)
                if score > best:
                    best, pick = score, (r + dr / 2, c + dc / 2)
        res.append(pick)
    return np.array(res)


# --- one window -----------------------------------------------------------------------------------------------------

def find_in_window(rgb, x0, y0, core=None, cut=NO_CUT):
    """The objects of one window. rgb: H x W x 3 uint8 with top-left corner (x0, y0) in EPSG:25832; core: (r0, r1, c0,
    c1) the part whose objects are kept (default: all); cut: (top, bottom, left, right) True where the map goes on
    beyond the window (O-Rens's spot-height rule then leaves a cut spot height to the neighbour)."""
    h, w = rgb.shape[:2]
    r0, r1, c0, c1 = core or (0, h, 0, w)
    masks = _masks(rgb, cut)
    rect = (x0 + c0 * MPP, y0 - r1 * MPP, x0 + c1 * MPP, y0 - r0 * MPP)
    found, edges, n_labels = [], {}, 0

    def in_core(rc):
        return r0 <= rc[0] < r1 and c0 <= rc[1] < c1

    water = masks["Water"]
    springs = _spring_dots(water)
    for t, ot in enumerate(TYPES):
        mask = masks[ot.groups[0]].copy()
        for g in ot.groups[1:]:
            mask |= masks[g]
        if ot.name == "Kilde":
            pts = _centres(springs)
        elif ot.name == "Kote":
            pts = _kote_points(mask)
        elif ot.shape == POINT:
            pts = _centres(mask, ot.min_px)
        if ot.shape == POINT:
            for rc in pts:
                if in_core(rc):
                    n_labels += 1
                    found.append(Found(n_labels, t, POINT, pixel_to_world(np.array([rc]), x0, y0)))
            continue
        if ot.name == "Vandløb/grøft":
            mask &= ~cv2.dilate(springs.view(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        if ot.shape == LINE:
            n, lab, pieces = _line_pieces(mask, ot.min_px, ot.close_px)
            for label, rc in pieces:
                for part in _clip_to_rect(pixel_to_world(rc, x0, y0), rect):
                    found.append(Found(n_labels + label, t, LINE, part))
        else:
            if ot.name != "Bygning":
                mask = _fill_covered_holes(mask, rgb)
            mask = _remove_small(mask, ot.min_px)
            n, lab = _labels(mask)
            for label, cs in _area_corners(mask, lab):
                keep = [(r, c) for r, c in cs
                        if in_core((r, c)) and EDGE_PX <= r <= h - EDGE_PX and EDGE_PX <= c <= w - EDGE_PX]
                if keep:
                    xy = pixel_to_world(np.array(keep), x0, y0)
                    found.append(Found(n_labels + label, t, CORNERS, xy))
        edges[t] = _edge_labels(lab, n_labels, (r0, r1, c0, c1))
        n_labels += n
    return WindowResult(_merge_corners(found), n_labels, edges)


def _merge_corners(found):
    """One CORNERS entry per label (an area with holes has several outlines)."""
    out, corners = [], {}
    for f in found:
        if f.shape == CORNERS:
            if f.label in corners:
                corners[f.label].xy = np.vstack([corners[f.label].xy, f.xy])
                continue
            corners[f.label] = f
        out.append(f)
    return out


def _edge_labels(lab, offset, core):
    r0, r1, c0, c1 = core
    h, w = lab.shape
    g = np.where(lab > 0, lab + offset, 0).astype(np.int32)
    z_row, z_col = np.zeros(c1 - c0, np.int32), np.zeros(r1 - r0, np.int32)
    return {
        "in_top": g[r0, c0:c1], "in_bottom": g[r1 - 1, c0:c1],
        "in_left": g[r0:r1, c0], "in_right": g[r0:r1, c1 - 1],
        "out_top": g[r0 - 1, c0:c1] if r0 > 0 else z_row, "out_bottom": g[r1, c0:c1] if r1 < h else z_row,
        "out_left": g[r0:r1, c0 - 1] if c0 > 0 else z_col, "out_right": g[r0:r1, c1] if c1 < w else z_col,
    }


# --- the whole package --------------------------------------------------------------------------------------------

BLOCK_TILES = 4          # a block is 4 x 4 level-0 tiles (2,048 px): O-Rens's masks cost about the same per call
WINDOW_PAD = SHAPES_PAD  # px of the neighbour tiles around a block (O-Rens's shape rules look this far)
PROGRESS_EVERY = 10      # blocks between progress reports
WORK_FORMAT = 1
WORK_MAX_BYTES = 256 * 2 ** 20     # a work file of one block is far smaller (about 0.1-1 MB)
WORK_MAX_ITEMS = 50_000_000
OBJECTS_DIR = "objects"
WORK_DIR = "work"


@dataclass(frozen=True)
class Progress:
    done: int
    total: int
    seconds: float


@dataclass(frozen=True)
class Summary:
    blocks: int
    done: int
    objects: int
    per_type: dict
    bytes: int
    seconds: float
    complete: bool


def _read_tile(path):
    try:
        if path.stat().st_size > TILE_FILE_MAX_BYTES:
            raise ObjectsError(f"the map tile {path.name} is larger than a map tile can be; run fetch again to "
                               "replace it")
        with Image.open(path, formats=["PNG"]) as im:
            if im.size != (TILE_PX, TILE_PX):
                raise ObjectsError(f"the map tile {path.name} is {im.size[0]} x {im.size[1]} px, not {TILE_PX} x "
                                   f"{TILE_PX}; run fetch again to replace it")
            return np.asarray(im.convert("RGB"))
    except ObjectsError:
        raise
    except FileNotFoundError:
        raise ObjectsError(f"the map tile {path.name} is missing; run fetch again to complete the package") from None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ObjectsError(f"the map tile {path.name} is damaged or not a PNG; run fetch again to replace it") from None


@dataclass(frozen=True)
class _Block:
    bi: int
    bj: int
    i0: int          # first cell (tile) column of the core in the package grid
    i1: int          # one past the last
    j0: int
    j1: int


def _blocks(grid, block_tiles):
    out = []
    for bj, j0 in enumerate(range(0, grid.rows, block_tiles)):
        for bi, i0 in enumerate(range(0, grid.cols, block_tiles)):
            out.append(_Block(bi, bj, i0, min(i0 + block_tiles, grid.cols), j0, min(j0 + block_tiles, grid.rows)))
    return out


def _window(tiles_dir, grid, b):
    """(rgb, top-left x, y, core, cut): the block's tiles with WINDOW_PAD px of the neighbour tiles in the package."""
    left, top = WINDOW_PAD if b.i0 > 0 else 0, WINDOW_PAD if b.j0 > 0 else 0
    right, bottom = WINDOW_PAD if b.i1 < grid.cols else 0, WINDOW_PAD if b.j1 < grid.rows else 0
    px0, py0 = b.i0 * TILE_PX - left, b.j0 * TILE_PX - top           # window in package pixels
    px1, py1 = b.i1 * TILE_PX + right, b.j1 * TILE_PX + bottom
    rgb = np.empty((py1 - py0, px1 - px0, 3), np.uint8)
    for j in range(py0 // TILE_PX, -(-py1 // TILE_PX)):
        for i in range(px0 // TILE_PX, -(-px1 // TILE_PX)):
            key = TileKey(SERIES, 0, grid.col0 + i, grid.row0 + j)
            tile = _read_tile(tiles_dir / key.file_name)
            ty0, tx0 = j * TILE_PX, i * TILE_PX
            ya, yb = max(py0, ty0), min(py1, ty0 + TILE_PX)
            xa, xb = max(px0, tx0), min(px1, tx0 + TILE_PX)
            rgb[ya - py0:yb - py0, xa - px0:xb - px0] = tile[ya - ty0:yb - ty0, xa - tx0:xb - tx0]
    sw = grid.cell_sw(0, 0)
    x0 = sw[0] + px0 * MPP
    y0 = sw[1] + objindex.CELL_M - py0 * MPP
    core = (top, top + (b.j1 - b.j0) * TILE_PX, left, left + (b.i1 - b.i0) * TILE_PX)
    cut = (top > 0, bottom > 0, left > 0, right > 0)
    return rgb, x0, y0, core, cut


def _block_parts(found, grid, b):
    """The block's objects as index parts: (cell i, cell j, label, type, shape, uint16 vertices)."""
    xs = [grid.cell_sw(i, 0)[0] for i in range(b.i0, b.i1 + 1)]
    ys = [grid.cell_sw(0, j)[1] for j in range(b.j0 - 1, b.j1)]         # cell_sw(0, j - 1)[1] is cell j's top
    parts = []

    def cell(x, y):
        c = grid.cell_of(x, y)
        if c is None:
            return None
        i, j = c
        return (min(max(i, b.i0), b.i1 - 1), min(max(j, b.j0), b.j1 - 1))

    for f in found:
        if f.shape == POINT:
            c = cell(*f.xy[0])
            if c:
                parts.append((c, f.label, f.type, POINT, f.xy))
        elif f.shape == CORNERS:
            by_cell = {}
            for p in f.xy:
                c = cell(*p)
                if c:
                    by_cell.setdefault(c, []).append(p)
            for c, pts in by_cell.items():
                parts.append((c, f.label, f.type, CORNERS, np.array(pts)))
        else:
            for piece in split_on_grid(f.xy, xs, ys):
                c = cell(*((piece[0] + piece[1]) / 2))
                if c:
                    parts.append((c, f.label, f.type, LINE, piece))
    out = []
    for c, label, t, shape, xy in parts:
        v = objindex.to_cell_units(xy, grid.cell_sw(*c))
        if shape == LINE:
            keep = np.ones(len(v), bool)
            keep[1:] = np.any(v[1:] != v[:-1], axis=1)                    # drop repeated vertices
            v = v[keep]
            if len(v) < 2:
                continue
        out.append((c, label, t, shape, v))
    return out


def _save_block(path, res, parts, b, block_tiles, area, params):
    arrays = {
        "meta": np.array([WORK_FORMAT, res.n_labels, b.bi, b.bj, block_tiles], np.int64),
        "params": params,
        "area": np.asarray(area, np.float64),
        "p_cell": np.array([c for c, *_ in parts], np.int32).reshape(-1, 2),
        "p_label": np.array([p[1] for p in parts], np.int64),
        "p_type": np.array([p[2] for p in parts], np.uint8),
        "p_shape": np.array([p[3] for p in parts], np.uint8),
        "p_n": np.array([len(p[4]) for p in parts], np.int64),
        "verts": (np.vstack([p[4] for p in parts]) if parts else np.zeros((0, 2), np.uint16)).astype(np.uint16),
    }
    for t, sides in res.edges.items():
        for side in SIDES:
            arrays[f"e{t}_{side}"] = np.asarray(sides[side], np.int32)
    with replaced_on_success(path) as tmp:
        with open(tmp, "wb") as f:
            np.savez_compressed(f, **arrays)


_EDGE_KEY = re.compile(r"e(\d{1,2})_(in|out)_(top|bottom|left|right)")
_WORK_KEYS = {"meta", "params", "area", "p_cell", "p_label", "p_type", "p_shape", "p_n", "verts"}


def _params():
    """What a finished block depends on besides its tiles: the type table, the thresholds and the O-Rens commit. A work
    file made with other values is made again."""
    text = json.dumps([[(t.name, t.shape, t.groups, t.min_px, t.close_px) for t in TYPES],
                       [CLOSE_PX, DASH_CLOSE_PX, LINE_SIMPLIFY_PX, AREA_SIMPLIFY_PX, CORNER_DEG, EDGE_PX, MIN_TREE_PX,
                        SPRING_HALF_PX, SPRING_PX, FILL_CLOSE_PX, WHITE_HOLE, KOTE_JOIN_PX, KOTE_DOT_SIDE,
                        KOTE_DOT_AREA, WINDOW_PAD], _orens_commit()])
    return np.frombuffer(hashlib.sha256(text.encode("utf-8")).digest(), np.uint8)


def _load_block(path, b, block_tiles, area, params):
    """The arrays of a finished block, or None if the file is missing, damaged, from another run or with values out
    of range (threat model T1: work files are read as untrusted input)."""
    try:
        if path.stat().st_size > WORK_MAX_BYTES:
            return None
        with np.load(path, allow_pickle=False) as z:
            if len(z.files) > len(_WORK_KEYS) + 8 * len(TYPES):
                return None
            d = {}
            for k in z.files:
                if k not in _WORK_KEYS and not _EDGE_KEY.fullmatch(k):
                    return None
                d[k] = z[k]
                if d[k].size > WORK_MAX_ITEMS:
                    return None
        meta = d["meta"].tolist()
        if (len(meta) != 5 or meta[0] != WORK_FORMAT or meta[2:] != [b.bi, b.bj, block_tiles]
                or not 0 <= meta[1] <= WORK_MAX_ITEMS
                or not np.array_equal(d["params"], params)
                or not np.array_equal(d["area"], np.asarray(area, np.float64))):
            return None
        n, n_labels = len(d["p_label"]), meta[1]
        if not (d["p_cell"].shape == (n, 2) and len(d["p_type"]) == len(d["p_shape"]) == len(d["p_n"]) == n
                and d["verts"].dtype == np.uint16 and d["verts"].ndim == 2 and d["verts"].shape[1] == 2
                and int(d["p_n"].sum()) == len(d["verts"])):
            return None
        if n and not (d["p_label"].min() >= 1 and d["p_label"].max() <= n_labels and d["p_n"].min() >= 1
                      and d["p_type"].max() < len(TYPES) and d["p_shape"].max() <= CORNERS
                      and d["p_cell"][:, 0].min() >= b.i0 and d["p_cell"][:, 0].max() < b.i1
                      and d["p_cell"][:, 1].min() >= b.j0 and d["p_cell"][:, 1].max() < b.j1):
            return None
        for k, v in d.items():
            m = _EDGE_KEY.fullmatch(k)
            if m and (int(m.group(1)) >= len(TYPES) or v.ndim != 1 or (v.size and (v.min() < 0 or v.max() > n_labels))):
                return None
        return d
    except Exception:          # any damage (zip, header, size, MemoryError): the block is made again
        return None


def _block_path(work, b):
    return work / f"block_{b.bi}_{b.bj}.npz"


class _UnionFind:
    def __init__(self, n):
        self.parent = np.arange(n, dtype=np.int64)

    def _find(self, a):
        p = self.parent
        root = a
        while p[root] != root:
            root = p[root]
        while p[a] != root:
            p[a], a = root, p[a]
        return root

    def union_pairs(self, a, b):
        pairs = np.unique(np.stack([a, b], axis=1), axis=0) if len(a) else np.zeros((0, 2), np.int64)
        for x, y in pairs.tolist():
            rx, ry = self._find(x), self._find(y)
            if rx != ry:
                self.parent[max(rx, ry)] = min(rx, ry)

    def roots(self):
        p = self.parent
        while True:
            q = p[p]
            if np.array_equal(q, p):
                return p
            p = q


def _edge_pairs(a_edges, a_off, b_edges, b_off, a_side, b_side):
    """Global label pairs of two neighbouring blocks that see the same piece on their shared edge."""
    out_a, out_b = [], []
    for t in a_edges:
        if t not in b_edges:
            continue
        for sa, sb in ((f"in_{a_side}", f"out_{b_side}"), (f"out_{a_side}", f"in_{b_side}")):
            x, y = a_edges[t][sa], b_edges[t][sb]
            if len(x) != len(y):
                continue
            both = (x > 0) & (y > 0)
            out_a.append(x[both].astype(np.int64) - 1 + a_off)
            out_b.append(y[both].astype(np.int64) - 1 + b_off)
    if not out_a:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(out_a), np.concatenate(out_b)


def _edges_of(d):
    out = {}
    for k in d:
        if k.startswith("e") and "_" in k:
            t, side = k[1:].split("_", 1)
            out.setdefault(int(t), {})[side] = d[k]
    return out


def _remove_temp_files(out, work):
    """Temporary files of an earlier run that was killed (fixed name patterns of this module and O-Rens's
    replaced_on_success; nothing else is touched)."""
    for folder, patterns in ((out, (".objects.parts.*.tmp", ".objects.vertices.*.tmp", ".objects.bin.*.tmp",
                                    ".index.json.*.tmp")), (work, (".block_*.npz.*.tmp",))):
        for pattern in patterns:
            for p in folder.glob(pattern):
                try:
                    p.unlink()
                except OSError:
                    pass


def _write_manifest_objects(folder, entry):
    from .package import MANIFEST, read_manifest
    m = read_manifest(folder)
    m["objects"] = entry
    with replaced_on_success(Path(folder) / MANIFEST) as tmp:
        tmp.write_text(json.dumps(m, indent=2), encoding="utf-8")


def _orens_commit():
    import orens

    from . import orens_link
    return orens_link.actual_commit(Path(orens.__file__).resolve().parents[2])


def build_objects(folder, *, block_tiles=None, progress=None, stop=None, clock=time.monotonic,
                  finder=None):
    """Find the map objects of a complete race package and write `<package>/objects/` (index.json, objects.bin) and
    the manifest's "objects" entry. Works offline from the package's level-0 tiles. `stop()` is asked before each
    block; finished blocks are kept in `objects/work/`, so running it again continues. Returns a Summary."""
    from .package import PackageError, read_manifest
    from .tilegrid import AreaError, tiles_in
    finder = finder or find_in_window
    block_tiles = block_tiles or BLOCK_TILES
    folder = Path(folder)
    try:
        m = read_manifest(folder)
    except PackageError as e:
        raise ObjectsError(str(e)) from None
    if m.get("complete") is not True:
        raise ObjectsError(f"the race package {folder} is not complete; run fetch again to finish it first")
    levels = m.get("levels")
    if not isinstance(levels, list) or 0 not in levels:
        raise ObjectsError(f"the race package {folder} has no level 0 tiles, which the objects are found in")
    try:
        keys = tiles_in(m.get("area"), 0)
    except AreaError as e:
        raise ObjectsError(f"the race package {folder} has a bad area: {e}") from None
    cols = keys[-1].col - keys[0].col + 1
    grid = CellGrid(keys[0].col, keys[0].row, cols, len(keys) // cols)
    area = m["area"]
    blocks = _blocks(grid, block_tiles)
    out = folder / OBJECTS_DIR
    work = out / WORK_DIR
    work.mkdir(parents=True, exist_ok=True)
    start = clock()
    old = m.get("objects") if isinstance(m.get("objects"), dict) else {}
    seconds = old.get("seconds")
    previous = float(seconds) if (not old.get("complete") and isinstance(seconds, (int, float))
                                  and math.isfinite(seconds) and seconds >= 0) else 0.0
    _remove_temp_files(out, work)
    params = _params()
    _write_manifest_objects(folder, {"format": objindex.FORMAT, "complete": False, "folder": OBJECTS_DIR,
                                     "seconds": previous})

    done = 0
    for b in blocks:
        path = _block_path(work, b)
        if _load_block(path, b, block_tiles, area, params) is None:
            if stop is not None and stop():
                seconds = previous + clock() - start
                _write_manifest_objects(folder, {"format": objindex.FORMAT, "complete": False, "folder": OBJECTS_DIR,
                                                 "seconds": round(seconds, 1)})
                return Summary(len(blocks), done, 0, {}, 0, clock() - start, False)
            rgb, x0, y0, core, cut = _window(folder / "tiles", grid, b)
            res = finder(rgb, x0, y0, core=core, cut=cut)
            _save_block(path, res, _block_parts(res.found, grid, b), b, block_tiles, area, params)
        done += 1
        if progress is not None and (done % PROGRESS_EVERY == 0 or done == len(blocks)):
            progress(Progress(done, len(blocks), clock() - start))

    info = _assemble(out, grid, blocks, block_tiles, area, work, params)
    seconds = previous + clock() - start
    entry = {"format": objindex.FORMAT, "complete": True, "folder": OBJECTS_DIR, "objects": info["objects"],
             "per_type": info["per_type"], "parts": info["parts"], "vertices": info["vertices"],
             "bytes": info["bytes"], "seconds": round(seconds, 1), "orens_commit": _orens_commit()}
    _write_manifest_objects(folder, entry)
    for b in blocks:
        try:
            _block_path(work, b).unlink()
        except OSError:
            pass
    try:
        work.rmdir()
    except OSError:
        pass
    return Summary(len(blocks), done, info["objects"], info["per_type"], info["bytes"], clock() - start, True)


def _assemble(out, grid, blocks, block_tiles, area, work, params):
    """Join the finished blocks: one number per object across block edges, then the index file."""
    offsets, total = {}, 0
    labels, types = [], []
    pairs_a, pairs_b = [], []
    edges = {}
    by_pos = {(b.bi, b.bj): b for b in blocks}
    for b in blocks:
        d = _load_block(_block_path(work, b), b, block_tiles, area, params)
        if d is None:
            raise ObjectsError("a finished block of the objects is missing or damaged; run the command again")
        offsets[(b.bi, b.bj)] = total
        labels.append(d["p_label"].astype(np.int64) - 1 + total)
        types.append(d["p_type"])
        e = _edges_of(d)
        edges[(b.bi, b.bj)] = e
        left, up = by_pos.get((b.bi - 1, b.bj)), by_pos.get((b.bi, b.bj - 1))
        if left:
            pa, pb = _edge_pairs(edges[(left.bi, left.bj)], offsets[(left.bi, left.bj)], e, total, "right", "left")
            pairs_a.append(pa)
            pairs_b.append(pb)
        if up:
            pa, pb = _edge_pairs(edges[(up.bi, up.bj)], offsets[(up.bi, up.bj)], e, total, "bottom", "top")
            pairs_a.append(pa)
            pairs_b.append(pb)
        edges.pop((b.bi, b.bj - 1), None)                      # the row above is no longer needed
        total += int(d["meta"][1])
    uf = _UnionFind(max(total, 1))
    if pairs_a:
        uf.union_pairs(np.concatenate(pairs_a), np.concatenate(pairs_b))
    roots = uf.roots()
    all_labels = np.concatenate(labels) if labels else np.zeros(0, np.int64)
    all_types = np.concatenate(types) if types else np.zeros(0, np.uint8)
    used = np.unique(roots[all_labels]) if len(all_labels) else np.zeros(0, np.int64)
    per_type = {}
    for t, ot in enumerate(TYPES):
        per_type[ot.name] = int(len(np.unique(roots[all_labels[all_types == t]])))

    writer = IndexWriter(out, grid, [(t.name, objindex.SHAPE_NAMES[t.shape]) for t in TYPES])
    try:
        for b in blocks:
            d = _load_block(_block_path(work, b), b, block_tiles, area, params)
            if d is None:
                raise ObjectsError("a finished block of the objects is missing or damaged; run the command again")
            ids = np.searchsorted(used, roots[d["p_label"].astype(np.int64) - 1 + offsets[(b.bi, b.bj)]])
            starts = np.concatenate([[0], np.cumsum(d["p_n"])])
            cells = {}
            for k in range(len(ids)):
                c = tuple(int(v) for v in d["p_cell"][k])
                v = d["verts"][starts[k]:starts[k + 1]]
                cells.setdefault(c, []).append((int(ids[k]), int(d["p_type"][k]), int(d["p_shape"][k]), v))
            for j in range(b.j0, b.j1):
                for i in range(b.i0, b.i1):
                    writer.add_cell(i, j, cells.get((i, j), []))
        index = writer.finish(len(used), {"per_type": per_type, "prep": "bilo_observator objects"})
    except BaseException:
        writer.abort()
        raise
    return {"objects": len(used), "per_type": per_type, "parts": index["counts"]["parts"],
            "vertices": index["counts"]["vertices"], "bytes": index["bytes"]}
