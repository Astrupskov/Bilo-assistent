"use strict";

// S5: the live measurements, as pure functions with no browser access (tested by tests.html, T9).
// Everything is in EPSG:25832 metres (the map grid). Directions are degrees clockwise from grid north.
//
// 1. Driving direction: the GPS course above COURSE_MIN_KMH, turned from true north to grid north; below it the
//    last good direction is kept (S0 results). Without a GPS course, the direction of the last DIR_CHORD_M of track.
// 2. Metres since the last road intersection (S2 points, passed within PASS_RADIUS_M) or since the car left the road
//    (S8, with the package's road lines: ROADS.C.OFF_ROAD_M). Turns no longer reset it (product owner, 2026-12-19);
//    a turn (the track's direction changes by more than TURN_DEG within TURN_WINDOW_M) only makes a kept driving
//    direction unsure.
// 3. The 3 nearest landmarks on the map objects (S3 parts): a point object, an area corner, a line's end or bend,
//    or where two lines cross; never a contour, never nearer than 20 m; an object counts once.

(function (root) {
  const C = {
    COURSE_MIN_KMH: 10,     // ASSUMPTION - confirm (S0: course error 6° at 7-18 km/h, unusable below 7)
    MOVE_MIN_KMH: 2,        // below this the car stands still: GPS jitter is not counted as driving
    GAP_MS: 5000,
    JUMP_KMH: 250,          // a step faster than this is a GPS jump, not driving: not counted, and seen as a gap
    PASS_RADIUS_M: 20,      // ASSUMPTION - confirm: an intersection counts when the car comes this close
    PASS_FORGET_M: 40,      // a passed intersection can count again once the car is this far from it
    TURN_DEG: 30,           // overview: a turn is a direction change of more than 30° ...
    TURN_WINDOW_M: 50,      // ... within 50 m of driving
    DIR_CHORD_M: 20,        // the track's direction is taken over this much driving (works at low speed too)
    CORNER_ARM_M: 15,       // a turn's place: the track point with the sharpest bend over +-15 m
    TURN_SETTLE_M: 20,      // driving after a turn is first seen, before its place is fixed
    KEEP_TRACK_M: 300,      // track kept for the turn finder
    OBJECTS: 3,
    OBJECT_MAX_M: 2000,     // objects further away are not looked for
    OBJECT_MIN_M: 20,       // product owner, 2026-12-18: nearer points are not shown
    NEVER_TYPES: ["Højdekurve"],   // product owner, 2026-12-18: contours are never used
    BEND_DEG: 30,           // a bend in a line that counts as a landmark (as S3's area corners)
    LEFT_AT_M: 5,           // S8: the place where the car left the road is its last reading this close to a road
    ROUND_M: 1,             // distances shown to 1 m (product owner, 2026-12-18; GPS itself is +-3-6 m, S0)
    MAX_INTERSECTIONS: 2000000,
  };

  const RAD = Math.PI / 180;

  function isNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  // Degrees to the range (-180, 180].
  function wrap180(d) {
    let r = ((d % 360) + 360) % 360;
    if (r > 180) r -= 360;
    return r;
  }

  function wrap360(d) {
    return ((d % 360) + 360) % 360;
  }

  function dist(a, b) {
    return Math.hypot(b[0] - a[0], b[1] - a[1]);
  }

  // Grid bearing from a to b, degrees clockwise from grid north.
  function bearing(a, b) {
    return wrap360(Math.atan2(b[0] - a[0], b[1] - a[1]) / RAD);
  }

  // Meridian convergence: how many degrees grid north (UTM 32N) lies east of true north at a place. A GPS course
  // (from true north) becomes a grid direction by subtracting it. Worked out from proj4 itself, so it is the same
  // projection the map uses.
  function convergence(proj4, utm, lat, lon) {
    const a = proj4("EPSG:4326", utm, [lon, lat]);
    const b = proj4("EPSG:4326", utm, [lon, lat + 0.001]);
    return -wrap180(bearing(a, b));
  }

  function gridCourse(trueCourse, gamma) {
    return wrap360(trueCourse - gamma);
  }

  // Angle of a target relative to the driving direction: (-180, 180], positive to the right.
  function relative(heading, targetBearing) {
    return wrap180(targetBearing - heading);
  }

  function angleText(rel) {
    const r = Math.round(rel);
    if (r === 0) return "Ligeud";
    if (Math.abs(r) >= 180) return "Bagud";
    return r > 0 ? `H ${r}°` : `V ${-r}°`;
  }

  function roundDist(m) {
    return Math.round(m / C.ROUND_M) * C.ROUND_M;
  }

  // Whole numbers with a Danish thousands point: 12345 -> "12.345".
  function thousands(n) {
    const s = String(Math.round(n));
    return s.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function distText(m) {
    return `${thousands(roundDist(m))} m`;
  }

  // S8: "140 · 385 · 1.105 m" for the junctions ahead; "–" when there are none.
  function aheadText(list) {
    return list && list.length ? `${list.map((m) => thousands(roundDist(m))).join(" · ")} m` : "–";
  }

  // ---------- geometry ----------

  // The nearest point to p on the segment a-b: [point, distance].
  function nearestOnSegment(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const len2 = dx * dx + dy * dy;
    let t = len2 > 0 ? ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2 : 0;
    t = Math.max(0, Math.min(1, t));
    const q = [a[0] + t * dx, a[1] + t * dy];
    return [q, dist(p, q)];
  }

  const POINT = 0, LINE = 1, CORNERS = 2;

  // A part: {object, type, shape, xy: [[x, y], ...]}. Returns {d, at} for the nearest place on it.
  function partDistance(part, p) {
    const v = part.xy;
    let best = null;
    if (part.shape === LINE) {
      for (let k = 0; k + 1 < v.length; k++) {
        const [q, d] = nearestOnSegment(p, v[k], v[k + 1]);
        if (!best || d < best.d) best = { d, at: q };
      }
    } else {
      for (const q of v) {
        const d = dist(p, q);
        if (!best || d < best.d) best = { d, at: [q[0], q[1]] };
      }
    }
    return best;
  }

  // ---------- landmarks: the places on the map objects that can be found and recognised in the terrain ----------
  //
  // Product owner, 2026-12-18 (after the first test of S5): the nearest points must be places one can find and
  // identify outside: a point object (Trægruppe, Kote, Kilde), a corner of an area, the end or a bend of a line, or
  // where two lines cross. Never a place in the middle of a line, and never a contour (Højdekurve). Points nearer
  // than MIN_M to the car are not shown.

  // Is the vertex on the edge of its cell? Then it is where S3 cut the line at a cell edge, not a real end.
  function onCellEdge(q, sw, cell) {
    const e = 0.05;
    return q[0] - sw[0] < e || sw[0] + cell - q[0] < e || q[1] - sw[1] < e || sw[1] + cell - q[1] < e;
  }

  // Where segment a-b crosses segment c-d (not at their ends), or null.
  function segmentCrossing(a, b, c, d) {
    const r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]];
    const den = r[0] * s[1] - r[1] * s[0];
    if (Math.abs(den) < 1e-9) return null;
    const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den;
    const u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
    if (t <= 0 || t >= 1 || u <= 0 || u >= 1) return null;
    return [a[0] + t * r[0], a[1] + t * r[1]];
  }

  function bbox(v) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const q of v) {
      x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); x1 = Math.max(x1, q[0]); y1 = Math.max(y1, q[1]);
    }
    return [x0, y0, x1, y1];
  }

  // The landmarks of one cell's parts. types: the type names (index.json); sw: the cell's south-west corner; cell:
  // its size in metres. Returns [{key, types: [type, ...], at: [x, y]}]; key is the same for every landmark of one
  // object ("o<number>"), and "x<a>_<b>" for a crossing of objects a and b.
  function landmarks(parts, types, sw, cell) {
    const never = new Set(C.NEVER_TYPES);
    const out = [];
    const lines = [];
    for (const part of parts) {
      if (never.has(types[part.type])) continue;
      const v = part.xy;
      const key = `o${part.object}`;
      const add = (q) => out.push({ key, types: [part.type], at: [q[0], q[1]] });
      if (part.shape !== LINE) {
        for (const q of v) add(q);
        continue;
      }
      if (!onCellEdge(v[0], sw, cell)) add(v[0]);
      if (!onCellEdge(v[v.length - 1], sw, cell)) add(v[v.length - 1]);
      for (let k = 1; k + 1 < v.length; k++) {
        const turn = Math.abs(wrap180(bearing(v[k], v[k + 1]) - bearing(v[k - 1], v[k])));
        if (turn > C.BEND_DEG) add(v[k]);
      }
      lines.push({ part, box: bbox(v) });
    }
    // Where two different line objects cross.
    for (let a = 0; a < lines.length; a++) {
      for (let b = a + 1; b < lines.length; b++) {
        const A = lines[a], B = lines[b];
        if (A.part.object === B.part.object) continue;
        if (A.box[2] < B.box[0] || B.box[2] < A.box[0] || A.box[3] < B.box[1] || B.box[3] < A.box[1]) continue;
        const va = A.part.xy, vb = B.part.xy;
        for (let i = 0; i + 1 < va.length; i++) {
          for (let j = 0; j + 1 < vb.length; j++) {
            const q = segmentCrossing(va[i], va[i + 1], vb[j], vb[j + 1]);
            if (!q) continue;
            const [lo, hi] = A.part.object < B.part.object ? [A.part, B.part] : [B.part, A.part];
            out.push({ key: `x${lo.object}_${hi.object}_${Math.round(q[0])}_${Math.round(q[1])}`,
              types: [lo.type, hi.type], at: q });
          }
        }
      }
    }
    return out;
  }

  // The n nearest landmarks of different objects, at least minM and at most maxM from p: [{key, types, d, at}].
  function nearestLandmarks(cands, p, n, minM, maxM) {
    const byKey = new Map();
    for (const c of cands) {
      const d = dist(p, c.at);
      if (d < minM || d > maxM) continue;
      const old = byKey.get(c.key);
      if (!old || d < old.d) byKey.set(c.key, { key: c.key, types: c.types, d, at: c.at });
    }
    return [...byKey.values()].sort((a, b) => a.d - b.d || (a.key < b.key ? -1 : 1)).slice(0, n);
  }

  // Ring search over the object cells (S3: 640 m, one per level-0 tile). grid: {col0, row0, cols, rows, cell,
  // origin}. getCell(i, j) gives the cell's landmarks, or undefined when it is not read yet. Returns
  // {objects, missing}: when missing is not empty, read those cells and search again.
  function cellOf(grid, p) {
    return [Math.floor((p[0] - grid.origin[0]) / grid.cell) - grid.col0,
      Math.floor((grid.origin[1] - p[1]) / grid.cell) - grid.row0];
  }

  function searchObjects(grid, getCell, p, n, maxM, minM) {
    const [ci, cj] = cellOf(grid, p);
    // Distance from p to the edges of its own cell (west, east, north, south).
    const x0 = grid.origin[0] + (grid.col0 + ci) * grid.cell;
    const y1 = grid.origin[1] - (grid.row0 + cj) * grid.cell;
    const inner = Math.min(p[0] - x0, x0 + grid.cell - p[0], y1 - p[1], p[1] - (y1 - grid.cell));
    const cands = [];
    const missing = [];
    let found = [];
    for (let k = 0; ; k++) {
      for (let j = cj - k; j <= cj + k; j++) {
        for (let i = ci - k; i <= ci + k; i++) {
          if (Math.max(Math.abs(i - ci), Math.abs(j - cj)) !== k) continue;
          if (i < 0 || j < 0 || i >= grid.cols || j >= grid.rows) continue;
          const cell = getCell(i, j);
          if (cell === undefined) missing.push([i, j]);
          else for (const c of cell) cands.push(c);
        }
      }
      // Every cell not searched yet is at least this far away.
      const reach = inner + k * grid.cell;
      found = nearestLandmarks(cands, p, n, minM || 0, maxM);
      const coversGrid = ci - k <= 0 && cj - k <= 0 && ci + k >= grid.cols - 1 && cj + k >= grid.rows - 1;
      if ((found.length >= n && found[n - 1].d <= reach) || reach >= maxM || coversGrid || k > 64) break;
    }
    return { objects: found, missing };
  }

  // The name shown for a landmark: the type, or both types where two lines cross ("Sti × Vandløb/grøft").
  function landmarkName(types, typeNames) {
    return types.map((t) => typeNames[t] || "Kortting").join(" × ");
  }

  // ---------- intersections (S2) ----------

  // intersections.json: {format: 1, crs, area, count, points: [[east, north, arms], ...]}. Checked value by value
  // (T1); a bad file gives an Error with code BAD_INTERSECTIONS.
  class Intersections {
    constructor(doc, area) {
      const bad = (why) => {
        const e = new Error(`intersections: ${why}`);
        e.code = "BAD_INTERSECTIONS";
        throw e;
      };
      if (!doc || typeof doc !== "object" || doc.format !== 1 || doc.crs !== "EPSG:25832") bad("format");
      const pts = doc.points;
      if (!Array.isArray(pts) || pts.length > C.MAX_INTERSECTIONS || doc.count !== pts.length) bad("points");
      const m = 1000;
      this.cell = 100;
      this.cells = new Map();
      this.count = pts.length;
      for (let k = 0; k < pts.length; k++) {
        const q = pts[k];
        if (!Array.isArray(q) || q.length !== 3 || !isNum(q[0]) || !isNum(q[1]) || !Number.isInteger(q[2]) ||
            q[2] < 3 || q[2] > 64) bad(`point ${k}`);
        if (area && (q[0] < area[0] - m || q[0] > area[2] + m || q[1] < area[1] - m || q[1] > area[3] + m)) {
          bad(`point ${k} outside the area`);
        }
        const key = this.key(Math.floor(q[0] / this.cell), Math.floor(q[1] / this.cell));
        let list = this.cells.get(key);
        if (!list) this.cells.set(key, (list = []));
        list.push({ id: k, xy: [q[0], q[1]], arms: q[2] });
      }
    }

    key(i, j) {
      return `${i}_${j}`;
    }

    // The nearest intersection within r metres of p: {id, xy, arms, d}, or null.
    nearest(p, r) {
      const i0 = Math.floor((p[0] - r) / this.cell), i1 = Math.floor((p[0] + r) / this.cell);
      const j0 = Math.floor((p[1] - r) / this.cell), j1 = Math.floor((p[1] + r) / this.cell);
      let best = null;
      for (let i = i0; i <= i1; i++) {
        for (let j = j0; j <= j1; j++) {
          for (const q of this.cells.get(this.key(i, j)) || []) {
            const d = dist(p, q.xy);
            if (d <= r && (!best || d < best.d)) best = { id: q.id, xy: q.xy, arms: q.arms, d };
          }
        }
      }
      return best;
    }
  }

  // ---------- the tracker: driving direction and metres since the last intersection or turn ----------

  // update(fix) with fix = {t (ms), xy, speed (m/s or null), course (grid degrees or null), sure}.
  // state() = {heading, headingKnown, headingSure, since, sinceKind ("kryds" | "vej" | null), sinceSure,
  // event: {xy, kind}, offRoad, driven, breaks}. roads: a ROADS.Roads or null (an older package has none).
  class Tracker {
    constructor(intersections, roads) {
      this.ix = intersections || null;
      this.roads = roads || null;
      this.lastOnRoad = null;     // S8: s of the last reading within OFF_ROAD_M of a road
      this.lastClose = null;      // S8: s of the last reading within LEFT_AT_M of a road
      this.offRoad = false;
      this.turn = null;           // the last turn found: {s, xy} (makes a kept direction unsure; resets nothing)
      this.s = 0;                 // metres driven
      this.breaks = 0;            // GPS gaps and jumps so far: metres may be missing
      this.track = [];            // [{s, xy}] while moving
      this.last = null;           // last sure fix used: {t, xy}
      this.heading = null;
      this.headingS = 0;          // s when the direction was last measured
      this.headingGap = false;    // a gap of more than GAP_MS since then
      this.event = null;          // {s, xy, kind, sure}
      this.candidate = null;      // intersection being passed: {id, xy, d, s, at}
      this.passed = new Map();    // id -> xy of intersections already counted
      this.turnSeenAt = null;     // s where a turn was first seen, waiting TURN_SETTLE_M before its place is fixed
      this.noTurnBefore = 0;      // the turn finder looks only at track after this s
      this.gapS = null;           // s at the end of the last GPS gap or jump: an event before it is unsure
    }

    // The track point at distance s along it (linear between points), or null outside the kept track.
    pointAt(s) {
      const tr = this.track;
      if (!tr.length || s < tr[0].s || s > tr[tr.length - 1].s) return null;
      let lo = 0, hi = tr.length - 1;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (tr[mid].s <= s) lo = mid; else hi = mid;
      }
      const a = tr[lo], b = tr[hi];
      if (b.s === a.s) return a.xy;
      const t = (s - a.s) / (b.s - a.s);
      return [a.xy[0] + t * (b.xy[0] - a.xy[0]), a.xy[1] + t * (b.xy[1] - a.xy[1])];
    }

    // Track direction over the chord ending at s.
    dirAt(s) {
      const a = this.pointAt(s - C.DIR_CHORD_M), b = this.pointAt(s);
      return a && b && dist(a, b) > C.DIR_CHORD_M / 4 ? bearing(a, b) : null;
    }

    // The distance along the kept track where it comes nearest to xy (between GPS readings, not only at them).
    sNearest(xy) {
      const tr = this.track;
      let best = null;
      for (let k = 0; k + 1 < tr.length; k++) {
        const [q, d] = nearestOnSegment(xy, tr[k].xy, tr[k + 1].xy);
        if (!best || d < best.d) best = { d, s: tr[k].s + dist(tr[k].xy, q) };
      }
      return best ? best.s : null;
    }

    bendAt(s) {
      const a = this.pointAt(s - C.CORNER_ARM_M), m = this.pointAt(s), b = this.pointAt(s + C.CORNER_ARM_M);
      if (!a || !m || !b || dist(a, m) < 1 || dist(m, b) < 1) return 0;
      return Math.abs(wrap180(bearing(m, b) - bearing(a, m)));
    }

    setEvent(s, xy, kind) {
      if (this.event && this.event.s > s) return;
      this.event = { s, xy, kind };
    }

    passIntersections(xy) {
      if (!this.ix) return;
      for (const [id, q] of this.passed) if (dist(xy, q) > C.PASS_FORGET_M) this.passed.delete(id);
      let near = this.ix.nearest(xy, C.PASS_RADIUS_M);
      if (near && this.passed.has(near.id)) near = null;
      const c = this.candidate;
      if (c && (!near || near.id !== c.id || near.d > c.d + C.ROUND_M)) {
        this.passed.set(c.id, c.xy);
        const at = this.sNearest(c.xy);
        this.setEvent(at !== null && Math.abs(at - c.s) <= C.PASS_RADIUS_M ? at : c.s, c.xy, "kryds");
        this.candidate = null;
        if (near && near.id === c.id) near = null;
      }
      if (near && (!this.candidate || near.d < this.candidate.d)) {
        this.candidate = { id: near.id, xy: near.xy, d: near.d, s: this.s };
      }
    }

    findTurns() {
      const s = this.s;
      if (this.turnSeenAt === null) {
        if (s - C.TURN_WINDOW_M - C.DIR_CHORD_M < this.noTurnBefore) return;
        const now = this.dirAt(s), back = this.dirAt(s - C.TURN_WINDOW_M);
        if (now === null || back === null || Math.abs(wrap180(now - back)) <= C.TURN_DEG) return;
        this.turnSeenAt = s;
      }
      if (s < this.turnSeenAt + C.TURN_SETTLE_M) return;
      // The turn's place: the sharpest bend between the start of the window and now.
      const from = Math.max(this.noTurnBefore, this.turnSeenAt - C.TURN_WINDOW_M - C.DIR_CHORD_M) + C.CORNER_ARM_M;
      const to = s - C.CORNER_ARM_M;
      let best = null;
      for (let q = from; q <= to; q += 1) {
        const b = this.bendAt(q);
        if (!best || b > best.b) best = { q, b };
      }
      this.turnSeenAt = null;
      this.noTurnBefore = s;
      if (!best) return;
      this.turn = { s: best.q, xy: this.pointAt(best.q) };
    }

    // S8: the car has left the road when it has been more than OFF_ROAD_M from every road for OFF_ROAD_AFTER_M of
    // driving; the counter then starts at its last reading close to the road. Coming back onto a road resets nothing.
    checkRoad(xy) {
      if (!this.roads) return;
      const R = root.ROADS.C;
      const d = this.roads.distanceTo(xy, R.OFF_ROAD_M);
      if (d <= R.OFF_ROAD_M) {
        this.lastOnRoad = this.s;
        if (d <= C.LEFT_AT_M) this.lastClose = this.s;
        this.offRoad = false;
        return;
      }
      if (this.offRoad || this.lastOnRoad === null || this.s - this.lastOnRoad < R.OFF_ROAD_AFTER_M) return;
      this.offRoad = true;
      const at = this.lastClose !== null && this.lastClose >= this.lastOnRoad - R.OFF_ROAD_M ? this.lastClose
        : this.lastOnRoad;
      this.setEvent(at, this.pointAt(at) || xy, "vej");
    }

    update(fix) {
      if (!fix || !fix.sure || !Array.isArray(fix.xy) || !isNum(fix.xy[0]) || !isNum(fix.xy[1]) || !isNum(fix.t)) {
        return this.state();
      }
      const prev = this.last;
      if (prev && fix.t <= prev.t) return this.state();
      let moving = true;
      let gap = false;
      if (prev) {
        const dt = (fix.t - prev.t) / 1000;
        if (fix.t - prev.t > C.GAP_MS) {
          this.breaks += 1;
          gap = true;
          this.headingGap = true;
        }
        const step = dist(prev.xy, fix.xy);
        const speed = isNum(fix.speed) && fix.speed >= 0 ? fix.speed : step / dt;
        moving = speed * 3.6 >= C.MOVE_MIN_KMH;
        if (step / dt * 3.6 > C.JUMP_KMH) {
          // The position jumped: start the track again from here, and say the numbers are unsure.
          this.breaks += 1;
          gap = true;
          this.headingGap = true;
          this.track = [];
          this.candidate = null;
          this.turnSeenAt = null;
          this.noTurnBefore = this.s;
          this.lastOnRoad = this.lastClose = null;
          moving = true;
        } else if (moving) {
          this.s += step;
        }
      }
      this.last = { t: fix.t, xy: fix.xy };
      if (gap) this.gapS = this.s;
      if (moving) {
        this.track.push({ s: this.s, xy: fix.xy });
        while (this.track.length > 2 && this.track[1].s < this.s - C.KEEP_TRACK_M) this.track.shift();
      }
      // Driving direction.
      const speed = isNum(fix.speed) ? fix.speed : null;
      if (isNum(fix.course) && speed !== null && speed * 3.6 >= C.COURSE_MIN_KMH) {
        this.heading = wrap360(fix.course);
        this.headingS = this.s;
        this.headingGap = false;
      } else if (!isNum(fix.course) && moving) {
        // No GPS course (some devices): the direction of the last DIR_CHORD_M of track, if fast enough.
        const d = this.dirAt(this.s);
        const v = speed !== null ? speed : (prev ? dist(prev.xy, fix.xy) / ((fix.t - prev.t) / 1000) : 0);
        if (d !== null && v * 3.6 >= C.COURSE_MIN_KMH) {
          this.heading = d;
          this.headingS = this.s;
          this.headingGap = false;
        }
      }
      if (moving) {
        this.passIntersections(fix.xy);
        this.findTurns();
        this.checkRoad(fix.xy);
      }
      return this.state();
    }

    // A kept direction (measured before the car slowed down) is no longer sure when a turn has been found since,
    // the track now goes another way, or the GPS was away (S5 security review, T9).
    headingSure() {
      if (this.heading === null || this.headingGap) return false;
      if (this.turnSeenAt !== null && this.turnSeenAt > this.headingS) return false;
      if (this.turn && this.turn.s > this.headingS) return false;
      const d = this.dirAt(this.s);
      return d === null || Math.abs(wrap180(d - this.heading)) <= C.TURN_DEG;
    }

    state() {
      const e = this.event;
      return {
        heading: this.heading,
        headingKnown: this.heading !== null,
        headingSure: this.headingSure(),
        since: e ? this.s - e.s : null,
        sinceKind: e ? e.kind : null,
        // An event placed before the end of a GPS gap (S8 security review M2: the car left the road during it, or
        // passed an intersection just before it) is unsure, as is everything counted across the gap.
        sinceSure: e ? !(this.gapS !== null && e.s < this.gapS) : false,
        event: e ? { xy: e.xy, kind: e.kind } : null,
        driven: this.s,
        breaks: this.breaks,
        offRoad: this.offRoad,
      };
    }
  }

  // ---------- S9: numbers on the map (product owner, 2026-12-19) ----------

  // The unit vector on the screen (x right, y down) from the car to a mark at `at` (both in grid metres, y north):
  // its label goes on that side, away from the car and the line to it. A mark on the car: to the right.
  function awayFromCar(car, at) {
    const dx = at[0] - car[0], dy = car[1] - at[1];
    const d = Math.hypot(dx, dy);
    return d > 1e-9 ? [dx / d, dy / d] : [1, 0];
  }

  function overlaps(a, b) {
    return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  }

  function labelBox(it, align, dx, dy) {
    const x = it.x + dx, y = it.y + dy;
    const x0 = align === "left" ? x : align === "right" ? x - it.w : x - it.w / 2;
    return { x0, x1: x0 + it.w, y0: y - it.h / 2, y1: y + it.h / 2 };
  }

  // Places labels beside their marks. items: [{x, y (the mark on the screen), w, h (the text's size), u (awayFromCar),
  // gap (from the mark's centre to the text), ring (the mark's radius, kept free of other labels; optional)}], most
  // important first. A mark left or right of the car gets its text on that side, level with it; one above or below
  // gets it centred above or below. A label that would cover an earlier label or another mark is moved up or down by
  // one line, then to the mark's other sides, then by more whole lines (at most 4); if nothing is free it is left out (hidden: true). Its own mark and the `free` boxes (the car) are
  // kept clear too. Returns [{align ("left" | "right" | "center"),
  // dx, dy (the text's anchor from the mark, the middle of its left, right or centre edge), box}] in item order.
  function placeLabels(items, free) {
    const rings = items.filter((it) => it.ring > 0).map((it) => ({
      it, box: { x0: it.x - it.ring, x1: it.x + it.ring, y0: it.y - it.ring, y1: it.y + it.ring },
    }));
    const placed = [];
    return items.map((it) => {
      const [ux, uy] = it.u;
      let align, dx, dy;
      if (Math.abs(ux) >= 0.38) {
        align = ux > 0 ? "left" : "right";
        dx = Math.round(Math.sign(ux) * it.gap);
        dy = Math.round(uy * it.gap) || 0;
      } else {
        align = "center";
        dx = 0;
        dy = Math.round(Math.sign(uy || 1) * (it.gap + it.h / 2));
      }
      const step = it.h + 2;
      const shift = (k) => ({ align, dx, dy: dy + k * step });
      const g = Math.round(it.gap);
      const v = Math.round(it.gap + it.h / 2);
      // Beside the mark first, then one line up or down, then the other sides of the mark, then further lines.
      const other = align === "center"
        ? [{ align: "right", dx: -g, dy: 0 }, { align: "left", dx: g, dy: 0 }]
        : [{ align: "center", dx: 0, dy: v }, { align: "center", dx: 0, dy: -v }];
      const tries = [shift(0), shift(1), shift(-1), ...other, shift(2), shift(-2), shift(3), shift(-3), shift(4), shift(-4)];
      let best = null;
      for (const t of tries) {
        const box = labelBox(it, t.align, t.dx, t.dy);
        const hit = placed.some((b) => overlaps(b, box)) || rings.some((r) => overlaps(r.box, box)) ||
          (free || []).some((b) => overlaps(b, box));
        if (!hit) {
          best = Object.assign({}, t, { box });
          break;
        }
      }
      // No free place: the label is left out rather than drawn over another (security review L2).
      if (!best) return { align, dx, dy, box: labelBox(it, align, dx, dy), hidden: true };
      placed.push(best.box);
      return best;
    });
  }

  // "45° · 320 m" beside a map thing's ring, without "H"/"V" (product owner, 2026-12-19: the ring's side of the car
  // shows it); only the distance while the driving direction is not known.
  function objectLabel(angle, distance) {
    return angle ? `${angle.replace(/^[HV] /, "")} · ${distance}` : distance;
  }

  // ---------- fixed map scales (product owner, 2026-12-18) ----------

  const SCALES = [1000, 2000, 5000, 10000, 20000];
  const DEFAULT_SCALE = 10000;
  // Screen points (CSS pixels) per inch: 132 on iPad, iPad Air and iPad Pro (264 pixels per inch, 2 per point);
  // a web page cannot ask the screen, so the user can correct it with the 20 mm test line.
  const DEFAULT_PPI = 132;
  const MM_PER_INCH = 25.4;

  // Metres per screen point that show the map at 1:scale.
  function resolutionFor(scale, ppi) {
    return scale * MM_PER_INCH / 1000 / ppi;
  }

  // Screen points for a line of mm millimetres.
  function pointsFor(mm, ppi) {
    return mm / MM_PER_INCH * ppi;
  }

  // The test line was drawn as 20 mm with ppi; the user measured measuredMm. The ppi that makes it right, or null
  // for a measurement that cannot be right (outside 10-40 mm).
  // Also null when the result would leave PPI_MIN..PPI_MAX, the range read back from storage (security review L2).
  function correctedPpi(ppi, drawnMm, measuredMm) {
    if (!isNum(measuredMm) || measuredMm < drawnMm / 2 || measuredMm > drawnMm * 2) return null;
    const next = ppi * drawnMm / measuredMm;
    return okPpi(next) ? next : null;
  }

  const PPI_MIN = 50;
  const PPI_MAX = 500;
  function okPpi(v) {
    return isNum(v) && v >= PPI_MIN && v <= PPI_MAX;
  }

  // The stored time control (JSON text or null), checked: {t0, metres, unsure} or null. A start time in the future
  // is not believed (security review L3).
  function parseTimeControl(text, now) {
    let v;
    try {
      v = JSON.parse(text);
    } catch (err) {
      return null;
    }
    if (!v || typeof v !== "object" || !isNum(v.t0) || !isNum(v.metres) || v.metres < 0 || v.metres > 1e7) return null;
    if (v.t0 > now + 60000) return null;
    return { t0: v.t0, metres: v.metres, unsure: v.unsure === true };
  }

  function scaleText(scale) {
    return `1:${thousands(scale)}`;
  }

  // "2.345 m · 14 min" since the last time control.
  function timeControlText(metres, ms) {
    return `${distText(metres)} · ${Math.max(0, Math.floor(ms / 60000))} min`;
  }

  root.MEASURE = {
    SCALES, DEFAULT_SCALE, DEFAULT_PPI, resolutionFor, pointsFor, correctedPpi, okPpi, parseTimeControl, scaleText, timeControlText, aheadText,
    awayFromCar, placeLabels, objectLabel,
    C, POINT, LINE, CORNERS,
    wrap180, wrap360, dist, bearing, convergence, gridCourse, relative, angleText, roundDist, distText,
    nearestOnSegment, partDistance, segmentCrossing, landmarks, nearestLandmarks, landmarkName, cellOf,
    searchObjects, Intersections, Tracker,
  };
})(typeof self !== "undefined" ? self : this);
