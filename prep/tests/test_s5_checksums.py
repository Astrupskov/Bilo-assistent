"""S5: `pack` ends the `.bilo` file with `checksums.json`, a SHA-256 for every 8 MiB piece of the file before it,
so the iPad can find a changed byte (tiles, objects, intersections) while it copies the file (S4 security review)."""
import hashlib
import json
import tarfile

import pytest

from bilo_observator import pack
from s3_maps import make_package, white


@pytest.fixture
def pkg(tmp_path):
    folder = tmp_path / "packages" / "trial"
    make_package(folder, white(1024, 1024), 300, 300)
    return folder


def _checksums(path):
    with tarfile.open(path) as t:
        members = t.getmembers()
        last = members[-1]
        assert last.name == pack.CHECKSUMS
        return json.loads(t.extractfile(last).read()), last.offset


def test_checksums_come_last_and_cover_every_byte_before_them(pkg):
    s = pack.pack_package(pkg)
    doc, header_at = _checksums(s.path)
    assert doc["format"] == 1 and doc["algorithm"] == "SHA-256"
    assert doc["piece_bytes"] == pack.PIECE_BYTES == 8 * 2 ** 20
    assert doc["covered_bytes"] == header_at
    data = s.path.read_bytes()[:header_at]
    want = [hashlib.sha256(data[i:i + pack.PIECE_BYTES]).hexdigest() for i in range(0, len(data), pack.PIECE_BYTES)]
    assert doc["pieces"] == want


def test_several_pieces_with_a_small_piece_size(pkg, monkeypatch):
    monkeypatch.setattr(pack, "PIECE_BYTES", 4096)
    s = pack.pack_package(pkg)
    doc, header_at = _checksums(s.path)
    assert doc["piece_bytes"] == 4096
    assert len(doc["pieces"]) == -(-header_at // 4096) > 2
    data = s.path.read_bytes()
    assert doc["pieces"][1] == hashlib.sha256(data[4096:8192]).hexdigest()
    assert doc["pieces"][-1] == hashlib.sha256(data[(len(doc["pieces"]) - 1) * 4096:header_at]).hexdigest()


def test_a_changed_byte_changes_a_piece(pkg):
    s = pack.pack_package(pkg)
    doc, _ = _checksums(s.path)
    data = bytearray(s.path.read_bytes())
    data[2000] ^= 1
    assert hashlib.sha256(bytes(data[:doc["covered_bytes"]])).hexdigest() != doc["pieces"][0]


def test_the_size_check_includes_the_checksums(pkg):
    s = pack.pack_package(pkg)
    with tarfile.open(s.path) as t:
        sizes = [m.size for m in t.getmembers()]
    assert pack._tar_size(sizes) == s.bytes


def test_checksums_are_lowercase_hex_and_the_file_is_small(pkg):
    s = pack.pack_package(pkg)
    doc, _ = _checksums(s.path)
    assert all(len(h) == 64 and h == h.lower() and int(h, 16) >= 0 for h in doc["pieces"])
    with tarfile.open(s.path) as t:
        assert t.getmembers()[-1].size <= pack.PART_MAX_BYTES[pack.CHECKSUMS]
