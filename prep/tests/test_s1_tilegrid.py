"""S1: the tiles of a race area, per Kort25 level, on O-Rens's tile grid."""
import math

import pytest

from bilo_observator import tilegrid
from bilo_observator.tilegrid import AreaError, checked_area, parse_levels, plan_tiles, tiles_in

CENTRE = (575_000.0, 6_225_000.0)          # central Jutland, well inside Denmark
EXPECTED_100KM = {0: 24_649, 1: 6_241, 2: 1_600, 3: 400, 4: 100, 5: 25}


def _area(size_km, centre=CENTRE):
    return tilegrid.bbox_from_centre(*centre, size_km)


def test_counts_per_level_for_a_100_km_area():
    plan = plan_tiles(_area(100), range(6))
    assert {k: len(v) for k, v in plan.items()} == EXPECTED_100KM
    assert sum(len(v) for v in plan.values()) == 33_015


@pytest.mark.parametrize("level", range(6))
def test_every_corner_and_the_centre_of_the_area_is_covered(level):
    bbox = _area(100)
    tiles = tiles_in(bbox, level)
    minx, miny, maxx, maxy = bbox
    eps = 0.01
    for x, y in [(minx + eps, miny + eps), (minx + eps, maxy - eps), (maxx - eps, miny + eps),
                 (maxx - eps, maxy - eps), CENTRE]:
        assert any(t.bbox[0] <= x < t.bbox[2] and t.bbox[1] <= y < t.bbox[3] for t in tiles), (level, x, y)


@pytest.mark.parametrize("level", range(6))
def test_no_tile_lies_wholly_outside_the_area(level):
    minx, miny, maxx, maxy = bbox = _area(100)
    for t in tiles_in(bbox, level):
        assert t.bbox[0] < maxx and t.bbox[2] > minx and t.bbox[1] < maxy and t.bbox[3] > miny


@pytest.mark.parametrize("level", range(6))
def test_same_tiles_as_orens_tiles_for_on_a_small_area(level):
    from orens.fetch import tiles_for
    bbox = _area(3)
    assert sorted(tiles_in(bbox, level)) == sorted(tiles_for(bbox, "kort25", level))


def test_tiles_are_unique_kort25_keys_in_row_order():
    tiles = tiles_in(_area(5), 0)
    assert len(set(tiles)) == len(tiles)
    assert all(t.series == "kort25" and t.level == 0 for t in tiles)
    assert tiles == sorted(tiles, key=lambda t: (t.row, t.col))


@pytest.mark.parametrize("bbox", [
    (math.nan, 6_200_000, 600_000, 6_210_000),
    (500_000, 6_200_000, math.inf, 6_210_000),
    ("500000", 6_200_000, 510_000, 6_210_000),
    (True, 6_200_000, 510_000, 6_210_000),
    (510_000, 6_200_000, 500_000, 6_210_000),            # min > max
    (500_000, 6_200_000, 500_000, 6_210_000),            # empty
    (100_000, 6_200_000, 110_000, 6_210_000),            # west of Denmark
    (500_000, 7_000_000, 510_000, 7_010_000),            # north of Denmark
])
def test_bad_areas_are_refused(bbox):
    with pytest.raises(AreaError):
        checked_area(bbox)


def test_an_area_over_100_km_on_a_side_is_refused():
    checked_area(_area(100))
    minx, miny, maxx, maxy = _area(100)
    with pytest.raises(AreaError, match="100 km"):
        checked_area((minx, miny, maxx + 1, maxy))


def test_too_many_tiles_are_refused_before_any_list_is_made(monkeypatch):
    monkeypatch.setattr(tilegrid, "MAX_TILES", 1000)
    with pytest.raises(AreaError, match="tiles"):
        plan_tiles(_area(20), range(6))


@pytest.mark.parametrize("text, levels", [("0-5", [0, 1, 2, 3, 4, 5]), ("5", [5]), ("0,2,5", [0, 2, 5]),
                                          ("3-5", [3, 4, 5]), ("5,0", [0, 5])])
def test_levels_are_parsed(text, levels):
    assert parse_levels(text) == levels


@pytest.mark.parametrize("text", ["", "6", "-1", "0-6", "a", "5-3", "1,,2", "0-5-6"])
def test_bad_levels_are_refused(text):
    with pytest.raises(AreaError):
        parse_levels(text)


def test_centre_and_size_give_a_square_area():
    assert tilegrid.bbox_from_centre(500_000, 6_200_000, 10) == (495_000, 6_195_000, 505_000, 6_205_000)
    with pytest.raises(AreaError):
        tilegrid.bbox_from_centre(500_000, 6_200_000, 0)
