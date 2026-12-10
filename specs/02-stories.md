# Stories (build order)

| # | Story | Part | Status |
|---|---|---|---|
| S0 | iPad test: offline storage, GPS speed and driving direction | ipad | on iPad test |
| S1 | Fetch the map tiles for a 100 x 100 km area into a race package | prep | built, waiting for review and a trial run |
| S2 | Road intersections from GeoDanmark | prep | not started |
| S3 | Map objects from the Kort25 colour groups | prep | not started |
| S4 | Import the package, offline map, GPS position | ipad | not started |
| S5 | Driving direction, metres since intersection/turn, 3 nearest objects | ipad | not started |
| S6 | Test drive and adjustments | both | not started |

Scaffolding (repository, specs, empty prep CLI, iPad app shell): done 2026-11-20.

## S0 – iPad test
Goal: find out, before anything is built on it, whether a home-screen web app on the product owner's iPad can
(a) keep about 2 GB offline for 2 days and (b) give GPS position, speed and course while driving.
- A test page on GitHub Pages (HTTPS) that can be saved to the home screen.
- Writes test data in steps (e.g. 100 MB) to the browser's file storage (OPFS) up to 2 GB, and shows how much was
  stored and the storage estimate; can read it back and check it after 1-2 days.
- Shows GPS position, accuracy, speed and course live, and can record a short drive to a file to download.
- Danish texts. Acceptance: the product owner runs the checklist on the iPad and reports the numbers.

### S0 plan (approved by the product owner 2026-11-20)
S0 needs no O-Rens code and no prep code. Everything is in `ipad/`.

**Where the test lives.** The test is built into the real app (`ipad/index.html`), not a separate page, so the
numbers apply to the same home-screen app and the same storage that S4 will use. S4 replaces the test screen.
ASSUMPTION - confirm.

**Files**
| File | Change |
|---|---|
| `ipad/index.html` | Two sections, "Lager" and "GPS", with buttons and result fields; a Content-Security-Policy meta tag (`default-src 'self'`, T5). |
| `ipad/s0lib.js` (new) | Pure functions with no browser access: test-data generator (seeded pseudo-random bytes per 100 MB step, so read-back can check every byte without storing a copy), byte check, MB/GB and km/h formatting, CSV lines for a track. |
| `ipad/storage-worker.js` (new) | Writes and reads the test files in OPFS from a Web Worker with `createSyncAccessHandle` (works on iOS 16.4+; `createWritable` is not reliable on iPad Safari). One file per 100 MB step, up to 20 files = 2 GB, plus a small `s0-meta.json` with the time each step was written. |
| `ipad/app.js` | Storage buttons: "Gem testdata" (write in steps, live progress, stops at the first error and shows how far it got), "Kontrollér" (read back and check, shows OK/wrong per step and the age of the data), "Slet testdata". Shows `navigator.storage.estimate()` (used/available) and asks for persistent storage (`storage.persist()`), showing the answer. GPS: `watchPosition` with high accuracy; shows latitude/longitude, accuracy, speed (km/h), course, and the age of the last reading; a reading older than 5 s or less accurate than 30 m is shown as unsure (T9). "Optag tur" / "Stop" records readings in memory; "Gem tur" hands a CSV file to the iPad's share sheet (Files, AirDrop, mail), falling back to a download. While recording, the app asks the screen to stay on (Screen Wake Lock) and shows whether it worked. |
| `ipad/sw.js`, `ipad/style.css` | New files added to the offline cache, cache version bumped; layout for the two sections. |
| `ipad/tests.html` + `ipad/tests.js` (new) | Browser test page for `s0lib.js` (no npm): generator is repeatable, a changed byte is found, formatting and CSV are right. Written before `s0lib.js`. |
| `.github/workflows/pages.yml` (new) | Publishes only `ipad/` to GitHub Pages (T5), actions pinned to exact commit SHAs. See question 1. |
| `.claude/launch.json` (new) | Local web server for `ipad/` (`python -m http.server`), so the agent can open the page and take screenshots. |
| `specs/02-stories.md`, `specs/decisions.md` | Status, and decisions from this plan once approved. |

ASSUMPTION - confirm: track file format is CSV (time, latitude, longitude, accuracy, speed, course); thresholds for
"unsure" are 5 s and 30 m; the test step is 100 MB and the target 2 GB.

**Tests first**
1. `ipad/tests.html` fails, then `s0lib.js` makes it pass; screenshot of the result in the browser pane.
2. Local run in the browser pane with a small target (a `?test=1` setting: 3 x 1 MB) for write, check, corrupt-one-file
   check and delete; screenshots of each. GPS can only be checked locally for "no permission"/"no position" texts.
3. `pytest -q` (unchanged prep suite) still passes.
4. `security-reviewer` for T4, T5, T8 before the merge.

**Checklist for the product owner on the iPad** (this is the acceptance)
1. Open the Pages address in Safari, Share → "Føj til hjemmeskærm", open from the home screen: "Startet fra
   hjemmeskærmen: Ja".
2. Flight mode on, close and reopen the app: it opens.
3. "Gem testdata": report how far it got (MB), the time taken, used/available, and the persistent-storage answer.
4. After about 1 day and about 2 days (use the iPad normally in between): "Kontrollér", report OK/wrong per step.
5. In the car: report accuracy, whether speed and course show while driving and what happens when stopped. Record
   5-10 minutes including a few turns, also try locking the screen for a minute, then "Gem tur" and give the file to
   the agent (put it in `out/`, which git ignores; a track is never committed, T4).
6. "Slet testdata" afterwards to free the 2 GB.

**Risks**
- iPad Safari may refuse or later remove part of the 2 GB; that is the answer S0 exists to find, not a bug.
- GPS stops when the screen locks or the app is in the background (expected for web apps); the test shows how bad it
  is. If it is a deal breaker, an external GPS or a native app goes to the parking lot.
- Saving a file from a home-screen app on iPad can behave differently from Safari; share sheet first, download second.
- I cannot test on an iPad myself: the local run covers logic and texts only; storage and GPS numbers come from you.

**Cost**
- Tokens: cheap to medium. Six small files, no map library, no O-Rens reading. The most expensive part is the browser
  pane screenshots (about 6-8) and one security-reviewer run. One session should do it.
- Your time: reviewing the diff (about 15 min), one merge and push, about 10 min setting up the iPad, one drive of
  about 15 min, and two short checks on day 1 and day 2. The calendar time (2 days) is the long part.
- Batching: do steps 1-3 and the drive (5) on the same day, then report all numbers in one message after day 2. Any
  fixes found go into one round, not one per finding.

**Hosting (answered by the product owner 2026-11-20)**
1. Repository: `https://github.com/Astrupskov/Bilo-assistent` (public). A GitHub Actions workflow publishes only
   `ipad/` when `master` is pushed; the app is at `https://astrupskov.github.io/Bilo-assistent/`.
2. S0 is merged into `master` and pushed before the iPad checklist; it stays "on iPad test" until the numbers are in.

## S1 – Map tiles
- `python -m bilo_observator fetch --centre X Y` (or a bbox) for a 100 x 100 km area, EPSG:25832.
- Uses `orens.fetch` (TileKey, tiles_for, TileCache, fetch_tile): Kort25 levels 0-5, resumes after a stop.
- Writes the race package folder: tiles + `manifest.json` (area, levels, tile count, size, O-Rens commit).
- Reports the measured size and time. The user runs the fetch; the agent tests with a mocked HTTP layer.
- Also: port `tests/test_secret_guard.py` and a key helper from O-Rens, or reuse O-Rens's helper.

### S1 plan (approved by the product owner 2026-12-10)
Read in O-Rens (`src/orens/fetch/tiles.py`, `tile_cache.py`, `wms.py`, `area.py`, `keystore.py`, `limits.py`).

**What O-Rens gives and where it does not fit a 100 x 100 km package**
- `TileKey` (grid from `GRID_ORIGIN`, 512 px tiles, `file_name` made from the grid only) and `fetch_tile` (same-host
  HTTPS, size and time limits, PNG of exactly 512 x 512, key removed from errors): used as they are.
- `tiles_for` returns at most 120 tiles nearest the centre (it is made for a screen view), so it cannot list a whole
  race area. The prep app lists the tiles itself from `TileKey` / `GRID_ORIGIN` / `LEVELS` (a few lines, same
  formula); a test checks that it gives the same tiles as `tiles_for` on a small area.
- `TileCache` is a cache that removes old tiles above 500 MB. It is used for the package's tile folder with
  `max_bytes` set far above the package limit, so nothing is ever removed; `get` re-checks a tile on disk (PNG only,
  exact size) and removes a broken one, which gives resume for free.
- `fetch_tile` does not retry; `_get_tile` does but is private. The prep app retries a tile itself on a `FetchError`
  marked `retry` (network, HTTP 5xx), 2 more times, 3 s apart (O-Rens's numbers); a key error stops at once.
- O-Rens's race-area limit (`checked_race_area`, 50 km per side) is for its own maps and is not used here.

**Tile counts for 100 x 100 km (measured with the grid formula)**: L0 24,649, L1 6,241, L2 1,600, L3 400-420,
L4 100-121, L5 25-36: about **33,000 tiles**, as the overview estimated. Size per tile is unknown until a real fetch;
at 50-150 KB per tile that is 1.6-5 GB, so S1's first real run is a small trial area (see "Your part").

**Command**
```
python -m bilo_observator fetch --centre 575000 6225000 [--size-km 100] [--levels 0-5] --out packages\<name>
python -m bilo_observator fetch --bbox MINX MINY MAXX MAXY --out packages\<name>
```
- Area checked before any request: finite numbers, inside Denmark's box (`orens.geo.DENMARK_BBOX`), at most 100 km
  on each side, at most 40,000 tiles (T1). ASSUMPTION - confirm: 100 km and 40,000 tiles as hard limits.
- Free disk space is checked against an estimate before starting (ASSUMPTION - confirm: 150 KB per tile + 1 GB margin).
- Progress line every 100 tiles: done / total, MB so far, tiles per minute, time left. Ctrl+C stops after the
  current tile; running the same command again continues (tiles already on disk are checked, not fetched again).
- At the end it prints the measured size and time; both go in the manifest.
- The key: reuse O-Rens's `orens.keystore.current_key()` (the `DATAFORDELER_APIKEY` variable when run from source,
  else Bilo-Kort's key in Windows Credential Manager). The key is passed to `fetch_tile` only, never printed,
  logged or written. No key: a clear message and exit code 2. `orens.keystore` is added to the allowed O-Rens imports.

**Race package layout** (folder chosen with `--out`; names from the grid or fixed names only, T2)
```
<package>/manifest.json
<package>/tiles/kort25_L<level>_<col>_<row>.png
```
`manifest.json`: `format` (1), `created`, `complete` (false until every tile is there), `crs` (EPSG:25832),
`area` (the requested bbox), `grid` (origin, tile px, metres per pixel per level), `levels`, `tiles` (count per level
and total), `bytes`, `fetch_seconds`, `prep_version`, `orens_commit`. Written through a temp file and replaced on
success; written at the start (`complete: false`) and at the end. No key, URL or request text in it.

**Files**
| File | Change |
|---|---|
| `prep/src/bilo_observator/tilegrid.py` (new) | Area checks and the list of tiles per level for a bbox. |
| `prep/src/bilo_observator/package.py` (new) | Fetch loop: skip tiles on disk, fetch with retry, progress, stop, manifest. HTTP only through `orens.fetch`. |
| `prep/src/bilo_observator/cli.py` | `fetch` command (thin). |
| `prep/tests/test_s1_tilegrid.py`, `test_s1_package.py`, `test_s1_cli.py` (new) | See "Tests first". |
| `prep/tests/test_secret_guard.py` (new) | Ported from O-Rens unchanged except the hook's path (the hook is the same file). |
| `prep/tests/test_scaffold.py` | `orens.keystore` added to the allowed imports. |
| `tools/s1_overview.py` (new) | Check image: the L5 tiles of a package joined into one picture in `out/`. |
| `prep/src/bilo_observator/overview.py` (new, added while building) | The joining code for the check image, so it is tested. |
| `specs/02-stories.md`, `specs/decisions.md` | Status and decisions. |

**Tests first** (HTTP mocked at `orens.fetch.wms.urlopen` with real 512 x 512 PNGs; no network)
1. Tile list: counts per level for a 100 x 100 km area; every corner of the area is covered at every level; same
   tiles as `tiles_for` on a small area; bad numbers, outside Denmark, over 100 km and over 40,000 tiles refused.
2. Fetch: a small area writes every tile and a complete manifest with the right fields and counts.
3. Resume: a second run makes no requests; a broken or cut-off tile on disk is fetched again; a stop half-way leaves
   `complete: false` and the next run finishes it.
4. Errors: a network error is retried then succeeds; a 403 stops at once with a readable message; a non-PNG or
   wrong-size answer stops; no temp files are left after a failure.
5. Key safety: the fake key appears in no file of the package and in no printed output, including errors.
6. Paths: nothing is written outside `--out`; the CLI's `--help`, missing key and bad area give exit codes.
7. `test_secret_guard.py` (ported) and the full quick suite pass.

**Risks**
- Package size: if Kort25 tiles are large, 100 x 100 km at level 0 may pass S0's 2 GB. The trial run shows it early;
  then the fix (e.g. fewer levels or a smaller area) is a decision for you, not built in S1.
- Fetch time: about 33,000 requests one after another, probably several hours (O-Rens S25 measured 300 MP in 86 s in
  big tiles; small tiles cost more per pixel). Stop/resume makes this safe to split over evenings.
- Datafordeler's terms for 33,000 requests (open question in the overview); the fetch is one request at a time with
  no parallel requests.
- 33,000 files in one folder is fine on Windows; how the iPad imports them (one file or a folder) is S4's question.
- I cannot reach Datafordeler: everything is tested with a mocked HTTP layer; size and time come from your run.

**Your part after the code**: run a trial of 10 x 10 km (about 340 tiles, a few minutes), send me the printed size and
time and the `out/` check image; then the full 100 x 100 km run when it suits you.

**Cost**
- Tokens: medium. O-Rens's fetch code is already read; three small modules, about 25 tests, one ported test file.
  One session. `security-reviewer` for T1, T2, T3, T6, T7 before the merge is one extra read.
- Your time: plan review (10 min), diff review (20 min), trial run (10 min), full run (hours, unattended).

## S2 – Intersections
- Fetch GeoDanmark `Vejmidte` for the area (Datafordeler WFS, same key), build the road graph, write every node with
  3 or more roads as an intersection to the package. Compare with Kort25 on a known area.

## S3 – Map objects
- Classify each tile with O-Rens's colour groups; turn each group into objects: points, lines, area corners.
- Write a compact spatial index to the package. Check images in `out/` for a known area.

## S4 – iPad: map
- Import the package from Files, store it offline, show the Kort25 tiles in EPSG:25832 with the GPS position.

## S5 – iPad: measurements
- Driving direction from the GPS track; metres since the last intersection or turn; the 3 nearest objects with
  angle (relative to the driving direction) and distance.

## S6 – Test drive
- One drive on a known route; adjust thresholds and object types.
