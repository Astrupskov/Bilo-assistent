# Bilo-observatør – overview

## Purpose
A navigation aid for *bilorientering* (car orienteering) on an iPad. Before a race the PC prepares a **race package**
for the race area; during the race the iPad shows, from its own GPS, where the car is on an offline Kort25 map and
live measurements to things on the map.

## User
The product owner only. Personal use: no App Store, no other users, no distribution.

## Device
iPad with SIM (cellular), so it has a real GPS chip (product owner, 2026-11-17).

## Race package (PC prep app, `prep/`)
- Area: **100 x 100 km**, chosen before the race. Map: **Kort25 (1:25,000)** from Datafordeler (`dtk25`), through
  O-Rens's tile grid (512 px tiles, levels 0-5, native 1.25 m/px).
- Kept on the iPad for **1-2 days**, then deleted (product owner, 2026-11-17).
- Contents: map tiles, road intersections, map objects, a manifest.
- Built by a **separate app** that reuses O-Rens's fetch module and colour classification (product owner, 2026-11-17).
- Estimated size **1-3 GB** and **about 25,000-33,000 map requests** (several hours). ASSUMPTION - confirm (S1 measures it).

## Live measurements (iPad app, `ipad/`)
1. **Metres since the last road intersection or turn** – always shown (product owner, 2026-11-17).
   - Intersections from **GeoDanmark road centre lines** (`Vejmidte`, Datafordeler WFS, same key); to be tested
     (product owner, 2026-11-20).
   - Turns from the GPS track: direction change of more than about 30° within about 50 m. ASSUMPTION - confirm.
   - Expected accuracy about ±10-20 m (iPad GPS about 5 m).
2. **Angle and distance to the 3 nearest map objects** (product owner, 2026-11-17).
   - **All object types first**; types are removed later after testing (product owner, 2026-11-20).
   - **Any direction**, not only ahead (product owner, 2026-11-20).
   - Points (Trægruppe, Kilde): their centre. Lines (hedges, streams, paths, contours, boundaries): nearest point on
     the line. Areas, e.g. buildings and forest: **nearest corner** (product owner, 2026-11-20).
   - A corner is where the outline turns by more than about 30° after smoothing small steps. ASSUMPTION - confirm.
   - Levende hegn and Trægruppe share a colour; they are told apart by shape (dot or line). ASSUMPTION - confirm.
- **Angles are relative to the car's driving direction** (product owner, 2026-11-17), taken from the GPS course,
  not the compass. Shown as left/right of straight ahead, e.g. "H 40° · 230 m". When the car stops, the last driving
  direction is kept. ASSUMPTION - confirm (format and standstill behaviour).

## Technical choices
- iPad app is a web app (PWA) saved to the home screen, hosted on GitHub Pages. ASSUMPTION - confirm.
- The race package reaches the iPad through the product owner's own OneDrive: `pack` copies every `.bilo` file to
  `<OneDrive>\Bilo-Assistent`, which the iPad keeps downloaded; the app imports it from Files (product owner,
  2026-12-19). It is never published anywhere else.
- The prep app starts as a command-line tool; a window-based app may come later. ASSUMPTION - confirm.

## Out of scope (for now)
App Store, other users, other map series than Kort25, magnetic or true north, compass heading.

## Open questions
- Does Safari on the iPad keep about 2 GB offline in a home-screen web app? (S0)
- Datafordeler terms for fetching about 30,000 tiles for one area. (S1)
- DASU rule book: is a GPS device allowed in the car during a race?
