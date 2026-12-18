# Stories (build order)

| # | Story | Part | Status |
|---|---|---|---|
| S0 | iPad test: offline storage, GPS speed and driving direction | ipad | iPad test done, waiting for review |
| S1 | Fetch the map tiles for a 100 x 100 km area into a race package | prep | not started |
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
