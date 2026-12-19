# Bilo-observatør

Navigation aid for *bilorientering* (car orienteering), for the product owner's own use (no App Store, no other users).
Two parts in one repository:

1. **`prep/` – PC prep app (Python, Windows).** Before a race it builds a **race package** for a 100 x 100 km area:
   Kort25 map tiles, road intersections (GeoDanmark) and map objects (from the Kort25 colour groups). It reuses
   **O-Rens / Bilo-Kort** (`../O-Rens`) as a library: fetch code and colour groups. Never copy O-Rens code here.
2. **`ipad/` – iPad web app (PWA).** Works offline from the race package and shows, from the iPad's GPS:
   metres since the last road intersection or turn, and angle + distance to the 3 nearest map objects.
   Angles are relative to the car's driving direction (GPS course), not north.

## Read first
- `specs/00-overview.md` – purpose, requirements, assumptions still to confirm
- `specs/02-stories.md` – stories in build order (S0 first)
- `specs/decisions.md` – decisions by the product owner, with dates

## Tech stack
- **prep:** Python 3.13 (`env\`), the O-Rens stack (NumPy, OpenCV, scikit-image, Pillow, tifffile), pytest.
  No other dependencies without asking.
- **ipad:** plain HTML/CSS/JavaScript, no build step, no npm. Map library (OpenLayers + proj4 for EPSG:25832)
  from a CDN pinned to an exact version, later vendored for offline use. Hosted on GitHub Pages (HTTPS, needed for GPS).

## Architecture
- `prep/src/bilo_observator/` – the prep package. `cli.py` is a thin layer (`python -m bilo_observator ...`).
- O-Rens is imported from `../O-Rens/src` (set in `pytest.ini` and `bilo_observator/orens_link.py`). The O-Rens
  commit the code is written against is in `prep/ORENS_COMMIT`; a different commit gives a warning, not an error.
- Coordinates: ETRS89 / UTM 32N (EPSG:25832), the same grid as O-Rens (`orens.fetch.tiles`).
- The iPad never contacts Datafordeler and never holds a key: everything it needs is in the race package.

## Rules
Development rules are adapted from O-Rens (product owner, 2026-11-20): `specs/workflow.md` (roles, story loop,
merges, pushes) and `specs/threat-model.md` (security checks). Read `specs/workflow.md` before starting any story.
- **Secrets:** the Datafordeler key is never read, printed, logged or committed by the agent, and never ends up in
  the race package or the iPad app. The user runs every command that needs it; the agent gives the exact command and
  continues offline from the files it wrote. Guarded by `.claude/hooks/block_secrets.py` (copied unchanged from
  O-Rens; same key folder). Never read `.env` or any file that may contain the key.
- **Never push**, force-push or delete branches. The product owner pushes, after the agent has checked the commits
  for secrets and map data and given the exact command. Merge only when the product owner asks.
- **O-Rens is read-only:** read and import `../O-Rens`; never edit, commit or switch branches there.
- **Colors** (via O-Rens): never match exact RGB values; match in CIELAB with a tolerance (`orens.core`).
- **Memory:** a 100 x 100 km area is about 6.4 gigapixels at 1.25 m/px, far above O-Rens's 300 MP limit: always
  work tile by tile, keep data as uint8, never load the whole area into one image.
- **Network:** tests never use the network (`prep/tests/conftest.py` blocks sockets); mock the HTTP layer
  (`orens.fetch.wms.urlopen` for tiles).
- **To the iPad via OneDrive (standard, product owner 2026-12-19):** every `.bilo` file `pack` writes (the package
  and every map type file) is also copied to `<OneDrive>\Bilo-Assistent` (`prep/src/bilo_observator/onedrive.py`), which
  the iPad keeps downloaded. Any new command or story that makes files for the iPad sends them the same way; never
  copy anything else there. Tests never touch the real OneDrive.
- **Location:** GPS data stays on the iPad; the app sends nothing anywhere (threat model T4).
- **Language:** everything the user sees on the iPad is Danish; code, specs, CLI and logs are English.
  Tone: plain everyday words, no technical terms in user texts.
- **Scope:** do only what the current story says; other ideas go in `specs/parking-lot.md`.
- Guesses in specs are marked **ASSUMPTION - confirm** until the product owner confirms them.
- **Reading files:** use the Read, Grep and Glob tools, not `cat`/`grep`/`find`/`head` or Python one-liners.
- **Shell (Bash and PowerShell):** every rule applies to both shells; never switch shell or wording to get around a
  block. If a command is denied or needs approval, stop and tell the user. One simple command per call; helper
  scripts live in `tools/`, are committed and run as files, never from Temp.
- **Deleting:** `git rm` for tracked files; any other delete asks the product owner.
- Commit after each passing test group with a short message.

## Commands
- Environment: `py -3.13 -m venv env` then `.\env\Scripts\python.exe -m pip install -r prep\requirements.txt`
- Tests: `.\env\Scripts\python.exe -m pytest -q`
- CLI: `.\env\Scripts\python.exe -m bilo_observator --help` (run from `prep\src` on the path, or via pytest.ini)
- iPad app locally: open `ipad/index.html` through a local web server (GPS needs HTTPS or localhost).

## Definition of done
1. Acceptance criteria are covered by tests written before the implementation (prep), or by a checklist run on the
   iPad and reported with screenshots or the user's observations (ipad).
2. While working, run the tests for the changed files plus `prep/tests/test_scaffold.py`; before reporting, run the
   full quick suite `pytest -q` and the slow tests for the changed areas. Show the output.
3. For map operations: generate check images in `out/` and describe what you see.
4. For iPad changes: run the page, take a screenshot, view it.
5. Never state that something works without having run it.
6. Update the story status in `specs/02-stories.md`, commit, then stop and wait for review. One story at a time.
7. Security checks for the story are in `specs/threat-model.md`; `security-reviewer` runs before a merge.
