# Decisions (product owner)

- 2026-11-17: personal use only, no App Store. The iPad has a SIM (GPS).
- 2026-11-17: race area 100 x 100 km at Kort25 1:25,000, kept 1-2 days, then deleted.
- 2026-11-17: the prep app is a separate app that reuses O-Rens's fetch module and colour classification.
- 2026-11-17: angles are relative to the car's driving direction.
- 2026-11-17: the two main rules: metres since the last road intersection or turn; angle and distance to the
  3 nearest objects. Checkpoints are dynamic (from the GPS position); preparation on the PC is fine.
- 2026-11-20: start with all object types and all directions; buildings and other areas use their nearest corner.
- 2026-11-20: test GeoDanmark road data for intersections.
- 2026-11-20: name: Bilo-observatør.
- 2026-11-20: development rules copied from O-Rens where they fit (workflow, threat model, security reviewer,
  secret hook, permissions); GUI, PyInstaller and test-user rules left out.
- 2026-11-20: S0 plan approved (`specs/02-stories.md`): the storage and GPS test is built into the real app,
  writes 100 MB steps to OPFS from a Web Worker, records tracks as CSV.
- 2026-11-20: GitHub repository `Astrupskov/Bilo-assistent` (public); GitHub Pages publishes `ipad/` from `master`.
  S0 is merged and pushed before the iPad test.
- 2026-12-10: S1 plan approved (`specs/02-stories.md`): the prep app lists a race area's tiles itself on O-Rens's
  grid (`tiles_for` stops at 120 tiles), fetches through `orens.fetch.fetch_tile` into a `TileCache` folder that
  never removes tiles, coarse levels first, and reuses O-Rens's key helper `orens.keystore.current_key()`.
- 2026-12-10: S3 plan approved (`specs/02-stories.md`): all object types from the Kort25 colour groups (O-Rens's Trees
  and Spot heights by shape, Building fill with grey buildings), found in blocks of 4 x 4 level-0 tiles; points,
  simplified lines and area corners (turn over 30°) in a fixed binary index with one 640 m cell per level-0 tile and
  one object number across block edges; built on O-Rens `0f9aee8`, like S2.
- 2026-12-10: S2 plan approved (`specs/02-stories.md`) with one change: nearby junctions are not joined (no 30 m
  merge); every point where 3 or more roads meet is its own intersection. Roads come from O-Rens's `fetch_vector`
  in blocks of at most 25 km; prep/ORENS_COMMIT moves to O-Rens master 0f9aee8.
- 2026-12-18: S1, S2 and S3 merged into `master` before S4 (their trial runs can still follow).
- 2026-12-18: S4 plan approved (`specs/02-stories.md`): the PC packs a race package into one `.bilo` file (plain
  tar, fixed names only) that the iPad imports from Files into its own storage; OpenLayers and proj4 are vendored;
  the map is north up; the map follows the car, and goes back to following it 2 minutes after the last touch.
- 2026-12-18 (S4, agent; confirm): the iPad accepts only O-Rens's Kort25 grid (origin 400000, 6420000; 1.25 m x
  2**level) and an area inside Denmark of at most 100 km per side; every tile must be a 512 x 512 PNG (PC and iPad).
- 2026-12-18 (S4, agent; confirm): GPS positions (WGS84) are converted as if ETRS89; the difference is under 1 m
  in Denmark. The map can be zoomed out to level 5 even for a small area.
- 2026-12-18 (S4, agent): Node 22 with Playwright 1.63 is used only by the agent's local check
  (`tools/s4_browser_check.js`); it is not part of the app or the prep app.
- 2026-12-18: S5 plan approved (`specs/02-stories.md`) with map turning: the map turns with the car by default,
  "Nord op" turns it back; `pack` adds SHA-256 checksums per 8 MiB piece and the iPad refuses a package without them.
- 2026-12-18 (S5, agent; confirm): the GPS course is turned from true north to the map grid's north (meridian
  convergence, -1° to +5° in Denmark); a kept direction is shown grey after a slow turn or a GPS gap; distances are
  rounded to 5 m; the counter shows "Fra kryds" or "Fra sving", whichever came last; a turn within 25 m of a passed
  intersection counts as that intersection.
- 2026-12-18: the map never turns; north is always up (product owner, after the S5 build). This replaces the map
  turning in the approved S5 plan; the angles are still relative to the driving direction.
- 2026-12-18 (product owner, after the first S5 test): the nearest points must be places one can find and identify:
  a point object, an area corner, a line's end or bend (over 30°), or where two lines cross; never a place in the
  middle of a line, and contours (Højdekurve) are never used. Points nearer than 20 m to the car are not shown.
  While a tour is recorded, the driven track is drawn on the map behind the car.
- 2026-12-18 (agent; confirm): the 20 m limit applies to each point, so a house whose nearest corner is 10 m away
  can still be shown by a corner 25 m away; a line end where S3 cut the line at a 640 m cell edge is not an end;
  a crossing is named after both lines ("Sti × Vandløb/grøft"); the track line stays on the map after "Stop
  optagelse" until the next recording starts.
- 2026-12-18 (product owner): the map has fixed scales 1:1.000, 1:2.000, 1:5.000, 1:10.000 and 1:20.000 (buttons in
  the top bar; no pinch or wheel zoom), true to size on the screen, checked with a 20 mm test line in "Mere";
  a "Tidskontrol" button restarts metres driven and minutes; distances in whole metres; the 3 points get a ring
  with the number beside it and a thin line from the car.
- 2026-12-18 (agent; confirm): 132 screen points per inch is assumed (iPad, iPad Air, iPad Pro) until corrected with
  the test line; the chosen scale, the correction and the time control are kept on the iPad between app starts;
  a GPS step faster than 250 km/h is a jump, not driving: it is not counted and makes the counter unsure.
- 2026-12-19 (product owner): the "since" counter (story S8) starts again only at road junctions and when the car
  leaves a road; crossing other map lines (paths, streams, hedges) does not reset it, and the turn rule goes away.
- 2026-12-19 (product owner): S8 is built before S7; S7 (all 6 map types) is planned in its own thread and built only
  when Bilo-Kort has the målebordsblade.
- 2026-12-19 (agent; confirm): S8 thresholds: on a road within 20 m and 45°; off the road after more than 30 m from
  every road for 30 m of driving, counted from the last reading within 5 m of a road; junctions ahead follow the
  line most straight on, at most 5 junctions and 5 km. The road lines are written by `intersections` (not `pack`), so
  `pack` stays a plain packer; re-running `intersections` needs no fetch and no key.
- 2026-12-19 (agent; confirm): after the S8 security review, the look ahead stops where the road only goes on with a
  turn sharper than 60° (the car's road ends there); the road file is at most 100 MiB.
- 2026-12-19 (product owner): S7 plan approved: one .bilo file per extra map type; no separate iPad storage test, the
  first real import is the test. Build what does not need the målebordsblade now.
- 2026-12-19 (agent; confirm): S7 map types get levels 0-2 (1.25-5 m; DTK100 only its own 5 m), fetched in 2,048 px
  blocks with the coarser levels made on the PC; Vektor is Bilo-Kort's black-and-white "Original"; a `maps` command adds
  the types to a complete package; the same "Hent løbspakke" button takes the map files.
- 2026-12-19 (agent; confirm): høje and lave målebordsblade at levels 1-2 (2.5 and 5 m, fetched at 2.5 m from their
  2.0 m scans); on the iPad "Høje MB" and "Lave MB" (Bilo-Kort's short names).
- 2026-12-19 (agent; confirm): with Bilo-Kort c427477, two corners at most 5 px apart that each turn less than 60° are
  one corner (a 45° cut-off corner), so a wood's inner corner counts once.

- 2026-12-19 (product owner): standard for every package: `pack` always copies every `.bilo` file it writes (the
  package and each map type file) to `<OneDrive>\Bilo-Assistent`; the product owner sets that folder to download on
  the iPad. `--onedrive FOLDER` picks another folder, `--no-onedrive` skips the copy. The copy goes to the product
  owner's own OneDrive only; the package holds map data, no key and no location.
- 2026-12-19 (product owner): S9 cleaner screen: buttons in a panel at the right edge; counter, map things and the
  junctions ahead are numbers on the map beside their marks; the box holds only the time control; notes as one line
  above it while there is one.
- 2026-12-19 (agent; confirm): S9 map things show direction and distance only (no name, no number 1-3); labels on the
  side away from the car, moved by a line or to the mark's other side to keep clear of other labels, marks and the car.
- 2026-12-19 (product owner): S9 the angle beside a ring has no "H"/"V" ("45° · 320 m"); "Ligeud" and "Bagud" stay.
- 2026-12-19 (product owner): S7 Vektor fetches 3 vector blocks (10 km) of GeoDanmark data at the same time; each block
  is still one request at a time. The wait is the server (about 15 minutes per block, 5 % CPU).
