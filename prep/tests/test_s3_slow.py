"""S3 slow test: the time for one full block of real map (4 x 4 level-0 tiles, the real Havdrup crop repeated)."""
import time

import numpy as np
import pytest

from bilo_observator import objects
from s3_maps import crop, make_package

BLOCKS_100KM = 40 * 40          # 157 x 157 level-0 tiles in blocks of 4 x 4


@pytest.mark.slow
def test_one_block_of_real_map_and_the_estimate_for_100_km(tmp_path):
    tile = crop("havdrup_native_600")
    img = np.tile(tile, (4, 4, 1))[:2048, :2048].copy()
    folder = tmp_path / "pkg"
    make_package(folder, img, 300, 300)
    t = time.perf_counter()
    s = objects.build_objects(folder, block_tiles=4)
    seconds = time.perf_counter() - t
    assert s.complete and s.blocks == 1
    hours = seconds * BLOCKS_100KM / 3600
    size_mb = s.bytes * BLOCKS_100KM / 1e6
    print(f"\none block: {seconds:.1f} s, {s.objects:,} objects, {s.bytes / 1e6:.2f} MB -> 100 x 100 km "
          f"(town-like everywhere): about {hours:.1f} h, {size_mb:,.0f} MB")
    assert seconds < 60
