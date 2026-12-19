"""Every `.bilo` file `pack` writes is also copied to one fixed OneDrive folder (product owner, 2026-12-19).

The product owner sets that folder to download on the iPad (OneDrive app), so "Hent løbspakke" finds the newest
files there in the Files app with no cable and no manual copy. The folder is `<OneDrive>\\Bilo-Assistent` (name
chosen by the product owner); `<OneDrive>` is the folder the OneDrive client names in the `OneDrive` environment variable on Windows.

Only the files `pack` wrote are copied, under their own names (threat model T2). A race package holds map data and
nothing else: no key (T3) and no location (T4). Each copy is written to a temporary file with an unpredictable name
in the target folder and renamed into place when complete, so OneDrive never uploads half a file as the real name; a
failed copy removes its temporary file. A file that is already there with the same bytes is left alone, so an
unchanged package is not uploaded again.
"""
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

FOLDER_NAME = "Bilo-Assistent"
# Set by the OneDrive client on Windows: the default account first, then a personal or a work account.
ENV_NAMES = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
CHUNK = 8 * 2 ** 20


class OneDriveError(OSError):
    """The copy to OneDrive failed; the message says why. The packed files next to the package are untouched."""


@dataclass(frozen=True)
class Copied:
    path: Path        # the file in the OneDrive folder
    changed: bool     # False: the same file was already there


def default_folder(environ=None):
    """`<OneDrive>\\Bilo-Assistent`, or None when no OneDrive folder is set up on this PC."""
    environ = os.environ if environ is None else environ
    for name in ENV_NAMES:
        root = environ.get(name, "").strip()
        if root and Path(root).is_dir():
            return Path(root) / FOLDER_NAME
    return None


def _same(a, b):
    if not b.is_file() or b.is_symlink() or a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            x = fa.read(CHUNK)
            if x != fb.read(CHUNK):
                return False
            if not x:
                return True


def _copy_one(src, folder):
    dest = folder / src.name
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        raise OneDriveError(f"{dest} is not a plain file; move it away and run `pack` again")
    if _same(src, dest):
        return Copied(dest, False)
    fd, tmp = tempfile.mkstemp(prefix=".bilo-", suffix=".part", dir=folder)
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
            shutil.copyfileobj(inp, out, CHUNK)
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return Copied(dest, True)


def copy_files(paths, folder):
    """Copy each packed file into `folder` (made if missing). Returns a Copied per file, in order."""
    folder = Path(folder)
    try:
        if folder.is_symlink():
            raise OneDriveError(f"{folder} is a link, not a folder")
        folder.mkdir(parents=True, exist_ok=True)
        return [_copy_one(Path(p), folder) for p in paths]
    except OneDriveError:
        raise
    except OSError as e:
        raise OneDriveError(f"could not copy to {folder} ({e.strerror or e})") from e
