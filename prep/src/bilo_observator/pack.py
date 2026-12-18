"""One file for the iPad (S4): a complete race package written as `<package>.bilo`, a plain uncompressed tar.

A full package is about 33,000 tile files; the iPad imports one file far more reliably than a folder (S4 plan).
PNG tiles are already compressed, so the tar is not. 7-Zip on the PC can open it.

Only fixed names go in (threat model T2), in this order, so the iPad finds the manifest first and the coarse levels
early:
    manifest.json
    intersections/intersections.json      (S2, when the manifest has "intersections")
    objects/index.json, objects/objects.bin  (S3, when the manifest's "objects" entry is complete)
    tiles/kort25_L<level>_<col>_<row>.png  coarse levels first
Everything else in the folder (S2's road work folder, temp files, the user's own files) stays on the PC.

Every member is a regular file with mode 0644, owner 0 and time 0, so the same package always gives the same bytes.
The size is computed and checked before anything is written; the file is written through a temporary file next to
it and replaces an older `.bilo` only on success.
"""
import re
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from orens.geo import replaced_on_success

from . import package

SUFFIX = ".bilo"
MAX_BYTES = 8 * 2 ** 30      # ASSUMPTION - confirm: 8 GiB; the iPad checks the same limit when importing
BLOCK = 512
RECORD = 20 * BLOCK          # tarfile pads the end of the file to whole records

TILE_NAME = re.compile(r"kort25_L([0-5])_(\d{1,6})_(\d{1,6})\.png")
INTERSECTIONS = "intersections/intersections.json"
OBJECTS = ("objects/index.json", "objects/objects.bin")


class PackError(ValueError):
    """The package cannot be packed; the message says why."""


@dataclass(frozen=True)
class Summary:
    path: Path
    tiles: int
    bytes: int
    seconds: float
    skipped: int = 0                              # files in tiles/ that are not tiles of the grid
    left_out: list = field(default_factory=list)  # parts present but not finished ("objects")


def _tile_order(name):
    m = TILE_NAME.fullmatch(name)
    level, col, row = (int(g) for g in m.groups())
    return (-level, row, col)


def _members(folder, manifest):
    """(names in tar order, tile count, skipped count, left-out parts)."""
    names = [package.MANIFEST]
    left_out = []
    if isinstance(manifest.get("intersections"), dict) and (folder / INTERSECTIONS).is_file():
        names.append(INTERSECTIONS)
    objects = manifest.get("objects")
    if isinstance(objects, dict):
        if objects.get("complete") is True and all((folder / n).is_file() for n in OBJECTS):
            names.extend(OBJECTS)
        else:
            left_out.append("objects")
    tiles, skipped = [], 0
    tile_dir = folder / package.TILES
    if tile_dir.is_dir():
        for p in tile_dir.iterdir():
            if p.is_file() and TILE_NAME.fullmatch(p.name):
                tiles.append(p.name)
            else:
                skipped += 1
    tiles.sort(key=_tile_order)
    names.extend(f"{package.TILES}/{n}" for n in tiles)
    return names, len(tiles), skipped, left_out


def _tar_size(sizes):
    body = sum(BLOCK + -(-s // BLOCK) * BLOCK for s in sizes) + 2 * BLOCK
    return -(-body // RECORD) * RECORD


def _write_member(tar, folder, name, size):
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = size, 0o644, 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    with open(folder / name, "rb") as f:
        tar.addfile(info, f)


def pack_package(folder, *, clock=time.monotonic):
    """Write `<folder>.bilo` next to the package folder; returns a Summary. PackError if the package is not complete,
    misses tiles or would be larger than MAX_BYTES; OSError if writing fails (no file is left behind then)."""
    start = clock()
    folder = Path(folder)
    try:
        manifest = package.read_manifest(folder)
    except package.PackageError as e:
        raise PackError(str(e)) from None
    if manifest.get("complete") is not True:
        raise PackError(f"the race package {folder} is not complete; run `fetch` again until it finishes")
    names, tiles, skipped, left_out = _members(folder, manifest)
    expected = (manifest.get("tiles") or {}).get("total")
    if tiles != expected:
        raise PackError(f"the race package {folder} has {tiles:,} tiles, but its manifest says {expected}; "
                        "run `fetch` again")
    sizes = [(folder / n).stat().st_size for n in names]
    total = _tar_size(sizes)
    if total > MAX_BYTES:
        raise PackError(f"the packed file would be {total / 1e9:,.2f} GB, larger than {MAX_BYTES / 1e9:,.2f} GB "
                        "(the most the iPad app takes); choose a smaller area or fewer levels")
    out = folder.parent / (folder.name + SUFFIX)
    with replaced_on_success(out) as tmp:
        with tarfile.open(tmp, "w", format=tarfile.USTAR_FORMAT) as tar:
            for name, size in zip(names, sizes):
                _write_member(tar, folder, name, size)
    return Summary(out, tiles, out.stat().st_size, clock() - start, skipped, left_out)
