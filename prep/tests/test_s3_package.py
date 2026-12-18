"""S3: the map objects of a whole race package: blocks, one object number across block edges, resume, manifest."""
import json

import cv2
import numpy as np
import pytest

from bilo_observator import objects
from bilo_observator.objects import ObjectsError, build_objects
from bilo_observator.objindex import CORNERS, read_index
from bilo_observator.package import read_manifest
from s3_maps import MPP, crop, crop_world, make_package, rgb_of, tile_origin, white

COL0, ROW0 = 300, 300          # x 592,000-593,280, y 6,226,720-6,228,000 (inside Denmark)


def _scene():
    """2 x 2 tiles (1024 px): a stream and a building across the tile edges, trees and a wood in the tiles."""
    img = white(1024, 1024)
    cv2.line(img, (40, 300), (1000, 700), rgb_of("water"), 2, cv2.LINE_8)            # crosses col 512 and row 512
    cv2.rectangle(img, (480, 100), (559, 159), rgb_of("building"), -1)                 # across col 512
    cv2.rectangle(img, (200, 470), (259, 549), rgb_of("building"), -1)                 # across row 512
    cv2.circle(img, (100, 100), 7, rgb_of("hedge"), -1, cv2.LINE_8)
    cv2.circle(img, (900, 900), 7, rgb_of("hedge"), -1, cv2.LINE_8)
    cv2.rectangle(img, (600, 800), (700, 980), rgb_of("wood"), -1)
    return img


@pytest.fixture
def pkg(tmp_path):
    folder = tmp_path / "pkg"
    make_package(folder, _scene(), COL0, ROW0)
    return folder


def _objects_by_type(folder):
    idx = read_index(folder / "objects")
    out = {}
    for p in idx.all_parts():
        out.setdefault(idx.types[p.type], []).append(p)
    return idx, out


def test_one_block_package_gives_every_object(pkg):
    s = build_objects(pkg, block_tiles=4)
    assert s.complete and s.blocks == 1
    idx, by = _objects_by_type(pkg)
    assert len(by["Trægruppe"]) == 2
    assert len({p.object for p in by["Vandløb/grøft"]}) == 1
    assert len({p.object for p in by["Bygning"]}) == 2
    assert sum(len(p.xy) for p in by["Bygning"]) == 8
    assert sum(len(p.xy) for p in by["Skov"]) == 4
    assert s.per_type["Bygning"] == 2 and s.per_type["Trægruppe"] == 2 and s.objects == idx.n_objects


def test_objects_crossing_block_edges_keep_one_number_and_no_cut_corners(pkg):
    s = build_objects(pkg, block_tiles=1)                    # 4 blocks of one tile
    assert s.complete and s.blocks == 4
    idx, by = _objects_by_type(pkg)
    assert len({p.object for p in by["Vandløb/grøft"]}) == 1
    assert len({p.object for p in by["Bygning"]}) == 2
    assert sum(len(p.xy) for p in by["Bygning"]) == 8         # no corner where the tile edge cuts a building
    x_edge = tile_origin(COL0 + 1, ROW0)[0]
    corners = np.vstack([p.xy for p in by["Bygning"]])
    assert np.min(np.abs(corners[:, 0] - x_edge)) > 10


def test_block_size_does_not_change_the_objects(pkg, tmp_path):
    other = tmp_path / "other"
    make_package(other, _scene(), COL0, ROW0)
    a = build_objects(pkg, block_tiles=1)
    b = build_objects(other, block_tiles=2)
    assert a.per_type == b.per_type


def test_parts_lie_in_their_cells_and_lines_are_cut_at_cell_edges(pkg):
    build_objects(pkg, block_tiles=1)
    idx = read_index(pkg / "objects")
    for j in range(idx.grid.rows):
        for i in range(idx.grid.cols):
            x0, y0 = idx.grid.cell_sw(i, j)
            for p in idx.cell(i, j):
                assert np.all(p.xy[:, 0] >= x0 - 1e-6) and np.all(p.xy[:, 0] <= x0 + 640 + 1e-6)
                assert np.all(p.xy[:, 1] >= y0 - 1e-6) and np.all(p.xy[:, 1] <= y0 + 640 + 1e-6)
    stream_cells = {(i, j) for j in range(2) for i in range(2)
                    if any(idx.types[p.type] == "Vandløb/grøft" for p in idx.cell(i, j))}
    assert len(stream_cells) >= 3


def test_a_tree_is_found_in_the_cell_of_its_position(pkg):
    build_objects(pkg, block_tiles=1)
    idx = read_index(pkg / "objects")
    x, y = tile_origin(COL0, ROW0)
    x, y = x + 100.5 * MPP, y - 100.5 * MPP                  # the tree at pixel (100, 100)
    i, j = idx.grid.cell_of(x, y)
    trees = [p for p in idx.cell(i, j) if idx.types[p.type] == "Trægruppe"]
    assert len(trees) == 1 and np.allclose(trees[0].xy, [[x, y]], atol=1.0)


def test_the_manifest_gets_an_objects_entry_and_keeps_its_fields(pkg):
    before = read_manifest(pkg)
    s = build_objects(pkg, block_tiles=2)
    m = read_manifest(pkg)
    for k, v in before.items():
        assert m[k] == v
    o = m["objects"]
    assert o["complete"] is True and o["format"] == 1 and o["folder"] == "objects"
    assert o["objects"] == s.objects and o["per_type"] == s.per_type
    assert o["bytes"] == (pkg / "objects" / "objects.bin").stat().st_size
    assert sorted(p.name for p in pkg.iterdir()) == ["manifest.json", "objects", "tiles"]
    assert sorted(p.name for p in (pkg / "objects").iterdir()) == ["index.json", "objects.bin"]


def test_stop_and_resume_give_the_same_index(pkg, tmp_path):
    whole = tmp_path / "whole"
    make_package(whole, _scene(), COL0, ROW0)
    build_objects(whole, block_tiles=1)

    asked = {"n": 0}

    def stop_after_two():
        asked["n"] += 1
        return asked["n"] > 2

    s = build_objects(pkg, block_tiles=1, stop=stop_after_two)
    assert not s.complete and s.done == 2
    assert read_manifest(pkg)["objects"]["complete"] is False
    assert len(list((pkg / "objects" / "work").glob("block_*.npz"))) == 2
    assert not (pkg / "objects" / "objects.bin").exists()
    calls = []
    real = objects.find_in_window
    s2 = build_objects(pkg, block_tiles=1,
                       finder=lambda *a, **k: calls.append(1) or real(*a, **k))
    assert s2.complete and len(calls) == 2                    # the two finished blocks are not done again
    assert (pkg / "objects" / "objects.bin").read_bytes() == (whole / "objects" / "objects.bin").read_bytes()
    assert not (pkg / "objects" / "work").exists()


def test_a_damaged_work_file_is_made_again(pkg):
    build_objects(pkg, block_tiles=1, stop=iter([False, True]).__next__)
    (wf,) = list((pkg / "objects" / "work").glob("block_*.npz"))
    wf.write_bytes(b"not a work file")
    assert build_objects(pkg, block_tiles=1).complete


def test_progress_is_reported(pkg):
    seen = []
    build_objects(pkg, block_tiles=1, progress=seen.append)
    assert seen[-1].done == seen[-1].total == 4


def test_an_incomplete_package_is_refused(tmp_path):
    folder = tmp_path / "pkg"
    make_package(folder, _scene(), COL0, ROW0, complete=False)
    with pytest.raises(ObjectsError, match="not complete"):
        build_objects(folder)
    assert not (folder / "objects").exists()


def test_a_package_without_level_0_is_refused(pkg):
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m["levels"] = [3, 4, 5]
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(ObjectsError, match="level 0"):
        build_objects(pkg)


@pytest.mark.parametrize("damage", ["missing", "not_png", "wrong_size"])
def test_a_missing_or_damaged_tile_gives_a_readable_error(pkg, damage):
    from PIL import Image
    tile = pkg / "tiles" / f"kort25_L0_{COL0 + 1}_{ROW0}.png"
    if damage == "missing":
        tile.unlink()
    elif damage == "not_png":
        tile.write_bytes(b"GIF89a....")
    else:
        Image.new("RGB", (100, 100), "white").save(tile)
    with pytest.raises(ObjectsError, match=f"kort25_L0_{COL0 + 1}_{ROW0}.png"):
        build_objects(pkg, block_tiles=1)


def test_nothing_is_written_outside_the_objects_folder_and_the_manifest(pkg):
    before = {p: p.stat().st_mtime_ns for p in (pkg / "tiles").iterdir()}
    build_objects(pkg, block_tiles=1)
    assert {p: p.stat().st_mtime_ns for p in (pkg / "tiles").iterdir()} == before
    assert sorted(p.name for p in pkg.iterdir()) == ["manifest.json", "objects", "tiles"]


def test_work_files_hold_no_pickled_objects(pkg):
    build_objects(pkg, block_tiles=1, stop=iter([False, True]).__next__)
    (wf,) = list((pkg / "objects" / "work").glob("block_*.npz"))
    with np.load(wf, allow_pickle=False) as z:          # would fail on an object array
        for k in z.files:
            assert z[k].dtype != object


def test_the_havdrup_crop_as_a_package(tmp_path):
    """The real crop placed on the tile grid at its true position; the package finds what the window finds."""
    img = crop("havdrup_native_600")
    x0, y0 = crop_world("havdrup_native_600")
    gx, gy = (x0 - 400_000) / MPP, (6_420_000 - y0) / MPP
    col0, row0 = int(gx // 512), int(gy // 512)
    ox, oy = int(round(gx - col0 * 512)), int(round(gy - row0 * 512))
    canvas = white(2 * 512 if oy + 600 <= 1024 else 3 * 512, 2 * 512 if ox + 600 <= 1024 else 3 * 512)
    canvas[oy:oy + 600, ox:ox + 600] = img
    folder = tmp_path / "havdrup"
    make_package(folder, canvas, col0, row0)
    s = build_objects(folder, block_tiles=1)
    alone = objects.find_in_window(img, x0, y0).found
    trees = sum(1 for f in alone if objects.TYPE_NAMES[f.type] == "Trægruppe")
    assert abs(s.per_type["Trægruppe"] - trees) <= 2
    assert s.per_type["Bygning"] >= 100
    idx = read_index(folder / "objects")
    assert all(p.shape == CORNERS for p in idx.all_parts() if idx.types[p.type] == "Bygning")


def test_the_check_image_draws_the_objects_over_the_tiles(pkg):
    from bilo_observator.objimage import PALETTE, ImageError, objects_image
    build_objects(pkg, block_tiles=1)
    img = objects_image(pkg, 0, 0, 2, 2, scale=1)
    assert img.shape[1] == 1024 and img.shape[0] > 1024 and img.dtype == np.uint8
    tree = PALETTE[objects.TYPE_NAMES.index("Trægruppe")]
    assert np.any(np.all(img[:1024, :1024] == tree, axis=2))
    with pytest.raises(ImageError):
        objects_image(pkg, 5, 5, 2, 2)
    with pytest.raises(ImageError):
        objects_image(pkg, 0, 0, 2, 2, scale=20)


# --- security review findings (T1, T2, T9) --------------------------------------------------------------------------

def test_a_tree_in_a_padded_block_is_at_its_true_position(pkg):
    """T9: the tree at pixel (900, 900) lies in block (1, 1), whose window starts WINDOW_PAD px before its core."""
    build_objects(pkg, block_tiles=1)
    idx = read_index(pkg / "objects")
    x, y = tile_origin(COL0, ROW0)
    x, y = x + 900.5 * MPP, y - 900.5 * MPP
    assert idx.grid.cell_of(x, y) == (1, 1)
    trees = [p for p in idx.cell(1, 1) if idx.types[p.type] == "Trægruppe"]
    assert len(trees) == 1 and np.allclose(trees[0].xy, [[x, y]], atol=1.0)


def _one_work_file(pkg):
    build_objects(pkg, block_tiles=1, stop=iter([False, True]).__next__)
    (wf,) = list((pkg / "objects" / "work").glob("block_*.npz"))
    with np.load(wf, allow_pickle=False) as z:
        return wf, {k: z[k] for k in z.files}


@pytest.mark.parametrize("change", ["label_too_big", "label_zero", "huge_label_count", "edge_too_big", "bad_key",
                                    "cell_outside", "params"])
def test_a_work_file_with_bad_values_is_made_again(pkg, change):
    wf, d = _one_work_file(pkg)
    if change == "label_too_big":
        d["p_label"] = d["p_label"] + 10 ** 6
    elif change == "label_zero":
        d["p_label"] = d["p_label"] * 0
    elif change == "huge_label_count":
        d["meta"] = d["meta"].copy()
        d["meta"][1] = 10 ** 12
    elif change == "edge_too_big":
        k = next(k for k in d if k.endswith("_in_top"))
        d[k] = d[k] + 10 ** 6
    elif change == "bad_key":
        d["eab_in_top"] = np.zeros(3, np.int32)
    elif change == "cell_outside":
        d["p_cell"] = d["p_cell"] + 5
    else:
        d["params"] = d["params"] ^ 1
    with open(wf, "wb") as f:
        np.savez_compressed(f, **d)
    calls = []
    real = objects.find_in_window
    s = build_objects(pkg, block_tiles=1, finder=lambda *a, **k: calls.append(1) or real(*a, **k))
    assert s.complete and len(calls) == 4                     # the bad block was made again


def test_leftover_temp_files_of_a_killed_run_are_removed(pkg):
    (pkg / "objects" / "work").mkdir(parents=True)
    left = [pkg / "objects" / ".objects.parts.abc.tmp", pkg / "objects" / ".objects.bin.x1.tmp",
            pkg / "objects" / "work" / ".block_0_0.npz.zz.tmp"]
    for p in left:
        p.write_bytes(b"x")
    keep = pkg / "objects" / "notes.txt"
    keep.write_text("mine", encoding="utf-8")
    build_objects(pkg, block_tiles=1)
    assert not any(p.exists() for p in left)
    assert keep.exists()                                     # only our own temp names are touched


@pytest.mark.parametrize("field,value", [("levels", 5), ("objects", "x"), ("objects", {"seconds": "abc"})])
def test_bad_manifest_fields_give_a_readable_error_or_are_ignored(pkg, field, value):
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
    m[field] = value
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    if field == "levels":
        with pytest.raises(ObjectsError):
            build_objects(pkg, block_tiles=1)
    else:
        assert build_objects(pkg, block_tiles=1).complete


def test_an_oversized_tile_file_is_refused(pkg):
    from orens.fetch.tiles import TILE_FILE_MAX_BYTES
    tile = pkg / "tiles" / f"kort25_L0_{COL0}_{ROW0}.png"
    with open(tile, "ab") as f:
        f.write(b"\0" * (TILE_FILE_MAX_BYTES + 1))
    with pytest.raises(ObjectsError, match="larger"):
        build_objects(pkg, block_tiles=1)
