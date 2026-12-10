"""Scaffolding: the prep package, its CLI and the link to O-Rens work."""
import ast
import re
from pathlib import Path

import pytest

from bilo_observator import cli, orens_link

SRC = Path(__file__).resolve().parents[1] / "src" / "bilo_observator"
ALLOWED_ORENS = ("orens.fetch", "orens.core", "orens.geo", "orens.limits", "orens.keystore", "orens.vector_store")


def test_orens_is_importable_and_has_the_tile_grid():
    orens_link.ensure_importable()
    from orens.fetch import tiles
    assert tiles.TILE_PX == 512
    assert list(tiles.LEVELS["kort25"]) == [0, 1, 2, 3, 4, 5]


def test_commit_file_holds_one_full_commit_hash():
    assert re.fullmatch(r"[0-9a-f]{40}", orens_link.expected_commit())


def test_cli_help_exits_cleanly(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    assert "check-orens" in capsys.readouterr().out


def test_check_orens_reports_and_warns_on_another_commit(monkeypatch, capsys):
    monkeypatch.setattr(orens_link, "actual_commit", lambda path: "0" * 40)
    assert cli.main(["check-orens"]) == 0
    out = capsys.readouterr().out
    assert "Tile size: 512 px" in out
    assert "Warning" in out


def test_prep_imports_only_the_reusable_parts_of_orens():
    """The prep app uses O-Rens's fetch and core code, never its GUI or CLI."""
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                if name == "orens" or name.startswith("orens."):
                    assert name == "orens" or name.startswith(ALLOWED_ORENS), f"{path.name} imports {name}"
