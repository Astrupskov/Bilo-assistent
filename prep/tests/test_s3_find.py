"""S3: map objects found in one window of the map (synthetic maps with exact legend colours, and O-Rens's real crops)."""
import cv2
import numpy as np
import pytest

from bilo_observator import objects
from bilo_observator.objects import CORNERS, LINE, POINT, find_in_window
from s3_maps import MPP, crop, crop_world, dashed, rgb_of, white, world

X0, Y0 = 600_000.0, 6_200_000.0          # top-left corner of the synthetic windows


def _of(found, name):
    t = objects.TYPE_NAMES.index(name)
    return [f for f in found if f.type == t]


def _find(img, **kw):
    return find_in_window(img, X0, Y0, **kw).found


def _near(xy, expected, tol):
    return np.min(np.linalg.norm(np.asarray(xy) - np.asarray(expected), axis=1)) <= tol


def test_the_type_table_covers_every_kort25_object_group():
    names = objects.TYPE_NAMES
    assert names[:3] == ["Trægruppe", "Kote", "Kilde"]
    assert {"Levende hegn", "Vandløb/grøft", "Sti", "Højdekurve", "Grænse", "Bygning", "Skov", "Vådområde"} <= set(names)
    shapes = {t.name: t.shape for t in objects.TYPES}
    assert shapes["Trægruppe"] == POINT and shapes["Sti"] == LINE and shapes["Bygning"] == CORNERS
    groups = {g for t in objects.TYPES for g in t.groups}
    assert "Water names" not in groups and "Roads/rail/buildings" not in groups


def test_pixel_centres_in_epsg25832():
    """T9: hand-computed: pixel (row 10, col 20) of a window whose top-left corner is (600000, 6200000)."""
    assert objects.pixel_to_world(np.array([[10, 20]]), X0, Y0).tolist() == [[600_025.625, 6_199_986.875]]


def test_a_tree_group_is_one_point_at_its_centre():
    img = white(200, 200)
    cv2.circle(img, (100, 80), 7, rgb_of("hedge"), -1, cv2.LINE_8)
    trees = _of(_find(img), "Trægruppe")
    assert len(trees) == 1 and trees[0].shape == POINT
    assert np.allclose(trees[0].xy, [world(X0, Y0, 80, 100)], atol=1.0)
    assert _of(_find(img), "Levende hegn") == []


def test_a_hedge_is_one_line_with_the_right_ends():
    img = white(200, 300)
    cv2.line(img, (20, 100), (280, 100), rgb_of("hedge"), 3, cv2.LINE_8)
    hedges = _of(_find(img), "Levende hegn")
    assert len({h.label for h in hedges}) == 1
    pts = np.vstack([h.xy for h in hedges])
    assert _near(pts, world(X0, Y0, 100, 20), 3.0) and _near(pts, world(X0, Y0, 100, 280), 3.0)
    assert _of(_find(img), "Trægruppe") == []


def test_a_dashed_path_is_one_object():
    img = white(200, 300)
    dashed(img, (20, 60), (280, 140), rgb_of("path"), thickness=2, dash=8, gap=4)
    paths = _of(_find(img), "Sti")
    assert len({p.label for p in paths}) == 1
    pts = np.vstack([p.xy for p in paths])
    assert _near(pts, world(X0, Y0, 60, 20), 4.0) and _near(pts, world(X0, Y0, 140, 280), 6.0)


def test_a_rectangular_building_gives_its_four_corners():
    img = white(200, 200)
    cv2.rectangle(img, (60, 50), (99, 79), rgb_of("building"), -1)       # cols 60-99, rows 50-79
    b = _of(_find(img), "Bygning")
    assert len(b) == 1 and b[0].shape == CORNERS
    assert len(b[0].xy) == 4
    x0, y0 = X0 + 60 * MPP, Y0 - 50 * MPP          # outer edges of the pixels
    x1, y1 = X0 + 100 * MPP, Y0 - 80 * MPP
    for corner in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]:
        assert _near(b[0].xy, corner, 1.5), corner


def test_an_l_shaped_building_gives_six_corners():
    img = white(200, 200)
    pts = np.array([[50, 50], [130, 50], [130, 90], [90, 90], [90, 150], [50, 150]], np.int32)
    cv2.fillPoly(img, [pts], rgb_of("building"), cv2.LINE_8)
    b = _of(_find(img), "Bygning")
    assert len(b) == 1 and len(b[0].xy) == 6


def test_a_grey_building_counts_as_a_building():
    img = white(200, 200)
    cv2.rectangle(img, (60, 50), (99, 79), rgb_of("grey_building"), -1)
    assert len(_of(_find(img), "Bygning")) == 1


def test_a_spring_is_a_point_and_its_stream_a_line():
    img = white(200, 300)
    cv2.circle(img, (60, 100), 5, rgb_of("water"), -1, cv2.LINE_8)
    cv2.line(img, (60, 100), (280, 100), rgb_of("water"), 2, cv2.LINE_8)
    found = _find(img)
    springs = _of(found, "Kilde")
    assert len(springs) == 1 and np.allclose(springs[0].xy, [world(X0, Y0, 100, 60)], atol=1.5)
    assert len({f.label for f in _of(found, "Vandløb/grøft")}) == 1


def test_a_wide_stream_has_no_springs():
    img = white(200, 300)
    cv2.line(img, (20, 60), (280, 140), rgb_of("water"), 5, cv2.LINE_8)
    assert _of(_find(img), "Kilde") == []


def test_buildings_drawn_on_a_built_up_area_give_it_no_corners():
    img = white(300, 300)
    cv2.rectangle(img, (50, 50), (249, 249), rgb_of("built_up"), -1)
    for x in range(80, 220, 40):
        cv2.rectangle(img, (x, 120), (x + 15, 140), rgb_of("building"), -1)
    found = _find(img)
    assert sum(len(f.xy) for f in _of(found, "Bebyggelse")) == 4
    assert len(_of(found, "Bygning")) == 4


def test_a_round_area_has_no_false_corners():
    img = white(300, 300)
    cv2.circle(img, (150, 150), 100, rgb_of("wood"), -1, cv2.LINE_8)
    wood = _of(_find(img), "Skov")
    assert sum(len(w.xy) for w in wood) == 0


def test_a_wood_with_a_square_clearing_gives_outer_and_inner_corners_as_one_object():
    img = white(300, 300)
    cv2.rectangle(img, (30, 30), (269, 269), rgb_of("wood"), -1)
    cv2.rectangle(img, (120, 120), (179, 179), (255, 255, 255), -1)
    wood = _of(_find(img), "Skov")
    assert len({w.label for w in wood}) == 1
    assert sum(len(w.xy) for w in wood) == 8


def test_specks_give_nothing():
    img = white(200, 200)
    for k, name in enumerate(["hedge", "water", "contour", "path", "building", "wood", "boundary"]):
        img[20 + 20 * k, 30:32] = rgb_of(name)
    assert _find(img) == []


def test_corners_on_the_window_edge_are_not_kept():
    """A wood running out of the window (the edge of the race area) has no corners on the window's edge."""
    img = white(200, 200)
    cv2.rectangle(img, (100, 0), (199, 199), rgb_of("wood"), -1)
    assert sum(len(w.xy) for w in _of(_find(img), "Skov")) == 0


def test_only_objects_in_the_core_are_kept():
    img = white(200, 200)
    cv2.circle(img, (40, 40), 7, rgb_of("hedge"), -1)
    cv2.circle(img, (150, 150), 7, rgb_of("hedge"), -1)
    found = find_in_window(img, X0, Y0, core=(100, 200, 100, 200)).found
    trees = _of(found, "Trægruppe")
    assert len(trees) == 1 and np.allclose(trees[0].xy, [world(X0, Y0, 150, 150)], atol=1.0)


def test_lines_are_cut_at_the_core_edge():
    img = white(200, 200)
    cv2.line(img, (10, 100), (190, 100), rgb_of("water"), 2)
    found = find_in_window(img, X0, Y0, core=(0, 200, 0, 100)).found
    pts = np.vstack([f.xy for f in _of(found, "Vandløb/grøft")])
    assert pts[:, 0].max() <= X0 + 100 * MPP + 1e-6
    assert _near(pts, (X0 + 100 * MPP, world(X0, Y0, 100, 0)[1]), 1.5)


def test_edge_labels_name_the_objects_crossing_the_core_edge():
    img = white(200, 200)
    cv2.line(img, (10, 100), (190, 100), rgb_of("water"), 2)
    res = find_in_window(img, X0, Y0, core=(0, 200, 0, 100))
    t = objects.TYPE_NAMES.index("Vandløb/grøft")
    label = _of(res.found, "Vandløb/grøft")[0].label
    assert label in set(res.edges[t]["in_right"].tolist())
    assert label in set(res.edges[t]["out_right"].tolist())
    assert set(res.edges[t]["in_left"].tolist()) == {0}          # the stream starts inside the core


# --- real crops from O-Rens (tests/data/crops, read only) -----------------------------------------------------------

@pytest.fixture(scope="module")
def havdrup():
    img = crop("havdrup_native_600")
    x0, y0 = crop_world("havdrup_native_600")
    return find_in_window(img, x0, y0).found


def test_havdrup_tree_groups(havdrup):
    """The crop shows about 25-30 tree discs (counted by eye on the 2x picture in the S3 plan)."""
    assert 18 <= len(_of(havdrup, "Trægruppe")) <= 35


def test_havdrup_has_a_stream_hedges_paths_contours_and_buildings(havdrup):
    for name in ["Vandløb/grøft", "Levende hegn", "Sti", "Højdekurve", "Grænse"]:
        assert _of(havdrup, name), name
    buildings = _of(havdrup, "Bygning")
    assert len(buildings) >= 100
    assert sum(len(b.xy) for b in buildings) >= 4 * 80


def test_havdrup_paths_are_few_objects_not_one_per_dash(havdrup):
    assert len({p.label for p in _of(havdrup, "Sti")}) <= 45      # 72 when dashes are joined at 5 px only


def test_havdrup_spot_heights(havdrup):
    """Havdrup 600 has a spot height (a black dot with "28" beside it, top middle); O-Rens's rule finds it."""
    koter = _of(havdrup, "Kote")
    assert 1 <= len(koter) <= 4
    assert all(k.shape == POINT and len(k.xy) == 1 for k in koter)
    x0, y0 = crop_world("havdrup_native_600")
    assert any(_near(k.xy, world(x0, y0, 53, 381), 4.0) for k in koter)


def test_a_corner_cut_off_at_45_degrees_is_one_corner_but_a_small_building_keeps_its_corners():
    """S7 step 2 (Bilo-Kort c427477): two half turns a few pixels apart are one corner; 90° turns stay apart."""
    square = np.array([[0, 0], [0, 40], [40, 40], [40, 0]], float)
    chamfered = np.array([[0, 0], [0, 37], [3, 40], [40, 40], [40, 0]], float)
    assert len(objects.corners_of(square, eps=0.5)) == 4
    got = objects.corners_of(chamfered, eps=0.5)
    assert len(got) == 4 and any(np.allclose(p, [1.5, 38.5]) for p in got)
    small = np.array([[0, 0], [0, 4], [5, 4], [5, 0]], float)
    assert len(objects.corners_of(small, eps=0.5)) == 4


def test_a_cut_off_corner_across_the_start_of_the_outline_is_one_corner():
    """S7 step 2 security review L1: the outline may start in the middle of a cut-off corner."""
    straddling = np.array([[3, 40], [40, 40], [40, 0], [0, 0], [0, 37]], float)
    got = objects.corners_of(straddling, eps=0.5)
    assert len(got) == 4 and any(np.allclose(p, [1.5, 38.5]) for p in got)
