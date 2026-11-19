# Stories (build order)

| # | Story | Part | Status |
|---|---|---|---|
| S0 | iPad test: offline storage, GPS speed and driving direction | ipad | not started |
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
