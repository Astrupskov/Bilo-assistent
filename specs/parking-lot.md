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
- S4 security review: `pack` should write a SHA-256 per part, and the iPad should check them, at least for
  `objects.bin` and `intersections.json`, before S5 uses them (a bit flip in transfer would give wrong angles).
- S4 security review: the iPad could read the tar's headers from the picked file before copying it, so a package
  over a limit is refused before gigabytes are copied (`pack` already refuses such packages).
- S4 security review: the package worker and the service worker get no CSP from GitHub Pages (only the page has
  one); they hold no network code (tested), but a header-based CSP is not possible on Pages.
- S5: turn the map with the driving direction (S4 is north up).
- S5 security review: grey the object rows when the car is outside, or within 2 km of the edge of, the package area
  (nearer objects outside the area are not in the package).
- S5 security review: a bit flip in the manifest, a tar header or `checksums.json` gives "make it again on the PC"
  instead of "copy it again"; the package is still refused.
- S5 security review: the demo package scripts remove and remake their own fixed folder under `packages/` (S4
  pattern); the product owner may want them to refuse instead.
- S5: in "Drej med bilen" mode the car could sit lower on the screen, so more of the road ahead is shown.
- S5/S6: both counters at once (since intersection and since turn), or a manual reset button.

- Check tools (security review L4, 2026-12-19): record the Playwright version the browser checks were run with.
- S8 (security review L2, 2026-12-19): the road file has no heights, so a bridge over a road may count a junction on
  the road below as a junction ahead. Carry a level per line if the drive shows it.
- S7 (security review L5, 2026-12-19): the iPad does not check that a map file's tiles lie in the package's area
  (the main package has the same gap since S4).
- S7: høje and lave målebordsblade, when they are on Bilo-Kort's master.

