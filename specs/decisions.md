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
