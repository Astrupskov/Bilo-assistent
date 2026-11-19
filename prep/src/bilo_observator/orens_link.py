"""The link to O-Rens (Bilo-Kort), whose fetch and colour code the prep app imports.

O-Rens is a sibling checkout (`../O-Rens` next to this repository) or the folder in BILO_ORENS_PATH. The commit the
prep code is written against is in `prep/ORENS_COMMIT`; another checked-out commit gives a warning, not an error.
"""
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
COMMIT_FILE = REPO_ROOT / "prep" / "ORENS_COMMIT"
PATH_VAR = "BILO_ORENS_PATH"


@dataclass(frozen=True)
class OrensStatus:
    path: Path
    expected_commit: str
    actual_commit: str | None

    @property
    def matches(self):
        return self.actual_commit == self.expected_commit


def orens_path():
    """The O-Rens checkout folder (not checked for existence)."""
    return Path(os.environ.get(PATH_VAR) or REPO_ROOT.parent / "O-Rens")


def expected_commit(commit_file=COMMIT_FILE):
    return Path(commit_file).read_text(encoding="utf-8").strip()


def actual_commit(path):
    """The commit checked out in the O-Rens folder, or None if it is not a git checkout."""
    try:
        out = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def ensure_importable():
    """Put O-Rens's `src` on sys.path if `orens` cannot be imported yet. Raises ImportError if it is not there."""
    try:
        import orens  # noqa: F401
        return
    except ImportError:
        pass
    src = orens_path() / "src"
    if not (src / "orens" / "__init__.py").is_file():
        raise ImportError(f"O-Rens not found at {src}; set {PATH_VAR} to the O-Rens folder")
    sys.path.insert(0, str(src))
    import orens  # noqa: F401


def status():
    path = orens_path()
    return OrensStatus(path, expected_commit(), actual_commit(path))
