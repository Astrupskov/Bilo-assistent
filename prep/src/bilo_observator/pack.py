"""One file for the iPad (S4): a complete race package written as `<package>.bilo`, a plain uncompressed tar.

A full package is about 33,000 tile files; the iPad imports one file far more reliably than a folder (S4 plan).
PNG tiles are already compressed, so the tar is not. 7-Zip on the PC can open it.

Only fixed names go in (threat model T2), in this order, so the iPad finds the manifest first and the coarse levels
early:
    manifest.json
    intersections/intersections.json      (S2, when the manifest has "intersections")
    roads/roads.bin                        (S8, when the manifest has "roads")
    objects/index.json, objects/objects.bin  (S3, when the manifest's "objects" entry is complete)
    tiles/kort25_L<level>_<col>_<row>.png  coarse levels first
    checksums.json                         (S5) a SHA-256 for every 8 MiB piece of the file before this member
Everything else in the folder (S2's road work folder, temp files, the user's own files) stays on the PC.

Every member is a regular file with mode 0644, owner 0 and time 0, so the same package always gives the same bytes.
The size is computed and checked before anything is written; the file is written through a temporary file next to
it and replaces an older `.bilo` only on success.
"""
import hashlib
import io
import json
import re
import tarfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from orens.fetch.tiles import TILE_PX
from orens.fetch.wms import tile_max_bytes
from orens.geo import replaced_on_success

from . import package, tilegrid

SUFFIX = ".bilo"
MAX_BYTES = 8 * 2 ** 30      # ASSUMPTION - confirm: 8 GiB; the iPad checks the same limit when importing
BLOCK = 512
RECORD = 20 * BLOCK          # tarfile pads the end of the file to whole records

# The same limits as the iPad's import (ipad/pkglib.js LIMITS), so a package `pack` accepts is never refused there.
TILE_MAX_BYTES = tile_max_bytes(TILE_PX, TILE_PX)
PART_MAX_BYTES = {"manifest.json": package.MANIFEST_MAX_BYTES, "intersections/intersections.json": 64 * 2 ** 20,
                  "objects/index.json": 2 ** 20, "objects/objects.bin": 500 * 2 ** 20,
                  "roads/roads.bin": 200 * 2 ** 20}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# S5: the iPad copies the file in 8 MiB steps and checks each step against these (S4 security review: a bit flip in
# transfer would give wrong angles). 8 GiB / 8 MiB = 1,024 pieces, about 70 KB of JSON.
CHECKSUMS = "checksums.json"
PIECE_BYTES = 8 * 2 ** 20
PART_MAX_BYTES[CHECKSUMS] = 2 ** 20

TILE_NAME = re.compile(r"kort25_L([0-5])_(\d{1,6})_(\d{1,6})\.png")
INTERSECTIONS = "intersections/intersections.json"
ROADS = "roads/roads.bin"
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


def _regular(path):
    """A regular file that is not a link (a link could pull any file of the PC into the package, T2)."""
    return path.is_file() and not path.is_symlink()


def _check_tile(path, size):
    """A tile must be a 512 x 512 PNG under O-Rens's size cap, as S1 stored it (T1): read from its first 24 bytes,
    so a picture that would unpack to something huge never reaches the iPad."""
    if not 0 < size <= TILE_MAX_BYTES:
        raise PackError(f"the tile {path.name} has {size:,} bytes (at most {TILE_MAX_BYTES:,}); run `fetch` again")
    with open(path, "rb") as f:
        head = f.read(24)
    if (len(head) < 24 or head[:8] != PNG_SIGNATURE or head[12:16] != b"IHDR"
            or int.from_bytes(head[16:20], "big") != TILE_PX or int.from_bytes(head[20:24], "big") != TILE_PX):
        raise PackError(f"the tile {path.name} is not a {TILE_PX} x {TILE_PX} PNG; run `fetch` again")


def _tile_order(name):
    m = TILE_NAME.fullmatch(name)
    level, col, row = (int(g) for g in m.groups())
    return (-level, row, col)


def _members(folder, manifest):
    """(names in tar order, tile count, skipped count, left-out parts)."""
    names = [package.MANIFEST]
    left_out = []
    if isinstance(manifest.get("intersections"), dict) and _regular(folder / INTERSECTIONS):
        names.append(INTERSECTIONS)
    if isinstance(manifest.get("roads"), dict) and _regular(folder / ROADS):
        names.append(ROADS)
    objects = manifest.get("objects")
    if isinstance(objects, dict):
        if objects.get("complete") is True and all(_regular(folder / n) for n in OBJECTS):
            names.extend(OBJECTS)
        else:
            left_out.append("objects")
    tiles, skipped = [], 0
    tile_dir = folder / package.TILES
    if tile_dir.is_dir():
        for p in tile_dir.iterdir():
            if _regular(p) and TILE_NAME.fullmatch(p.name):
                tiles.append(p.name)
            else:
                skipped += 1
    tiles.sort(key=_tile_order)
    names.extend(f"{package.TILES}/{n}" for n in tiles)
    return names, len(tiles), skipped, left_out


def _tar_size(sizes):
    body = sum(BLOCK + -(-s // BLOCK) * BLOCK for s in sizes) + 2 * BLOCK
    return -(-body // RECORD) * RECORD


def _checksums_json(covered, pieces):
    doc = {"format": 1, "algorithm": "SHA-256", "piece_bytes": PIECE_BYTES, "covered_bytes": covered,
           "pieces": pieces}
    return json.dumps(doc, separators=(",", ":")).encode("ascii")


def _checksums_size(covered):
    return len(_checksums_json(covered, ["0" * 64] * -(-covered // PIECE_BYTES)))


def _piece_hashes(path, covered):
    out = []
    with open(path, "rb") as f:
        for at in range(0, covered, PIECE_BYTES):
            out.append(hashlib.sha256(f.read(min(PIECE_BYTES, covered - at))).hexdigest())
    return out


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
    if not _regular(folder / package.MANIFEST):
        raise PackError(f"the manifest of {folder} is a link, not a file")
    names, tiles, skipped, left_out = _members(folder, manifest)
    counts = manifest.get("tiles")
    expected = counts.get("total") if isinstance(counts, dict) else None
    if isinstance(expected, bool) or not isinstance(expected, int) or expected < 1:
        raise PackError(f"the manifest of {folder} has no tile count; run `fetch` again")
    if expected > tilegrid.MAX_TILES:
        raise PackError(f"the race package {folder} has {expected:,} tiles; at most {tilegrid.MAX_TILES:,}")
    if tiles != expected:
        raise PackError(f"the race package {folder} has {tiles:,} tiles, but its manifest says {expected}; "
                        "run `fetch` again")
    sizes = [(folder / n).stat().st_size for n in names]
    for name, size in zip(names, sizes):
        if name.startswith(package.TILES + "/"):
            _check_tile(folder / name, size)
        elif size > PART_MAX_BYTES[name]:
            raise PackError(f"{name} in {folder} has {size:,} bytes, more than the iPad app takes "
                            f"({PART_MAX_BYTES[name]:,})")
    covered = sum(BLOCK + -(-n // BLOCK) * BLOCK for n in sizes)
    total = _tar_size(sizes + [_checksums_size(covered)])
    if total > MAX_BYTES:
        raise PackError(f"the packed file would be {total / 1e9:,.2f} GB, larger than {MAX_BYTES / 1e9:,.2f} GB "
                        "(the most the iPad app takes); choose a smaller area or fewer levels")
    out = folder.parent / (folder.name + SUFFIX)
    with replaced_on_success(out) as tmp:
        with tarfile.open(tmp, "w", format=tarfile.USTAR_FORMAT) as tar:
            for name, size in zip(names, sizes):
                _write_member(tar, folder, name, size)
            tar.fileobj.flush()
            if tar.offset != covered:
                raise PackError("the packed file did not get the expected layout")
            body = _checksums_json(covered, _piece_hashes(tmp, covered))
            info = tarfile.TarInfo(CHECKSUMS)
            info.size, info.mode, info.mtime = len(body), 0o644, 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tar.addfile(info, io.BytesIO(body))
    return Summary(out, tiles, out.stat().st_size, clock() - start, skipped, left_out)
