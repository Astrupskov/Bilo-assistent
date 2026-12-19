# Stories (build order)

| # | Story | Part | Status |
|---|---|---|---|
| S0 | iPad test: offline storage, GPS speed and driving direction | ipad | done (results 2026-12-18) |
| S1 | Fetch the map tiles for a 100 x 100 km area into a race package | prep | merged 2026-12-18, waiting for a trial run |
| S2 | Road intersections from GeoDanmark | prep | merged 2026-12-18, waiting for a trial run |
| S3 | Map objects from the Kort25 colour groups | prep | merged 2026-12-18, waiting for a trial run |
| S4 | Import the package, offline map, GPS position | ipad | built, waiting for review and the iPad checklist |
| S5 | Driving direction, metres since intersection/turn, 3 nearest objects | ipad | merged 2026-12-19, waiting for a drive |
| S6 | Test drive and adjustments | both | not started |
| S8 | Counter from junctions and leaving the road; the next 5 junctions ahead | both | built, waiting for review and a drive |
| S7 | More map types (DTK50, DTK100, Vektor, høje and lave målebordsblade) and a map type choice | both | merged 2026-12-19 without målebordsblade; step 2 (målebordsblade, Vektor progress) built, waiting for review |
| S9 | Cleaner screen: buttons in a right panel, the numbers on the map, only the time control in the box | ipad | built, waiting for review and a drive |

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

### S0 results (new iPad, 2026-12-12 to 2026-12-18)
Reported by the product owner 2026-12-18; GPS numbers from four recorded tracks (not committed, T4).
- **Storage:** "Gem testdata" and "Kontrollér" completed with everything OK every time (product owner's report;
  MB, time and estimate numbers were not reported).
- **GPS update rate:** 1 reading per second while driving (84 km, up to 127 km/h); no gap over 5 s while moving.
  Recording kept running for 4-6 hours. Cold start indoors: one reading per 15 s for about 12 min while
  accuracy improved from 18 m to 3 m.
- **Accuracy:** 3-6 m while driving (median 2.9 m overall), about 16 m when parked near buildings, never over 43 m.
- **Speed:** present on every moving reading; matches speed from positions (median difference 0.04 m/s).
- **Course** vs. direction from positions: median error 0.7° above 36 km/h, 2° at 18-36 km/h, 6° at 7-18 km/h,
  unusable below 7 km/h. When stopped the iPad reports speed 0 and keeps the last course.
- **Screen lock:** locking the screen for 2.5 min stopped the readings for that time (confirmed by the product owner);
  after unlocking the first reading had 18 m accuracy.
- **For S5:** use GPS speed and course directly; trust course only above about 10 km/h and keep the last good
  direction below it. ASSUMPTION - confirm. The screen must stay on during a race.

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

### S2 plan (approved by the product owner 2026-12-10, with no merging of nearby junctions)
Read in O-Rens (master 0f9aee8): `orens.fetch.vector` (`fetch_vector`, S37a/S58b), `orens.vector_store`,
`orens.core.crossings`, `orens.core.vector_map` (road classes, `DZ_MIN`), `orens.limits.check_race_area`.

**What O-Rens gives and where it does not fit**
- `fetch_vector(bbox, file, key, layers=("vejmidte",))` already fetches GeoDanmark `vejmidte_current` from the
  Datafordeler WFS: paging, same-host HTTPS, size and time caps, retries, the key removed from every error, GeoJSON
  checked, heights z and `status` kept, the class `vejmidtetype/vejkategori` (e.g. `Vej/Lille vej`, `Sti/...`), resume
  from `<file>.part`. Written to O-Rens's checked SQLite vector file (`vector_store`). Used as it is.
- It refuses areas over 50 km per side (`checked_race_area`). The prep app splits the race area (plus a 500 m margin,
  so crossings on the edge are complete) into **equal blocks of at most 30 km a side** (16 blocks of about 25 x 25 km
  for 100 x 100 km), one vector file each. A finished block is not fetched again; a stopped block is fetched again from
  its start (O-Rens resumes per layer, and there is only one).
- `fetch_vector` is not in prep/ORENS_COMMIT (c98ef91, 2026-11-19). **ORENS_COMMIT is moved to O-Rens master 0f9aee8**
  (what the product owner has locally; S1 was already tested against it). `orens.vector_store` is added to the allowed
  O-Rens imports.

**Finding the intersections** (`intersections.py`, pure geometry in EPSG:25832, no network)
1. Roads: every `vejmidte` line whose class starts with `Vej/` (all road categories, including `Adgangsvej`); paths
   (`Sti/...`) and roads with status `Projekt godkendt` / `Under anlæg` are left out (as O-Rens's drawing does).
   ASSUMPTION - confirm. A line fetched twice (it crosses a block edge) is kept once.
2. Graph: GeoDanmark splits road centre lines where roads meet. A point counts the roads that touch it: 1 for each line
   that ends there, 2 for each line that passes through it as an inner vertex (a T-junction not split in the data).
   Points in the same or neighbouring 0.1 m cells are one point (added after the security review: two ends a few cm
   apart across a cell edge were split). Line ends at the same point whose heights differ by 2 m or more
   (O-Rens's `DZ_MIN`; GeoDanmark sometimes shares a vertex between a bridge and the road below) are not joined.
3. A point with **3 or more roads** is an intersection; its number of arms is that count.
4. **Nearby junctions are not joined** (product owner, 2026-12-10): a roundabout or a dual carriageway gives one
   intersection per junction point, and two side roads a few metres apart give two.
5. Only intersections inside the race area are written.

**Race package** (S3 does the same with `objects/` and an `"objects"` key; agreed with the S3 session)
```
<package>/intersections/intersections.json
<package>/intersections/roads/vejmidte_<col>_<row>.sqlite     (fetched roads per block, for resume and re-runs)
```
`intersections.json`: `format` (1), `crs`, `area`, `count`, `rules` (classes kept, 2 m), `points`: a list of
`[east, north, arms]` (metres, 0.1 m), sorted north to south. About 50,000-150,000 points for 100 x 100 km, a few MB.
ASSUMPTION - confirm: JSON is enough for S5 (the iPad builds its own grid index when it loads it).
`manifest.json` gets one key `"intersections"`: file, count, roads per class, fetch time, source; written through a
temporary file. The rest of the manifest and `package.py` are not changed. The `roads/` folder is only for the PC;
S4 does not import it (noted for S4). No key, URL or request text in any file.

**Command**
```
python -m bilo_observator intersections --package packages\<name>
```
Reads the area from the package's manifest (S1). Fetches the missing road blocks (needs the key, through
`orens.keystore` as S1), then finds and writes the intersections, and prints the count, roads per class and time.
When every block is already there it works offline and needs no key, so the rules can be changed and run again.
Ctrl+C stops after the current page; the same command continues.

**Check against Kort25**: `tools/s2_check_image.py packages\<name> --centre E N [--size-m 2000]` joins the package's
level-0 tiles around a point and draws the intersections (red circles, number of arms) and the road centre lines
(thin blue) on top, into `out/`. The product owner looks at one known area and reports misses and false ones.

**Files**
| File | Change |
|---|---|
| `prep/src/bilo_observator/roads.py` (new) | Blocks of the area, fetch per block through `orens.fetch.fetch_vector`, read the road lines back. |
| `prep/src/bilo_observator/intersections.py` (new) | The graph and the intersections (steps 1-5), the JSON file and the manifest key. |
| `prep/src/bilo_observator/cli.py` | `intersections` command (thin). |
| `prep/src/bilo_observator/checkimage.py` (new) | The check image (tiles + dots), so it is tested; `tools/s2_check_image.py` (new) calls it. |
| `prep/tests/test_s2_*.py` (new) | See "Tests first". A fake WFS answering GeoJSON pages at `orens.fetch.wms.urlopen`. |
| `prep/tests/test_scaffold.py` | `orens.vector_store` allowed. |
| `prep/ORENS_COMMIT` | 0f9aee851704b7d9156e7abaa9477a55fb2fb6b4. |
| `specs/02-stories.md`, `decisions.md`, `parking-lot.md` | S2 status, decisions, notes. |

**Tests first** (no network; hand-built roads in metres, T9)
1. Graph: a plain crossing gives one point with 4 arms at the right spot; a split T gives 3; an unsplit T (inner
   vertex) gives 3; a bend and a dead end give none; a bridge sharing a vertex 6 m above gives none; a roundabout of
   4 arcs with 4 roads gives 4 intersections of 3 arms; two T's 15 m apart give two.
2. Filters: paths and roads under construction are left out; a road fetched in two blocks counts once.
3. Edges: a crossing just outside the area is not written; one just inside, whose roads leave the area, is.
4. Blocks: 100 x 100 km gives 16 blocks of about 25 km that cover the area and its margin; each passes
   `checked_race_area`; an area outside Denmark or bigger than S1's limit is refused before any request.
5. Fetch (fake WFS): every block fetched once; a second run makes no requests; a stopped run continues; a 403 stops
   with a readable message; the fake key is in no file and no printed output.
6. Package: `intersections.json` has the fields and counts; the manifest keeps every S1 field and gets
   `"intersections"`; no file outside `--package`; a folder without a manifest is refused.
7. CLI: `--help`, missing key (only when a block is missing), exit codes; offline re-run works with no key.
8. Check image: dots land on the right pixels of a synthetic tile; full quick suite passes.

**Risks**
- GeoDanmark's splitting at junctions is what the graph relies on; the unsplit-T rule covers the common exception.
  The check image on a known area is the real test.
- Without merging, a roundabout or a dual-carriageway crossing gives several intersections a few metres apart; S5/S6
  decide whether the iPad should show them as one.
- Fetch size and time for 100 x 100 km are unknown (O-Rens measured 165 s for all 24 layers of 10 x 10 km; roads
  alone are a fraction). The first real run on S1's 10 x 10 km trial package measures it.
- I cannot reach Datafordeler: tested with a fake WFS; the real run is yours.

**Your part after the code**: run `intersections` on the S1 trial package (minutes), then the check image on a place
you know; tell me what is missing or wrong.

**Cost**
- Tokens: medium, about like S1. The fetch is reused from O-Rens, so most of the work is the graph and its tests.
  One session; `security-reviewer` (T1, T2, T3, T6, T7, T9) before the merge is one extra read.
- Your time: plan review (10 min), diff review (20 min), the trial run and looking at one check image (15 min).
  Batching: run S2 on the same trial package as S1 and S3, and look at all three check images in one sitting.

## S3 – Map objects
- Classify each tile with O-Rens's colour groups; turn each group into objects: points, lines, area corners.
- Write a compact spatial index to the package. Check images in `out/` for a known area.

### S3 plan (approved by the product owner 2026-12-10)
Read in O-Rens at master `0f9aee8` (what you have locally; S2 moves `prep/ORENS_COMMIT` to the same commit, which S3
needs too): `src/orens/core/groups.py` (the Kort25 group table), `remove_color.py` (`group_parts`: exact colours plus
CIELAB ΔE76 within 20, anchored to exact pixels), `shape_groups.py` (`split_shapes`: Trees and Spot heights found by
shape, S53a), `specs/signatures.md`. Measured on O-Rens's real native crops (`tests/data/crops/havdrup_native_600`,
`ejby_native_600`, read only).

**What the colour groups give (measured on the crops)**
- O-Rens already tells Trægruppe from Levende hegn (its Trees group, S53a) and finds spot heights (dot + number), and
  its Building fill now holds grey buildings, silos and tanks (`#919191`, S118). S3 uses these as they are.
- Paths and Boundaries are dashed (gaps of 3-4 px); contours are broken where text, paths or roads lie on top. A
  closing of 5 px joins them into whole lines. Contour height labels ("28", "32") are in the contour colour.
- Fills (buildings, built-up grey, wood, ...) are cut by every line drawn over them, and the masks have hundreds of
  1-3 px specks from text edges: small specks are dropped.
- Speed: a colour mask costs about 30 ms per call whatever the window size, so tile by tile (24,649 level-0 tiles x
  17 groups) would take about 8 hours. On blocks of 4 x 4 tiles (2,048 px) `split_shapes` plus 17 core masks take
  4.5 s per block here: **about 2 hours for 100 x 100 km**. So the work is done in blocks of 4 x 4 level-0 tiles plus
  a margin of 160 px from the neighbour tiles (O-Rens's `shape_groups.PAD`; about 17 MB per block, uint8; the area is
  never held in one image).

**Object types** (ASSUMPTION - confirm: the list, the Danish names and the size limits)
| Type (Danish, shown on the iPad later) | From group | Shape | Rule |
|---|---|---|---|
| Trægruppe | Trees (O-Rens, by shape) | point | the centre of each tree disc |
| Levende hegn | Hedges/trees (trees already taken out) | line | after a 5 px closing |
| Kote | Spot heights (O-Rens, by shape) | point | the centre of the dot (its number belongs to it) |
| Kilde | Water | point | round component under 60 px |
| Vandløb/grøft | Water | line | every other component |
| Sti | Paths | line | dashes joined by a 5 px closing |
| Højdekurve | Contours | line | joined by a 5 px closing; lines shorter than 25 m dropped (removes most height labels) |
| Grænse | Boundaries | line | dashes joined by a 5 px closing |
| Bygning | Building fill (black and grey buildings, silos, tanks) | area | corners; under 20 px (≈ 30 m²) dropped |
| Bebyggelse, Industri, Bykerne, Park, Skov, Hede, Vådområde, Sportsanlæg | the fill groups (Wetland together with Wetland stripes) | area | corners; areas under 100 px (≈ 150 m²) dropped |

Not objects: Water names (text) and Roads/rail (roads and intersections are S2; railways share the road colours,
so they go to the parking lot).

**Geometry** (all in EPSG:25832 from the tile grid; a pixel centre is `minx + (col + 0.5) * 1.25`, `maxy - (row + 0.5) * 1.25`)
- Point: centre of the component.
- Line: skeleton (scikit-image) traced into polylines, simplified to within 1.5 m (OpenCV `approxPolyDP`). The iPad
  then measures to the nearest point on the line (decision 2026-11-20).
- Area: outline (OpenCV `findContours`), simplified to within 2.5 m, and a **corner** is a vertex where the outline
  turns more than 30° (overview, ASSUMPTION - confirm). Only corners are stored (decision: nearest corner).
- Block edges: geometry is cut at the block's own edge; corners that come from the cut are never kept (the 32 px margin
  shows the true outline), and an object that crosses a block edge keeps **one object number**, so the iPad can show
  "3 nearest objects" as three different things, not three corners of one wood.

**Race package additions** (fixed names only, T2; nothing else in the package changes)
```
<package>/objects/index.json     small JSON: format, crs, origin, cell size, grid size, type table, counts, byte offsets
<package>/objects/objects.bin    fixed little-endian layout, no pickle (T1)
<package>/manifest.json          one new key "objects": {format, types, counts per type, bytes, seconds, complete}
```
`objects.bin`: a grid of 1 km cells (100 x 100 for a full area). Per cell a list of parts; a part is
`object number (u32), type (u8), shape (u8), vertex count (u16), first vertex (u32)`; vertices are `x, y (u16)` in
decimetres from the cell's corner (lines are cut at cell edges, so this always fits). The iPad reads the cells around
the car only. Estimate from the crops: 13 km of lines and 1,000-2,700 corners per km², so **about 50-200 MB for
100 x 100 km**; hard limit 500 MB (ASSUMPTION - confirm), checked while writing (PC) and when importing (S4).

**Command** (offline: no key, no network)
```
python -m bilo_observator objects --package packages\<name>
```
- Needs a complete package (`complete: true` from S1); refuses otherwise with a clear message.
- Progress line every 10 blocks: blocks done / total, objects so far, time left. Ctrl+C stops after the current block;
  running the same command again continues (finished blocks are kept in `objects/work/`, removed at the end).
- Prints counts per type, size and time; the same go in the manifest.

**Files**
| File | Change |
|---|---|
| `prep/src/bilo_observator/objects.py` (new) | Blocks, `orens.core.shape_groups.split_shapes` and `orens.core.remove_color.group_parts` (core only), cleaning, points/lines/corners, object numbers across blocks. |
| `prep/src/bilo_observator/objindex.py` (new) | Writes and reads `objects.bin` / `index.json`, with size checks (the reader is what S4 copies to JavaScript). |
| `prep/src/bilo_observator/cli.py` | `objects` command (thin). |
| `prep/tests/test_s3_*.py` (new) | See "Tests first". |
| `tools/s3_check_image.py` (new) | Check image in `out/`: the objects drawn over the map tiles (one colour per type, corners as squares, points as circles). |
| `specs/02-stories.md`, `specs/decisions.md`, `specs/parking-lot.md` | Status, decisions, railways and grey buildings. |
No change to S1's files (`package.py`, `tilegrid.py`), so S2 can work beside it. No new packages (scikit-image and
OpenCV are already in `requirements.txt`).

**Tests first** (synthetic tiles drawn with the exact legend colours, plus the real O-Rens crops; no network)
1. Shapes: a Trægruppe dot gives one point at its centre (±1 m); a hedge gives one line with the right ends (±2 m);
   a dashed path with 4 px gaps is one object; a rectangular building gives its 4 corners (±1.5 m), an L-shaped one 6;
   a round pond-like area gives no false corners; specks of 1-3 px give nothing.
2. Coordinates: hand-computed EPSG:25832 values for a pixel in a known tile (T9).
3. Block edges: a line and a building drawn across a block edge give one object number each, and no corners on the cut.
4. Index: write then read gives every part back; the right cells are found for a point; a truncated, oversized or
   wrong-format file gives a readable error; a part never spills out of its cell.
5. Real crops: the Havdrup crop gives the Trægruppe dots one sees (about 30), the stream as a line, and its buildings'
   corners; check image saved in `out/` and described.
6. Command: an incomplete package is refused; stop and resume give the same result as one run; nothing is written
   outside `<package>/objects/` and the manifest; the manifest keeps its S1 fields.
7. Slow test: time for one 4 x 4 block of real-looking tiles, to confirm the 2 hour estimate.
8. Full quick suite passes; `security-reviewer` for T1, T2, T6, T7, T9 before the merge.

**Risks**
- The thresholds above (dot size, closing, corner angle, minimum sizes) are first guesses from two small crops. The
  check images on a real trial package are where they get tuned; tuning is cheap (constants, one re-run).
- Contours and built-up blocks are everywhere, so "3 nearest" will often be contours and block corners. That matches
  "all object types first"; S5/S6 remove types after testing (decision 2026-11-20).
- Corners of fill areas are cut by roads, so built-up grey gives corners at every street edge.
- Run time is measured here on 4 cores; your PC may be faster or slower. Parallel blocks would cut it, but are not
  planned (parking lot) unless the trial run is too slow.
- I cannot see a real 100 x 100 km package: everything is tested on synthetic tiles and the O-Rens crops.

**Status (2026-12-10): built, waiting for review and a trial run.**
- Built as planned: `objects.py`, `objindex.py`, `objimage.py`, the `objects` command, `tools/s3_check_image.py`.
  Changes from the plan, found on the crops: dashed lines (Sti, Grænse) are joined with a 9 px closing (Havdrup's
  paths have gaps up to 8 px; 5 px left 72 pieces, 9 px leaves about 40 of which one is the town's path network);
  a spring (Kilde) is a part of the water mask at least 7 px across (streams are up to 5-6 px; the first rule found
  dots along every wide stream); fill areas bridge thin lines drawn over them (7 px, never across white) and fill
  holes that are mostly not white (buildings, text), so built-up grey no longer gets a corner at every house.
- Tests: `test_s3_objindex.py`, `test_s3_find.py`, `test_s3_package.py`, `test_s3_cli.py` (quick), `test_s3_slow.py`
  (slow). Full quick suite: 290 passed, 2 skipped. Slow: `test_s3_slow.py` only (changed area).
- Measured: 5.9 s per 4 x 4 block of real town map on 4 cores: **about 2.6 hours and 255 MB for 100 x 100 km if it
  were all town** (rural areas have fewer objects, so less).
- Check images: `python tools\s3_check_image.py --crop havdrup_native_600` (and `ejby_native_600`) write
  `out\s3_crop_<name>_0_0_all.png`. On Havdrup: 21 tree groups, 3 spot heights, 15 hedges, 10 streams, 40 paths,
  39 contour pieces, 9 boundary pieces, 122 buildings, 17 built-up areas, 7 woods, 1 wetland.
- `security-reviewer` (T1, T2, T3, T6, T7, T8, T9): no high findings. Fixed with tests: work files checked value by
  value and tied to the thresholds and O-Rens commit; bad manifest/index fields give readable errors; tile byte cap;
  leftover temp files removed; the index reader checks vertex counts per shape; a padded block's position is tested.
  Not fixed (older than S3): `prep/requirements.txt` is not pinned, so pip-audit is not reproducible (parking lot).

**Your part after the code**: run `objects` on the 10 x 10 km trial package from S1 (a minute or two), send me the
printed counts, size and time, and look at the check image in `out/`.

**Cost**
- Tokens: medium to high. The largest prep story so far (two new modules, about 30 tests, line tracing written here
  because no new package is allowed). One session, plus one `security-reviewer` read.
- Your time: plan review (15 min), diff review (30 min), trial run and check image (15 min), full run (about 2 hours,
  unattended).

## S4 – iPad: map
- Import the package from Files, store it offline, show the Kort25 tiles in EPSG:25832 with the GPS position.

### S4 plan (approved by the product owner 2026-12-18)
Read: S0 app (`ipad/`), S0 results (GPS fine, 2 GB storage OK, screen lock stops GPS), S1 package layout and
manifest (`package.py`, `tilegrid.py`), the S2 and S3 package additions, threat model T1/T4/T5/T9.

**Getting the package onto the iPad: one file, not a folder**
A 100 x 100 km package is about 33,000 tile files. Moving that many files through the Files app (cable, iCloud,
OneDrive) is slow and fragile, and Safari on the iPad cannot reliably pick a whole folder. So the PC packs the race
package into **one file** and the iPad imports that one file.
- New prep command (offline, no key):
  `python -m bilo_observator pack --package packages\<name>` writes `packages\<name>.bilo` next to the folder.
- The file is a plain, uncompressed **tar** (PNG tiles are already compressed; tar can be opened with 7-Zip on the PC
  to look inside). Only fixed names go in (T2): `manifest.json`, `tiles/kort25_L<level>_<col>_<row>.png`, and when
  present `objects/index.json`, `objects/objects.bin` (S3) and `intersections/intersections.json` (S2). The S2 road
  work folder and any other file stay on the PC.
- Refuses an incomplete package (`complete: false`) with a clear message. Prints the file size and the time.
- Size limit 8 GB (ASSUMPTION - confirm; the real size comes from your first trial package).

**Import on the iPad**
- Button "Hent løbspakke" opens the Files picker; you pick the `.bilo` file.
- The file is copied in 8 MB steps into the app's own storage (OPFS, as in S0's test, from a Web Worker), with
  progress ("Henter ... 1,2 GB af 2,4 GB") and a free-space check first. The package stays one file in storage; the
  app makes a small list of where each tile sits in it (name, place, size), so a tile is read straight out of the
  big file. No unpacking of 33,000 files.
- Checks while importing (T1): every name must match the fixed names above; sizes and counts within limits; the
  manifest must be format 1, EPSG:25832 and complete; a broken or cut-off file gives a Danish message, and the old
  package (if any) is kept until the new one is fully in.
- One package at a time; importing a new one replaces the old one. "Slet løbspakke" frees the space (packages are
  kept 1-2 days, decision 2026-11-17). Asks the iPad to protect the storage from automatic deletion (as in S0).

**Map**
- OpenLayers 10.11.0 and proj4 2.23.0 (the stack in `CLAUDE.md`), **vendored now** into `ipad/vendor/` with their
  licence files and recorded SHA-256 sums, not loaded from a CDN: S4 is the story where the app must work offline,
  and the Content-Security-Policy can stay "own files only" (T4, T5). About 1.2 MB, cached by the service worker.
- The tile grid comes from the package's manifest (origin, 512 px, metres per pixel per level), so nothing about the
  grid is hard-coded in the app. Kort25 levels 0-5 are the map's zoom steps; tiles outside the area are blank.
- North up in S4. Turning the map with the driving direction is S5 (parking lot until then).

**GPS position**
- `watchPosition` with high accuracy (as in S0). The position is converted to EPSG:25832 with proj4.
- A blue dot with a circle for the accuracy. A reading older than 5 s or less accurate than 30 m is shown grey with
  the text "Usikker position" (T9, same thresholds as S0).
- The map follows the car. Moving the map by hand stops following; a "Følg bilen" button turns it back on, and
  after 2 minutes without touching the map it goes back to following the car by itself (product owner,
  2026-12-18). Tested with a faked clock in the browser run.
- The screen is kept on while the map is shown (S0 showed that a locked screen stops GPS), with a note if the iPad
  refuses.

**The S0 test screen** (ASSUMPTION - confirm)
The map becomes the main screen. The storage test from S0 is removed (it has done its job). The track recorder
("Optag tur" / "Gem tur") is kept in a small "Mere" panel next to the package info, because S6's test drive will
want tracks.

**Files**
| File | Change |
|---|---|
| `prep/src/bilo_observator/pack.py` (new) | Writes the `.bilo` tar from a complete package: fixed names only, size limit, temp file replaced on success. |
| `prep/src/bilo_observator/cli.py` | `pack` command (thin). |
| `prep/tests/test_s4_pack.py`, `test_s4_cli.py` (new) | See "Tests first". |
| `ipad/pkglib.js` (new) | Pure functions, no browser access: tar header reading, name and size checks, manifest check, tile grid from the manifest, tile name for a map tile, GPS reading quality, metres from lat/lon via proj4. |
| `ipad/package-worker.js` (new; replaces `storage-worker.js`) | Copies the picked file into OPFS in steps with progress, builds and stores the tile list, deletes a package. |
| `ipad/map.js` (new) | OpenLayers map with the package's tiles read from storage, GPS dot, accuracy circle, follow mode. |
| `ipad/index.html`, `app.js`, `style.css` | Map screen, "Mere" panel (package info, import, delete, track recorder); S0 storage test removed. |
| `ipad/vendor/` (new) | `ol.js`, `ol.css`, `proj4.js`, licences, `SHA256SUMS`. |
| `ipad/sw.js` | New files in the offline cache, cache version bumped. |
| `ipad/tests.html`, `tests.js` | Tests for `pkglib.js`, written first. |
| `tools/s4_demo_package.py` (new) | Makes a small fake package with numbered tiles (no map data, no network) for local screenshots. |
| `specs/02-stories.md`, `decisions.md`, `parking-lot.md` | Status, decisions, map turning (S5). |

**Tests first**
1. Pack (pytest): a complete package gives a tar with exactly the allowed names and the same bytes; an incomplete
   package is refused; unknown files and the S2 road folder are left out; nothing is written except the `.bilo`
   file; no temp file left after a failure; size limit enforced.
2. `pkglib.js` (browser test page): tar headers read right, including a cut-off file and a bad checksum; names
   outside the allowed list refused (also `../` and absolute paths); manifest check; tile name for each level from a
   hand-computed tile; GPS quality thresholds.
3. Coordinates (T9): lat/lon to EPSG:25832 against hand-checked points (e.g. a known UTM 32N point in Sjælland, to
   within 0.1 m), and a tile's corners against the S1 grid formula.
4. Local run in Chromium (Playwright): import the demo package, the map shows the right tiles at every level, a faked
   GPS position puts the dot on the right tile, a stale or inaccurate fix turns grey, a corrupt and a cut-off file
   give the Danish message and keep the old package, delete frees the space, reload works offline. Screenshots.
5. `pytest -q` full quick suite; `security-reviewer` for T1 (iPad import), T5, and a re-run of the earlier checks,
   as the threat model's review schedule says for S4.

**Status (2026-12-18): built, waiting for review and the iPad checklist.**
- Built as planned: `pack` command (`pack.py`), `pkglib.js`, `package-worker.js`, `map.js`, the map screen with the
  "Mere" panel, OpenLayers 10.11.0 and proj4 2.23.0 in `ipad/vendor/` (SHA-256 checked by a test, kept byte for
  byte by `.gitattributes`), follow mode with the 2-minute return, `tools/s4_demo_package.py` and
  `tools/s4_browser_check.js`. The S0 storage test is removed; the track recorder is in "Mere".
- Changes from the plan: the pack CLI tests are in `test_s4_pack.py` (no separate `test_s4_cli.py`); the map can
  always be zoomed out to level 5, also for a small area (the centre stays near the area); the status line says
  when the car is outside the package's area.
- Tests: `test_s4_pack.py` (36, with the security fixes), `test_ipad_publish.py` (vendored hashes, script list,
  offline cache), `ipad/tests.html` 28 passed. Full quick suite: 383 passed, 2 skipped. No slow tests in S4.
- Browser run (Chromium 1.63 Playwright, `tools/s4_browser_check.js`, 22 checks passed, screenshots in `out/s4/`):
  import of a 24 x 24 km demo package (2,057 numbered tiles, 22 MB); the GPS dot for Havdrup (55.55 N, 12.10 E)
  lies in tile L0 461/405 and L1 230/202 at the right spot inside the tile; zoom by hand from level 5 to past
  level 0; follow button after a touch, following again after 2 minutes (fake clock); stale and inaccurate fixes
  grey with "Usikker position"; outside the area; a wrong file and a cut-off file refused with the old package
  kept; a second import leaves one package; offline reload shows the map; delete removes every file; no console
  or CSP errors.
- `security-reviewer` (T1, T2, T4, T5, T6, T7, T8, T9): no high findings. Fixed with tests: the demo script only
  ever remakes `packages/s4-demo`; `pack` gives a readable error for a bad tile count, refuses links, checks every
  tile is a 512 x 512 PNG under O-Rens's cap and every part is under the iPad's limits; the iPad checks the same
  PNG header per tile, accepts only O-Rens's Kort25 grid and an area inside Denmark of at most 100 km; worker
  commands run one at a time; a good import always clears the other slot. Not fixed (parking lot): per-part
  checksums (needed before S5 uses objects), checking the limits before copying on the iPad.
- Not verified: anything on the real iPad (Safari, a several-GB file, real GPS) and real Kort25 tiles.

**Checklist for you on the iPad** (the acceptance)
1. On the PC: run S1's 10 x 10 km trial fetch (if not done yet), then `pack`; report the `.bilo` size.
2. Copy the file to the iPad (Files: cable, iCloud or OneDrive), open the app, "Hent løbspakke": report the time.
3. Flight mode on, close and reopen the app: the map is still there and zooms through all levels.
4. In the car inside the trial area: the dot follows the car on the right road; note anything off.
5. "Slet løbspakke" afterwards.

**Risks**
- Package size is still unknown (no S1 trial yet). If a full package is far over the 2 GB S0 tested, the import may
  hit the iPad's storage limit; the trial package shows it early. S4 does not shrink packages.
- Copying several GB on the iPad takes time (S0 wrote 2 GB without trouble, but did not report the time). While a
  file is imported the iPad needs room for both the file in Files and the copy (you can delete the Files copy after).
- Safari on iPad may treat a picked file of several GB differently from Chromium; only your iPad run shows it.
- OpenLayers is large (1 MB); it is loaded once and cached, so this costs nothing during a race.
- I cannot test on an iPad or with real Kort25 tiles: logic and screens are tested locally with fake tiles.

**Starting point (answered 2026-12-18)**: S1, S2 and S3 were merged into `master` first; S4 starts from it.

**Cost**
- Tokens: medium to high. The largest iPad story: a map library, an import path for very large files, about 25
  tests, and 8-10 browser screenshots. One session, plus one `security-reviewer` read.
- Your time: plan review (15 min), diff review (30 min), trial fetch and pack (15 min, if the trial is not done),
  iPad checklist (30 min plus a short drive).
- Batching: do the trial fetch, `objects`, `intersections` and `pack` in one sitting, so S1-S4 trial results come
  in one message.


## S5 – iPad: measurements
- Driving direction from the GPS track; metres since the last intersection or turn; the 3 nearest objects with
  angle (relative to the driving direction) and distance.

### S5 plan (approved by the product owner 2026-12-18, with map turning)
Read: the S5 story and overview (measurements 1 and 2), S0 GPS results, the S2 `intersections.json` format, the S3
`objects.bin` / `index.json` format (`objindex.py`), the S4 app (`app.js`, `map.js`, `pkglib.js`,
`package-worker.js`), threat model T4/T9, and the parking lot (per-part checksums "needed before S5", map turning).

**What the screen shows** (Danish, plain words; a panel on the map, right side in landscape, bottom in portrait)
```
Fra kryds          230 m          (or "Fra sving"; whichever came last)
Bygning            H 40°  ·  85 m
Skov               V 12°  · 140 m
Højdekurve         H 175° · 160 m
```
- Angles: left/right of straight ahead, 0-180°, "H" (højre) or "V" (venstre), as in the overview. 0° is "Ligeud",
  180° is "Bagud". Distances rounded to 5 m (GPS is ±3-6 m, S0). ASSUMPTION - confirm.
- The 3 objects are also marked on the map (a small ring and a thin line from the car), and the last intersection
  or turn as a small cross, so one can see what the numbers point at. ASSUMPTION - confirm.
- T9: when the GPS reading is unsure (older than 5 s or worse than 30 m, as S0/S4), every number turns grey with
  "Usikker position". Before the car has driven fast enough to know its direction: "Kør for at finde retningen"
  instead of angles (distances still shown).

**1. Driving direction**
- The GPS course (S0: median error 0.7° above 36 km/h, 2° at 18-36 km/h), used only above **10 km/h**; below that
  the last good direction is kept (S0's suggestion). ASSUMPTION - confirm.
- **North correction:** the GPS course is measured from true north, but the map grid (UTM 32N) has its own north.
  In Denmark they differ by -1° (west Jutland) to +5° (Bornholm), about +2.5° on Sjælland. The app turns the course
  into grid direction with proj4 before comparing it with directions on the map. Tested with hand-computed values.

**2. Metres since the last intersection or turn**
- Distance driven = sum of steps between sure GPS readings, counted only while GPS speed is above 2 km/h (so a
  parked car does not collect GPS jitter). A gap of more than 5 s (e.g. screen locked) makes the counter grey
  ("usikker") until the next intersection or turn.
- **Intersection passed:** the car comes within **20 m** of an S2 intersection point; the counter starts at the
  reading closest to it. A roundabout gives several points a few metres apart, so the counter simply starts again at
  each (S2 note in the parking lot); the number after leaving it is from the last exit. ASSUMPTION - confirm.
- **Turn:** the track's direction (from positions 20 m apart along the track, so it also works at low speed) changes
  by more than **30° within 50 m** of driving (overview's numbers). The counter starts at the middle of the turn.
  One bend counts once. ASSUMPTION - confirm.
- One number, labelled "Fra kryds" or "Fra sving" for whichever came last. (Both numbers at once, or a manual reset
  button, would be small extras; say if you want them.)

**3. The 3 nearest map objects**
- Read from `objects.bin` straight out of the stored package (as tiles are): the header and cell table once, then
  only the cells around the car (640 m cells; a small cache of about 50 cells). Searching ring by ring until the
  third object is certain; nothing further than 2 km. Every value is checked as S3's Python reader does (T1).
- Distance per S3's shapes: point = its centre; line = nearest point on the line; area = nearest corner
  (decision 2026-11-20). An object cut into several parts (cell edges) counts once, at its nearest part, so the
  3 rows are 3 different things. All types, any direction (decision 2026-11-20).
- Updated at each GPS reading (1 per second, S0); cost is a few cells per second.

**4. Checksums (parking lot from the S4 security review: "needed before S5 uses objects")**
- `pack` adds one last part to the `.bilo` file, `checksums.json`: a SHA-256 for every 8 MB piece of the file before
  it. The iPad already copies in 8 MB steps, so it checks each piece while copying with the iPad's built-in
  SHA-256 (no own crypto). A wrong piece refuses the package with "Filen er ikke hel. Kopiér den til iPad'en igen"
  and keeps the old one. This covers tiles, objects and intersections in one go.
- A `.bilo` from S4 without checksums is refused (make it again with `pack`). ASSUMPTION - confirm.

**5. Map turning (question 1)**: S4's map is north up; the parking lot has "S5: turn the map with the driving
direction". I suggest a button "Kør op / Nord op" (default "Kør op"), so the map turns like the angles. It is cheap
with OpenLayers. Without it the map stays north up and the panel works the same.

**Files**
| File | Change |
|---|---|
| `ipad/measure.js` (new) | Pure functions, no browser access: driving direction and north correction, distance driven, intersection passing, turn finding, nearest point on a line, nearest objects, angle and text format. |
| `ipad/objreader.js` (new) | Reads `objects.bin` / `index.json` from byte slices with S3's checks (JavaScript copy of `objindex.py`'s reader). |
| `ipad/pkglib.js`, `package-worker.js` | `checksums.json` allowed; pieces hashed and checked while copying; intersections loaded into a grid. |
| `ipad/map.js` | Markers for the 3 objects and the last intersection/turn; map turning. |
| `ipad/app.js`, `index.html`, `style.css` | The measurement panel; GPS readings passed to `measure.js`. |
| `ipad/sw.js` | New files in the offline cache, cache version bumped. |
| `ipad/tests.html`, `tests.js` | Tests for `measure.js` and `objreader.js`, written first. |
| `prep/src/bilo_observator/pack.py` + `prep/tests/test_s4_pack.py` | `checksums.json` written last; tests. |
| `prep/tests/test_s5_objects_js.py` (new) | Writes a small `objects.bin` with S3's Python writer into a test file the browser tests read, so the JS reader is checked against the real format. |
| `tools/s4_demo_package.py` | Demo package also gets a few intersections and objects (written with S2's/S3's own writers). |
| `tools/s5_browser_check.js` (new) | Drives a fake GPS track through the demo package and checks the numbers on screen. |
| `specs/02-stories.md`, `decisions.md`, `parking-lot.md` | Status, decisions. |

**Tests first** (hand-computed cases in EPSG:25832, T9)
1. Direction: course used above 10 km/h, kept below; north correction at three places (Esbjerg, Havdrup, Rønne)
   against values worked out by hand to 0.1°.
2. Angles: object straight ahead, 90° right, 90° left, behind, and across north (course 350°, object at 10°) give
   "Ligeud", "H 90°", "V 90°", "Bagud", "H 20°".
3. Distances: nearest point on a line (inside a segment and at an end), nearest corner, a point; an object in two
   cells counts once; the right 3 of 10 objects; the ring search finds an object in a neighbour cell that is nearer
   than one in the car's own cell.
4. Counter: straight 300 m road with an intersection at 100 m gives 200 m; a 90° turn gives a reset at the corner
   (±10 m); a gentle 20° bend gives none; a roundabout gives a reset; standing still with GPS jitter adds nothing;
   a 6 s gap greys it.
5. Objects reader: the file written by S3's Python writer reads back the same parts; cut-off, wrong magic,
   counts past the end and vertices out of the cell give a readable error.
6. Checksums: `pack` writes them (pytest); the iPad accepts a good file and refuses one with a changed byte in a
   tile and in `objects.bin` (browser run), keeping the old package.
7. Browser run (Playwright, like S4): a fake drive through the demo package; the panel shows the expected numbers at
   set points; markers on the map; unsure GPS greys everything; the map turns with the car. Screenshots.
8. `pytest -q` full quick suite, the S4 browser check still passes; `security-reviewer` for T1, T4, T9 before the
   merge (the threat model lists S5 under T4 and T9).

**Checklist for you on the iPad** (the acceptance, together with S4's checklist)
1. On the PC: `intersections`, `objects` and `pack` on the trial package (`pack` needs to run again for checksums).
2. Import it on the iPad.
3. Drive a known route of 10-15 minutes in the trial area with a few junctions, turns and a roundabout; record a
   track ("Mere" → "Optag tur") at the same time.
4. Report where the counter started at the wrong place or missed a junction, and whether the 3 objects and their
   angles look right. Put the track in `out/` on the PC (never committed, T4) so I can replay it if numbers are off.

**Risks**
- The 20 m / 30° / 50 m / 10 km/h numbers are first guesses; S6 is where they get tuned on real drives.
- A side road's intersection within 20 m on a parallel road could start the counter by mistake; the replayed track
  will show how often.
- "3 nearest" will often be contours and built-up corners (S3 note); removing types is S6 (decision 2026-11-20).
- Hashing several GB while importing adds time on the iPad (estimated seconds to a minute; your import reports it).
- I cannot drive: everything is tested with fake tracks; the real check is your drive.

**Cost**
- Tokens: medium. Two new pure-JS modules with about 30 browser tests, a small pack change, a demo-package extension,
  one browser run with 6-8 screenshots. One session, plus one `security-reviewer` read.
- Your time: plan review (15 min), diff review (30 min), PC re-run of `intersections`/`objects`/`pack` (10 min),
  one drive (30 min).
- Batching: do S4's iPad checklist and S5's drive in the same trip; report both in one message.

**Status (2026-12-18): built, waiting for review and a drive.**
- Built as planned: `checksums.json` in `pack` (`pack.py`), checked piece by piece while the iPad copies the file;
  `ipad/measure.js` (direction with north correction, counter, nearest objects), `ipad/objreader.js`, the panel,
  map marks (3 numbered objects with a line from the car, a cross at the last intersection or turn), app version
  0.3.0. Map turning was built and then taken out again: the map is always north up (product owner, 2026-12-18).
- Changes from the plan: the JS object reader is checked against S3's Python reader in the browser run (the
  demo's expected file), not by a pytest test file, because `ipad/` may only hold the app's own files;
  `tools/s5_demo_package.py` is a new script next to S4's instead of a change to it; without a GPS course
  (desktop browsers) the direction comes from the last 20 m of track; the import also decodes every object cell and
  reads the intersections, so a package with unreadable parts is refused at import ("kan ikke læses").
- Tests: `test_s5_checksums.py` (5) and the updated `test_s4_pack.py`, `test_ipad_publish.py`; `ipad/tests.html`
  59 passed (`node tools/ipad_tests.js`). Full quick suite: 392 passed, 2 skipped.
- Browser run (`tools/s5_browser_check.js`, 27 checks passed, screenshots in `out/s5/`): a package without
  checksums, a changed byte in a tile and in `objects.bin` refused; the app reads the same 9 object parts as S3's
  Python reader; a drive through the demo package: 100 m "Fra kryds" after the crossing and 300 m "Fra sving" after
  the turn, the 3 nearest objects with the angles and distances worked out in Python, the map stays north up,
  7 marks on the map; an inaccurate reading greys the panel. The S4 browser check
  still passes (its 22 MB package uses several checksum pieces).
- `security-reviewer` (T1, T4, T5, T9; T6-T8 for the diff): one high finding, fixed with a test: a direction kept
  from before a slow turn or a GPS gap is now shown grey with "Retningen er usikker". Fixed: a stale reading greys
  the map marks and the note too; a note when the package has no intersections; every object cell is decoded at
  import. Not fixed (parking lot): the panel near or outside the area edge, the message for a damaged manifest.
- Not verified: real GPS course and speed on the iPad (Chromium gives none), real Kort25 data, real drives.
- Changes after the first test (product owner, 2026-12-18; app 0.3.1): the nearest points are only recognisable
  places (point objects, area corners, line ends and bends, crossings of two lines), never contours, and never nearer
  than 20 m; the driven track is drawn behind the car while a tour is recorded. Tests: `ipad/tests.html` 63 passed;
  `tools/s5_browser_check.js` passed, with a stream crossing the path, a contour and a tree 14 m away in the demo.
- Round 2, step 1 (product owner, 2026-12-18; app 0.4.0; plan in the project files, `S5-changes-2-plan.md`): fixed
  scales 1:1.000-1:20.000 true to size, the 20 mm test line with correction, "Tidskontrol", whole metres, ring marks,
  GPS jumps not counted. Steps 2 (all map types, S7) and 3 (counter reset by things passed, next 5 junctions, S8) are
  their own stories. Tests: `ipad/tests.html` 67 passed; both browser checks passed.
- Security review before the merge (2026-12-19; app 0.4.1): H1 the time control showed missing metres as sure; now it is greyed with a note after a GPS gap, a jump or an app restart until "Tidskontrol" is pressed. L2 a correction may not leave 50-500 points per inch; L3 the stored time control is checked in `MEASURE.parseTimeControl`. L4 (Playwright version not pinned for the check tools) parked. Tests: `ipad/tests.html` 69 passed; both browser checks passed; pytest 392 passed.

## S8 – Counter from junctions and leaving the road; the next 5 junctions ahead
Plan approved by the product owner 2026-12-19 (`S7-S8-plan.md` in the project files; S8 first, S7 in its own thread).

**Acceptance criteria**
1. The counter starts again at road junctions (S2 intersections, as in S5) and where the car left the road; crossing
   paths, streams or hedges does not reset it, and turns no longer do (product owner, 2026-12-19). Coming back onto
   a road resets nothing. Label "Fra kryds" or "Fra vejen".
2. Left the road: more than 30 m from every road line for at least 30 m of driving; the counter starts at the last
   reading within 5 m of a road. ASSUMPTION - confirm.
3. A row "Kryds foran" shows the distance along the road to each of the next 5 junctions in the driving direction,
   e.g. "400 · 800 · 1.200 m". The car is on the nearest road within 20 m whose direction agrees within 45°; at
   each place where road lines meet the road goes on along the line most straight on; not further than 5 km.
   ASSUMPTION - confirm. Off the road: "–" and "Du er ikke på en vej."; an unsure direction greys the row.
4. The road lines go into the package as `roads/roads.bin` (written by `intersections` from the S2 road files, no new
   fetch; packed by `pack`), and are checked in full when the iPad imports the package. A package without them
   still works (no "Kryds foran" row, no "Fra vejen").

**Built (2026-12-19, app 0.5.0):** `prep/roadlines.py`, `ipad/roads.js`, the tracker and panel changes, the demo
drive. Tests: pytest 410 passed, 2 skipped; `ipad/tests.html` 79 passed; both browser checks passed (checkpoint 1
"Kryds foran 400 · 800 · 1.200 m", checkpoint 2 "Fra vejen 300 m" with "Du er ikke på en vej.").

**Security review (2026-12-19):** M1 a hostile but well-formed road file could freeze the app: now at most 50,000
road points per cell, no repeated points, every point within 50 km of the area, and a work cap on the look ahead.
M2 leaving the road during a GPS gap was shown as sure: an event before the end of a gap is now unsure. L1 the look
ahead stops where the road only goes on with a turn over 60° (ASSUMPTION - confirm). L3 the road file limit is
100 MiB and read without a copy. L4 the road file is written before the intersections. L5 non-finite points are left
out. L2 (bridges) parked. Tests after the fixes: pytest 420 passed, 2 skipped; `ipad/tests.html` 83 passed; both
browser checks passed.

**Your part:** run `intersections` again (no fetch and no key: the road files are already there), then `pack`,
import the new `.bilo` file, and drive.

**Risks, seen on the drive:** roundabouts and slip roads ("most straight on" may not be the road you take); dual
carriageways are two lines; a turn onto a field track right next to a road is seen only after 30 m.

## S6 – Test drive
- One drive on a known route; adjust thresholds and object types.

## S7 – More map types
- DTK50, DTK100, Vektor and Bilo-Kort's høje and lave målebordsblade next to DTK25, chosen in the iPad's top bar.

### S7 plan (approved by the product owner 2026-12-19; project files `s7/S7-plan.md`)
One file per map type next to the race package (answer 1); no separate storage test, the first real import of all
type files is the test (answer 2). Built before Bilo-Kort has the målebordsblade (product owner, 2026-12-19: "Er der
dele du kan kode nu imens vi venter?"); they are a small later step.

**Status (2026-12-19): built without the målebordsblade, waiting for review and a trial fetch.**
- PC: `maptypes.py` and the `maps` command (`maps --package P --types dtk50 dtk100 vektor`): tiles in
  `<package>/maps/<type>/<type>_L<level>_<col>_<row>.png` on S1's grid, levels 0-2 (DTK100: level 2, its own 5 m), in
  blocks of 4 x 4 tiles of the finest level: one 2,048 px request per block through Bilo-Kort's `fetch_area`, coarser
  levels made on the PC. Vektor: Bilo-Kort's `fetch_vector` per 10 km block plus 200 m, drawn per block with Bilo-Kort's
  own Vektor drawing (`vector_map.preview_image`, its "Original" groups), black and white. Manifest key `maps`.
  `pack` also writes `<package>.<type>.bilo` per complete type (`maptype.json`, tiles, checksums).
- Changes from the plan: a separate `maps` command for a complete package instead of `fetch --maps` (S1's `fetch`
  is unchanged); one "Hent løbspakke" button takes both the package and its map files (the app sees which it is); no
  "no map here" line (a blank area shows blank).
- iPad (app 0.6.0): map type buttons in the top bar when there is more than one type; the choice is remembered; place,
  scale and marks stay. A map file must belong to the stored package (its `created` and area); a map file before the
  package, another package's file, a cut-off file and a changed byte are refused. "Mere" lists the types with a delete
  button each. Importing the same package again keeps its map files; another package removes them. On a narrow
  (upright) screen the top bar takes two rows.
- Tests: `test_s7_maptypes.py`, `test_s7_cli.py`, `test_s7_pack.py`; full quick suite 452 passed, 2 skipped;
  `ipad/tests.html` 89 passed; browser checks S4, S5 and S7 (`tools/s7_browser_check.js`, 23 checks, screenshots in
  `out/s7/`) passed. No slow tests in S7.
- `security-reviewer` (T1-T9): no high or medium findings. Fixed with tests: L1 a package folder named like a type file
  is refused; L2 a `maps` folder that is a link is refused; L3 more map file checks in `ipad/tests.html`; L4 a broken
  fetch time in the manifest is not read. Parked: L5 tile places are not limited to the package area. `pip-audit` and
  `gitleaks` were not run (not installed here; no new dependencies).
- Not verified: real Datafordeler answers for DTK50 and DTK100, the Vektor drawing time for 100 x 100 km, real sizes,
  and anything on the iPad. Målebordsblade: not built.

**Step 2 (2026-12-19): målebordsblade and Vektor progress, built, waiting for review.**
- Bilo-Kort c427477 has the høje and lave målebordsblade (series `hoeje`, `lave`, 2.0 m per pixel, own WMS
  services). They are map types `hoeje` and `lave` (iPad: "Høje MB", "Lave MB"), levels 1-2 (2.5 and 5 m),
  fetched at 2.5 m. ASSUMPTION - confirm: no 1.25 m level, which would hold 2.5 times the scan's pixels.
  `prep/ORENS_COMMIT` moved to c427477.
- The trial run on the product owner's PC (10 x 10 km): DTK50 1:00 (25 blocks, 7.0 MB), DTK100 0:17 (4 blocks,
  1.7 MB); Vektor took about 15 minutes per 10 km block of GeoDanmark data, with no line printed meanwhile. Now
  Vektor fetches all its data first and prints a line at least every 20 s (block, layer, objects so far), then draws.
- New Bilo-Kort gives a wood's inner corner cut off at 45° (two half turns 5 m apart; `test_s3_find` failed): two
  neighbouring corners at most 5 px apart that each turn less than 60° are now one corner at their middle.
- Tests: full quick suite 457 passed, 2 skipped; `test_s3_slow.py` passed; `ipad/tests.html` 90 passed; browser checks
  S4, S5 and S7 (29 checks, all six types) passed. App 0.6.1.
- Product owner, 2026-12-19: Vektor fetches 3 vector blocks at a time (`VECTOR_PARALLEL`); the progress line says how
  many blocks are fetched; the first error stops the other blocks. Merged with S9 (app 0.7.1): iPad tests 98 passed,
  browser checks S4, S5 and S7 passed.

## S9 – Cleaner screen (GUI oprydning)
Product owner, 2026-12-19: the buttons at the top move to a panel at the right edge; the box in the lower left corner
gets much smaller; the distance since the last junction is a number beside the X on the map; each of the 3 map things
gets its direction and distance as text beside its ring; only the time control stays in the box. The junctions ahead
(S8) are numbers on the map beside each junction (answer 1); notes are one line above the time control, only while
there is one (answer 2).

### S9 plan (approved by the product owner 2026-12-19; project files `s9/S9-plan.md`)

**Acceptance criteria**
1. No top bar. A panel at the right edge holds the GPS status, the scales, the map types (when there is more than one),
   "Følg bilen" (when the map was moved by hand) and "Mere". The map stops at the panel, so the car is in the middle of
   the free map.
2. The counter ("Fra kryds"/"Fra vejen") is written beside the orange X, e.g. "350 m".
3. Each of the 3 map things has "45° · 320 m" beside its ring (no "H"/"V": product owner, 2026-12-19); the numbers 1-3 and the names go (the map symbol in the
   ring shows what it is; ASSUMPTION - confirm).
4. Each of the next 5 junctions ahead gets a small ring and its distance along the road, e.g. "400 m".
5. Labels go on the side of the mark away from the car; they never cover each other, a mark or the car (moved by a
   line, or to the mark's other side, when needed). Grey when the number is unsure, as before.
6. The box in the lower left corner only holds the time control on one line, its note, and the notes line.

**Status (2026-12-19): built, waiting for review and a drive.**
- iPad (app 0.7.0): `index.html`/`style.css` right panel (118 points) and the small box; `map.js` draws the labels;
  `measure.js` `awayFromCar`, `placeLabels`, `objectLabel`; `roads.js` `aheadAt` (the junctions ahead with their place).
  The labels are placed again when the scale changes.
- Tests: `ipad/tests.html` 96 passed (7 new for S9); browser checks S4, S5 and S7 passed; S5's check now reads the
  labels on the map (counter, junctions ahead, the 3 things, no overlap, grey when unsure, the panel upright);
  screenshots in `out/s5/` and `out/s7/`. Full quick suite 452 passed, 2 skipped (no prep change).
- Text sizes: 26 px counter, 20 px map things, 18 px junctions, with a white edge; to be checked on a drive.
- Security review (2026-12-19): no high or medium findings. Fixed with tests: L1 a stale reading greys every label
  (browser check); L2 a label with no free place is left out instead of drawn over another; L4 the names are taken
  when the objects are found and a failing look ahead no longer stops the labels. L3 (no "H"/"V" on a north-up map) is
  your decision; check on the drive that the side is clear when driving south.
