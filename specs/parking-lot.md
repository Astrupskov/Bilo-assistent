# Parking lot (ideas, not planned)

- Window-based prep app instead of the command line.
- Only objects ahead of the car; remove object types after testing.
- Magnetic or true north as alternatives to the driving direction.
- External GPS receiver if the iPad's GPS is not good enough.
- S4: a 100 x 100 km package is about 33,000 tile files; importing a folder that size through the Files app may be
  slow, so S4 may want the package as one file (e.g. an uncompressed archive). Noted while building S1.
- S3: railways share the road colours, so they are not map objects yet; a shape rule (like O-Rens's) could find them.
- S3: blocks could be found in parallel (one per CPU core) if the 2-3 hour objects run is too slow.
- `prep/requirements.txt` has no pinned versions, so a pip-audit result cannot be repeated (security review of S3).
- S3: the package's `fetch` refuses a folder with other names than manifest.json and tiles/, so re-running `fetch`
  after `objects` (or S2) is refused (noted by S2 too).
- S1/S2/S3: `fetch` refuses a package folder that holds other names than `manifest.json` and `tiles/`, and rewrites
  the manifest from scratch, so running `fetch` again after `intersections` (S2) or the objects (S3) is refused.
  Fix in one place after S2 and S3 are merged (allow their folders, keep their manifest keys). Noted while building S2.
- S4: the package's `intersections/roads/` folder (the fetched roads, PC only) is not needed on the iPad. Noted in S2.
- S5/S6: a roundabout or a dual-carriageway crossing gives several intersections a few metres apart (no merging,
  product owner 2026-12-10); S5 may want to show them as one. Noted in S2.
