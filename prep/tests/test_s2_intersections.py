"""S2: intersections from road centre lines (pure geometry in EPSG:25832 metres; hand-computed cases, T9)."""
import json

import numpy as np
import pytest

from bilo_observator import intersections as ix
from bilo_observator.package import PackageError
from bilo_observator.roads import Road

X0, Y0 = 575_000.0, 6_225_000.0
AREA = (X0 - 1000, Y0 - 1000, X0 + 1000, Y0 + 1000)


def rd(*pts, cls="Vej/Lille vej", status="Gældende", z=10.0):
    """A road through pts given relative to (X0, Y0); a third value is that point's height."""
    xy = np.array([[X0 + p[0], Y0 + p[1]] for p in pts], float)
    zs = np.array([p[2] if len(p) > 2 else z for p in pts], float) if z is not None else None
    return Road(cls, xy, zs, status)


def found(roads, area=AREA):
    return sorted((round(p.x - X0, 1), round(p.y - Y0, 1), p.arms) for p in ix.find(roads, area))


def test_a_plain_crossing_of_four_split_roads_is_one_intersection_with_four_arms():
    roads = [rd((0, 0), (100, 0)), rd((0, 0), (-100, 0)), rd((0, 0), (0, 100)), rd((0, 0), (0, -100))]
    assert found(roads) == [(0.0, 0.0, 4)]


def test_a_split_t_junction_has_three_arms():
    roads = [rd((-100, 0), (0, 0)), rd((0, 0), (100, 0)), rd((0, 0), (0, 80))]
    assert found(roads) == [(0.0, 0.0, 3)]


def test_a_t_junction_on_an_inner_vertex_of_an_unsplit_road_has_three_arms():
    roads = [rd((-100, 0), (0, 0), (100, 0)), rd((0, 0), (0, 80))]
    assert found(roads) == [(0.0, 0.0, 3)]


def test_two_unsplit_roads_sharing_an_inner_vertex_cross_with_four_arms():
    roads = [rd((-100, 0), (0, 0), (100, 0)), rd((0, -100), (0, 0), (0, 100))]
    assert found(roads) == [(0.0, 0.0, 4)]


def test_a_bend_a_road_split_in_two_and_a_dead_end_are_not_intersections():
    roads = [rd((0, 0), (50, 0), (50, 50)),                  # a bend (inner vertex of one road only)
             rd((50, 50), (50, 200)),                         # the road goes on, split here: 2 roads
             rd((300, 300), (400, 300))]                      # a lone dead end
    assert found(roads) == []


def test_ends_closer_than_a_tenth_of_a_metre_are_one_point():
    roads = [rd((0, 0), (100, 0)), rd((0.03, 0.02), (-100, 0)), rd((-0.02, 0.04), (0, 100))]
    assert found(roads) == [(0.0, 0.0, 3)]


def test_a_bridge_sharing_a_vertex_with_the_road_below_is_not_an_intersection():
    below = rd((-100, 0, 10), (0, 0, 10), (100, 0, 10))
    bridge = [rd((0, -100, 16), (0, 0, 16)), rd((0, 0, 16), (0, 100, 16))]
    assert found([below, *bridge]) == []


def test_a_height_difference_under_two_metres_still_joins():
    roads = [rd((-100, 0, 10), (0, 0, 10)), rd((0, 0, 10), (100, 0, 10)), rd((0, 0, 11.5), (0, 100, 11.5))]
    assert found(roads) == [(0.0, 0.0, 3)]


def test_unknown_heights_join_the_road_at_ground_level():
    roads = [rd((-100, 0), (0, 0), z=None), rd((0, 0), (100, 0), z=None), rd((0, 0, -999), (0, 100, -999))]
    assert found(roads) == [(0.0, 0.0, 3)]


def test_a_roundabout_gives_one_intersection_per_junction_point():
    # a square "roundabout" of 4 arcs with corners at (+-15, +-15) and a road leaving at each corner
    c = [(15, 15), (-15, 15), (-15, -15), (15, -15)]
    arcs = [rd(c[i], c[(i + 1) % 4]) for i in range(4)]
    arms = [rd(p, (p[0] * 5, p[1] * 5)) for p in c]
    assert found(arcs + arms) == sorted((float(x), float(y), 3) for x, y in c)


def test_two_side_roads_fifteen_metres_apart_are_two_intersections():
    roads = [rd((-100, 0), (0, 0)), rd((0, 0), (15, 0)), rd((15, 0), (100, 0)),
             rd((0, 0), (0, 80)), rd((15, 0), (15, -80))]
    assert found(roads) == [(0.0, 0.0, 3), (15.0, 0.0, 3)]


def test_paths_and_roads_not_built_yet_are_left_out():
    roads = [rd((-100, 0), (0, 0)), rd((0, 0), (100, 0)),
             rd((0, 0), (0, 80), cls="Sti/Gangsti"),
             rd((0, 0), (0, -80), status="Under anlæg"),
             rd((0, 0), (80, 80), status="Projekt godkendt")]
    assert found(roads) == []
    assert ix.kept(rd((0, 0), (1, 1), cls="Vej/Adgangsvej"))
    assert not ix.kept(rd((0, 0), (1, 1), cls="Sti/Cykelsti langs vej"))


def test_only_intersections_inside_the_area_are_kept_even_when_their_roads_leave_it():
    inside = [rd((990, 0), (1100, 0)), rd((990, 0), (900, 0)), rd((990, 0), (990, 100))]           # 10 m inside
    outside = [rd((1010, 50), (1100, 50)), rd((1010, 50), (900, 50)), rd((1010, 50), (1010, 150))]  # 10 m outside
    assert found(inside + outside) == [(990.0, 0.0, 3)]


def test_no_roads_give_no_intersections():
    assert ix.find([], AREA) == []


def test_class_counts_count_every_road_line_by_class():
    roads = [rd((0, 0), (1, 0)), rd((0, 0), (1, 0)), rd((0, 0), (0, 1), cls="Sti/Gangsti")]
    assert ix.class_counts(roads) == {"Vej/Lille vej": 2, "Sti/Gangsti": 1}


# --- the file in the race package and the manifest key ---

def _package(tmp_path, extra=None):
    folder = tmp_path / "pkg"
    folder.mkdir()
    m = {"format": 1, "complete": True, "crs": "EPSG:25832", "area": list(AREA), "levels": [5],
         "tiles": {"total": 1}, "orens_commit": "abc"}
    m.update(extra or {})
    (folder / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return folder


def test_the_intersections_file_holds_every_point_sorted_north_to_south_and_the_manifest_gets_its_key(tmp_path):
    folder = _package(tmp_path, {"objects": {"file": "objects/index.json"}})
    points = [ix.Intersection(X0 + 1.04, Y0 - 5.0, 3), ix.Intersection(X0 - 2.0, Y0 + 7.26, 4)]
    path = ix.write_intersections(folder, AREA, points, {"Vej/Lille vej": 9}, fetch_seconds=12.3)
    assert path == folder / "intersections" / "intersections.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["format"] == 1 and doc["crs"] == "EPSG:25832" and doc["area"] == list(AREA)
    assert doc["count"] == 2
    assert doc["points"] == [[X0 - 2.0, Y0 + 7.3, 4], [X0 + 1.0, Y0 - 5.0, 3]]
    assert doc["rules"]["min_arms"] == 3 and doc["rules"]["dz_min_m"] == 2.0
    assert doc["rules"]["classes"] == "Vej/* except status Projekt godkendt, Under anlæg"
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert m["intersections"]["file"] == "intersections/intersections.json"
    assert m["intersections"]["count"] == 2
    assert m["intersections"]["roads_per_class"] == {"Vej/Lille vej": 9}
    assert m["intersections"]["fetch_seconds"] == 12.3
    assert "GeoDanmark" in m["intersections"]["source"]
    for k in ("format", "complete", "crs", "area", "levels", "tiles", "orens_commit", "objects"):
        assert k in m                                              # S1's fields and S3's key are kept
    assert sorted(p.name for p in folder.iterdir()) == ["intersections", "manifest.json"]
    assert sorted(p.name for p in (folder / "intersections").iterdir()) == ["intersections.json"]


def test_writing_again_replaces_the_file_and_the_key(tmp_path):
    folder = _package(tmp_path)
    ix.write_intersections(folder, AREA, [ix.Intersection(X0, Y0, 3)], {}, fetch_seconds=1)
    ix.write_intersections(folder, AREA, [], {}, fetch_seconds=2)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert m["intersections"]["count"] == 0
    assert json.loads((folder / "intersections" / "intersections.json").read_text())["points"] == []


def test_a_folder_without_a_race_package_manifest_is_refused(tmp_path):
    with pytest.raises(PackageError):
        ix.write_intersections(tmp_path, AREA, [], {}, fetch_seconds=0)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.slow
def test_a_road_net_the_size_of_a_100_km_area_takes_seconds_not_minutes():
    import time
    n, step, rs = 450, 200.0, []
    for i in range(n):
        for j in range(n):
            rs.append(rd((i * step, j * step), (i * step + 50, j * step + 1), ((i + 1) * step, j * step)))
            rs.append(rd((i * step, j * step), (i * step + 1, j * step + 70), (i * step, (j + 1) * step), z=None))
    t = time.monotonic()
    pts = ix.find(rs, (X0 - 1, Y0 - 1, X0 + n * step + 1, Y0 + n * step + 1))
    assert time.monotonic() - t < 30
    assert len(pts) == (n - 1) * (n - 1) * 1 + 2 * (n - 1)        # every inner grid point: 4 arms; the edges: 3


def test_ends_a_few_centimetres_apart_across_a_cell_edge_are_one_point():
    # 0.04 and 0.06 m round to different 0.1 m cells; they are neighbours, so one point
    roads = [rd((0.04, 0.04), (100, 0)), rd((0.06, 0.04), (-100, 0)), rd((0.05, 0.06), (0, 100)),
             rd((0.051, 0.039), (0, -100))]
    (p,) = ix.find(roads, AREA)
    assert p.arms == 4 and abs(p.x - X0 - 0.05) < 0.01


def test_junctions_half_a_metre_apart_stay_apart():
    roads = [rd((0, 0), (-100, 0)), rd((0, 0), (0, 100)), rd((0, 0), (0.5, 0)),
             rd((0.5, 0), (100, 0)), rd((0.5, 0), (0.5, -100))]
    assert found(roads) == [(0.0, 0.0, 3), (0.5, 0.0, 3)]


def test_a_bridge_with_heights_over_a_road_without_them_counts_as_an_intersection_assumption():
    # ASSUMPTION - confirm (intersections.py rule 2): unknown heights join the lowest known level
    below = rd((-100, 0), (0, 0), (100, 0), z=None)
    bridge = [rd((0, -100, 16), (0, 0, 16)), rd((0, 0, 16), (0, 100, 16))]
    assert found([below, *bridge]) == [(0.0, 0.0, 4)]
