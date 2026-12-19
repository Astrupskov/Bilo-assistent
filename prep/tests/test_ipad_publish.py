"""Guards for the published iPad app (threat model T4, T5, T7; security review of S0, findings L3 and L4).

The whole `ipad/` folder is published on GitHub Pages, so these tests check that it holds only the app's own
files, loads nothing from other places and sends nothing anywhere.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IPAD = ROOT / "ipad"
WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"

# Every file that may be published. A new app file is added here on purpose; anything else (a saved track,
# a screenshot, map tiles, a race package) makes the test fail before it can be committed and published.
ALLOWED_FILES = {
    "index.html", "app.js", "s0lib.js", "pkglib.js", "measure.js", "roads.js", "objreader.js", "map.js", "package-worker.js", "sw.js", "style.css",
    "manifest.webmanifest", "tests.html", "tests.js",
    "vendor/ol.js", "vendor/ol.css", "vendor/proj4.js", "vendor/LICENSE-ol.md", "vendor/LICENSE-proj4.md",
    "vendor/SHA256SUMS", "vendor/README.md",
}

# Vendored libraries (S4) are third-party code, copied unchanged: they are checked by hash below, not scanned (they
# hold addresses in comments and code paths for loading from the network that the app never uses).
VENDOR = IPAD / "vendor"
TEXT_FILES = sorted(p for p in IPAD.rglob("*")
                    if p.is_file() and p.suffix in {".html", ".js", ".css", ".webmanifest"} and VENDOR not in p.parents)
HTML_FILES = [p for p in TEXT_FILES if p.suffix == ".html"]
JS_FILES = [p for p in TEXT_FILES if p.suffix == ".js"]

# Ways a page could send data or run text as code.
FORBIDDEN_JS = ["sendBeacon", "XMLHttpRequest", "WebSocket", "EventSource", "eval(", "new Function", "innerHTML",
                "outerHTML", "insertAdjacentHTML", "document.write"]


def _ids(paths):
    return [p.name for p in paths]


def test_ipad_holds_only_allowed_files():
    found = {p.relative_to(IPAD).as_posix() for p in IPAD.rglob("*") if p.is_file()}
    assert found - ALLOWED_FILES == set(), "unexpected files in ipad/ (they would be published)"


@pytest.mark.parametrize("path", HTML_FILES, ids=_ids(HTML_FILES))
def test_every_page_limits_scripts_to_its_own_origin(path):
    html = path.read_text(encoding="utf-8")
    csp = re.search(r'<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]+)"', html)
    assert csp, "no Content-Security-Policy meta tag"
    policy = csp.group(1)
    assert "default-src 'self'" in policy
    for loose in ("unsafe-inline", "unsafe-eval", "*", "http:", "https:"):
        assert loose not in policy, f"policy allows {loose}"


@pytest.mark.parametrize("path", TEXT_FILES, ids=_ids(TEXT_FILES))
def test_no_addresses_of_other_sites(path):
    assert not re.search(r"(https?:)?//[a-z0-9.-]+\.[a-z]{2,}", path.read_text(encoding="utf-8"), re.IGNORECASE)


@pytest.mark.parametrize("path", JS_FILES, ids=_ids(JS_FILES))
def test_no_code_that_sends_data_or_runs_text(path):
    text = path.read_text(encoding="utf-8")
    for word in FORBIDDEN_JS:
        assert word not in text, f"{word} found"
    if path.name != "sw.js":
        assert "fetch(" not in text, "only the offline cache (sw.js) may fetch, and only the app's own files"


def test_pages_workflow_publishes_only_ipad_from_master():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.findall(r"^\s*path:\s*(\S+)\s*$", text, re.MULTILINE) == ["ipad"]
    assert re.search(r"^\s*branches:\s*\[master\]\s*$", text, re.MULTILINE)
    for uses in re.findall(r"uses:\s*(\S+)", text):
        assert re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40}", uses), f"action not pinned to a commit: {uses}"


def test_gitignore_keeps_tracks_out_of_git():
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in ("tur-*.csv", "*.gpx", "packages/", "out/", "*.bilo"):
        assert pattern in lines, f".gitignore lacks {pattern}"


def test_vendored_libraries_are_unchanged():
    """Every vendored file matches the SHA-256 recorded when it was copied from the npm tarball (T5, T6)."""
    import hashlib
    sums = {}
    for line in (VENDOR / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        sums[name.lstrip("*")] = digest
    assert set(sums) == {"ol.js", "ol.css", "proj4.js", "LICENSE-ol.md", "LICENSE-proj4.md"}
    for name, digest in sums.items():
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == digest, f"{name} changed"


def test_the_app_loads_only_its_own_and_vendored_scripts():
    html = (IPAD / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script[^>]*src="([^"]+)"', html)
    assert scripts == ["vendor/proj4.js", "vendor/ol.js", "s0lib.js", "pkglib.js", "measure.js", "roads.js", "objreader.js",
                       "map.js", "app.js"]
    assert "<script>" not in html, "no inline scripts"


def test_offline_cache_holds_every_app_file():
    sw = (IPAD / "sw.js").read_text(encoding="utf-8")
    for name in ("index.html", "style.css", "app.js", "s0lib.js", "pkglib.js", "measure.js", "roads.js", "objreader.js", "map.js",
                 "package-worker.js",
                 "manifest.webmanifest", "vendor/ol.js", "vendor/ol.css", "vendor/proj4.js"):
        assert f'"{name}"' in sw, f"{name} is not in the offline cache"


def test_vendored_files_keep_their_bytes_in_git():
    """Without this, git turns line endings into CRLF on Windows and the hashes above stop matching."""
    lines = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert "ipad/vendor/** -text" in lines
