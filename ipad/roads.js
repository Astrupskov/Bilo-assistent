// S8: the road lines of the race package (roads/roads.bin, written by prep/roadlines.py) and what the app does with
// them: which road the car is on, whether it has left the road, and the next junctions ahead along the road.
// Pure functions behind `ROADS`, used by the app, the import worker and tests.html. No network, no storage.
//
// File layout (little-endian): a 64-byte header (magic "BILOROAD", format 1, cols, rows, lines, vertices, refs,
// origin east and north, cell size), then line_start u32[lines + 1], vertices i32[2 * vertices] (decimetres from the
// origin), cell_start u32[cols * rows + 1], refs u32[refs]. Everything is checked before use (T1).
(function (root) {
  const C = {
    HEADER: 64,
    FORMAT: 1,
    CELL_M: 640,
    UNIT_M: 0.1,
    MAX_LINES: 5000000,         // prep/roadlines.py MAX_LINES
    MAX_VERTICES: 40000000,     // prep/roadlines.py MAX_VERTICES
    MAX_CELLS: 400 * 400,       // prep/roadlines.py MAX_CELLS
    MAX_CELL_VERTICES: 50000,   // prep/roadlines.py MAX_CELL_VERTICES: road points of the lines in one cell
    REACH_M: 50000,             // prep/roadlines.py REACH_M: every point within this of the grid
    WORK: 2000000,              // the most road points one look ahead may visit (security review M1)
    TURN_MAX_DEG: 60,           // ASSUMPTION - confirm: where the road only goes on with a sharper turn, stop
    MATCH_M: 20,                // ASSUMPTION - confirm: the car is on a road within 20 m ...
    MATCH_DEG: 45,              // ... whose direction agrees with the driving direction within 45°
    OFF_ROAD_M: 30,             // ASSUMPTION - confirm: more than 30 m from every road ...
    OFF_ROAD_AFTER_M: 30,       // ... for at least 30 m of driving: the car has left the road
    AHEAD: 5,                   // the next 5 junctions (product owner, 2026-12-18)
    AHEAD_MAX_M: 5000,          // ASSUMPTION - confirm: not looked for further along the road than 5 km
    JOIN_M: 0.5,                // two road lines meet where their points are this close
    JUNCTION_M: 3,              // a road point this close to an S2 intersection is that junction
  };

  function fail(why) {
    const e = new Error(`roads: ${why}`);
    e.code = "BAD_ROADS";
    throw e;
  }

  function wrap180(a) {
    return ((a % 360) + 540) % 360 - 180;
  }

  function bearing(a, b) {
    return (Math.atan2(b[0] - a[0], b[1] - a[1]) * 180 / Math.PI + 360) % 360;
  }

  function dist(a, b) {
    return Math.hypot(b[0] - a[0], b[1] - a[1]);
  }

  class Roads {
    // bytes: a Uint8Array of the whole file. Throws an Error with code BAD_ROADS when anything is wrong.
    constructor(bytes) {
      if (!(bytes instanceof Uint8Array) || bytes.length < C.HEADER) fail("too short");
      const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      const magic = String.fromCharCode(...bytes.subarray(0, 8));
      const u = (at) => dv.getUint32(at, true);
      if (magic !== "BILOROAD" || u(8) !== C.FORMAT || u(56) !== 0 || u(60) !== 0) fail("not a road file");
      const cols = u(12), rows = u(16), lines = u(20), vertices = u(24), refs = u(28);
      const ox = dv.getFloat64(32, true), oy = dv.getFloat64(40, true), cell = dv.getFloat64(48, true);
      if (!(cols > 0 && rows > 0 && cols * rows <= C.MAX_CELLS && lines <= C.MAX_LINES &&
            vertices <= C.MAX_VERTICES && Number.isFinite(ox) && Number.isFinite(oy) && cell === C.CELL_M)) {
        fail("bad header");
      }
      const size = C.HEADER + 4 * (lines + 1) + 8 * vertices + 4 * (cols * rows + 1) + 4 * refs;
      if (size !== bytes.length) fail("the size does not match the header");
      // Views when the data is 4-byte aligned (the app's own buffer is), else copies (security review L3).
      const take = (Type, at, n) => ((bytes.byteOffset + at) % 4 === 0 ? new Type(bytes.buffer, bytes.byteOffset + at, n)
        : new Type(bytes.slice(at, at + n * Type.BYTES_PER_ELEMENT).buffer));
      let at = C.HEADER;
      this.lineStart = take(Uint32Array, at, lines + 1); at += 4 * (lines + 1);
      this.v = take(Int32Array, at, 2 * vertices); at += 8 * vertices;
      this.cellStart = take(Uint32Array, at, cols * rows + 1); at += 4 * (cols * rows + 1);
      this.refs = take(Uint32Array, at, refs);
      if (this.lineStart[0] !== 0 || this.lineStart[lines] !== vertices) fail("bad line table");
      for (let k = 0; k < lines; k++) if (this.lineStart[k + 1] < this.lineStart[k] + 2) fail(`line ${k}`);
      if (this.cellStart[0] !== 0 || this.cellStart[cols * rows] !== refs) fail("bad cell table");
      for (let k = 0; k < cols * rows; k++) if (this.cellStart[k + 1] < this.cellStart[k]) fail(`cell ${k}`);
      for (let k = 0; k < refs; k++) if (this.refs[k] >= lines) fail(`ref ${k}`);
      // Bounded work per GPS reading (security review M1): few road points per cell, no repeated points, and every
      // point near the grid.
      for (let c = 0; c < cols * rows; c++) {
        let n = 0;
        for (let q = this.cellStart[c]; q < this.cellStart[c + 1]; q++) {
          const line = this.refs[q];
          n += this.lineStart[line + 1] - this.lineStart[line];
          if (n > C.MAX_CELL_VERTICES) fail(`cell ${c} has too many road points`);
        }
      }
      const lo = -C.REACH_M / C.UNIT_M;
      const hiX = (cols * cell + C.REACH_M) / C.UNIT_M, hiY = (rows * cell + C.REACH_M) / C.UNIT_M;
      for (let line = 0; line < lines; line++) {
        for (let k = this.lineStart[line]; k < this.lineStart[line + 1]; k++) {
          const x = this.v[2 * k], y = this.v[2 * k + 1];
          if (x < lo || x > hiX || y < lo || y > hiY) fail(`point ${k} far outside the area`);
          if (k > this.lineStart[line] && x === this.v[2 * k - 2] && y === this.v[2 * k - 1]) fail(`point ${k} repeated`);
        }
      }
      Object.assign(this, { cols, rows, lines, vertices, origin: [ox, oy], cell });
    }

    // Vertex k in metres.
    xy(k) {
      return [this.origin[0] + this.v[2 * k] * C.UNIT_M, this.origin[1] + this.v[2 * k + 1] * C.UNIT_M];
    }

    first(line) {
      return this.lineStart[line];
    }

    last(line) {
      return this.lineStart[line + 1] - 1;
    }

    // The ids of the lines in the cells that the box p +- r touches (each once).
    linesNear(p, r) {
      const out = new Set();
      const c0 = Math.max(0, Math.floor((p[0] - r - this.origin[0]) / this.cell));
      const c1 = Math.min(this.cols - 1, Math.floor((p[0] + r - this.origin[0]) / this.cell));
      const r0 = Math.max(0, Math.floor((p[1] - r - this.origin[1]) / this.cell));
      const r1 = Math.min(this.rows - 1, Math.floor((p[1] + r - this.origin[1]) / this.cell));
      for (let j = r0; j <= r1; j++) {
        for (let i = c0; i <= c1; i++) {
          const k = j * this.cols + i;
          for (let q = this.cellStart[k]; q < this.cellStart[k + 1]; q++) out.add(this.refs[q]);
        }
      }
      return out;
    }

    // Every road segment within r metres of p: [{line, k (first vertex of the segment), q (nearest point), d, dir}].
    segmentsNear(p, r) {
      const out = [];
      for (const line of this.linesNear(p, r)) {
        for (let k = this.first(line); k < this.last(line); k++) {
          const a = this.xy(k), b = this.xy(k + 1);
          const dx = b[0] - a[0], dy = b[1] - a[1], len2 = dx * dx + dy * dy;
          const t = len2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2)) : 0;
          const q = [a[0] + t * dx, a[1] + t * dy];
          const d = dist(p, q);
          if (d <= r) out.push({ line, k, q, d, dir: bearing(a, b) });
        }
      }
      return out;
    }

    // The distance to the nearest road within r metres, or Infinity.
    distanceTo(p, r) {
      let best = Infinity;
      for (const s of this.segmentsNear(p, r)) best = Math.min(best, s.d);
      return best;
    }
  }

  // The road the car is on: the nearest segment within MATCH_M whose direction (either way along it) agrees with
  // the driving direction within MATCH_DEG. {line, k, q, d, sign}: sign +1 means the car drives towards higher
  // vertex numbers. null when there is none or the direction is unknown.
  function match(roads, p, heading) {
    if (!roads || heading === null || heading === undefined) return null;
    let best = null;
    for (const s of roads.segmentsNear(p, C.MATCH_M)) {
      const off = wrap180(heading - s.dir);
      const sign = Math.abs(off) <= C.MATCH_DEG ? 1 : Math.abs(off) >= 180 - C.MATCH_DEG ? -1 : 0;
      if (sign && (!best || s.d < best.d)) best = Object.assign(s, { sign });
    }
    return best;
  }

  // Where to go on at the road point p (a line's end), arriving with direction inDir: the line, vertex and sign
  // that go most straight on, not back the way the car came. null at a dead end.
  function onward(roads, p, inDir, from, work) {
    let best = null;
    for (const line of roads.linesNear(p, C.JOIN_M)) {
      for (let k = roads.first(line); k <= roads.last(line); k++) {
        if (work) work.n += 1;
        if (dist(roads.xy(k), p) > C.JOIN_M) continue;
        for (const sign of [1, -1]) {
          const next = k + sign;
          if (next < roads.first(line) || next > roads.last(line)) continue;
          if (line === from.line && sign === -from.sign) continue;           // back along the same line
          const turn = Math.abs(wrap180(bearing(roads.xy(k), roads.xy(next)) - inDir));
          if (!best || turn < best.turn) best = { line, k, sign, turn };
        }
      }
    }
    return best;
  }

  // The distances along the road to the next n junctions (S2 intersections) ahead of the matched place m, in
  // metres, nearest first. At each place where road lines meet, the road goes on along the line that is most
  // straight on (ASSUMPTION - confirm). Stops at a dead end, where the road only goes on with a turn sharper than
  // TURN_MAX_DEG (the car's road ends there, so further junctions would be a guess), after maxM, when the road comes
  // round to itself, or after WORK road points.
  function ahead(roads, intersections, m, n, maxM) {
    return aheadAt(roads, intersections, m, n, maxM).map((a) => a.d);
  }

  // S9: as ahead(), with each junction's place: [{d (metres along the road), xy (the junction, grid metres)}].
  function aheadAt(roads, intersections, m, n, maxM) {
    const out = [];
    if (!roads || !intersections || !m) return out;
    n = n || C.AHEAD;
    maxM = maxM || C.AHEAD_MAX_M;
    const seen = new Set();
    const visited = new Set();
    let cur = m.q;
    let s = 0;
    let line = m.line, sign = m.sign;
    let k = sign > 0 ? m.k + 1 : m.k;          // the next vertex in the driving direction
    let inDir = sign > 0 ? bearing(roads.xy(m.k), roads.xy(m.k + 1)) : bearing(roads.xy(m.k + 1), roads.xy(m.k));
    const work = { n: 0 };
    while (work.n < C.WORK) {
      work.n += 1;
      const p = roads.xy(k);
      if (dist(cur, p) > 0) inDir = bearing(cur, p);
      s += dist(cur, p);
      cur = p;
      if (s > maxM) break;
      const j = intersections.nearest(p, C.JUNCTION_M);
      if (j && !seen.has(j.id)) {
        seen.add(j.id);
        out.push({ d: s, xy: j.xy });
        if (out.length >= n) break;
      }
      const end = sign > 0 ? k === roads.last(line) : k === roads.first(line);
      if (!end) {
        k += sign;
        continue;
      }
      const next = onward(roads, p, inDir, { line, sign }, work);
      if (!next || next.turn > C.TURN_MAX_DEG) break;
      const key = `${next.line}:${next.k}:${next.sign}`;
      if (visited.has(key)) break;
      visited.add(key);
      line = next.line;
      sign = next.sign;
      k = next.k + sign;
    }
    return out;
  }

  root.ROADS = { C, Roads, match, onward, ahead, aheadAt };
})(typeof self !== "undefined" ? self : this);
