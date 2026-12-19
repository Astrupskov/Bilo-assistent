"use strict";

// Browser tests for s0lib.js and pkglib.js (no npm). Open ipad/tests.html through the local web server.

const results = [];

function test(name, fn) {
  try {
    fn();
    results.push({ name, ok: true });
  } catch (err) {
    results.push({ name, ok: false, message: String(err && err.message ? err.message : err) });
  }
}

function eq(actual, expected) {
  if (actual !== expected) {
    throw new Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }
}

function lib() {
  if (typeof S0 === "undefined") throw new Error("s0lib.js not loaded");
  return S0;
}

test("formatBytes", () => {
  eq(lib().formatBytes(0), "0 MB");
  eq(lib().formatBytes(100 * 1024 * 1024), "100 MB");
  eq(lib().formatBytes(1536 * 1024 * 1024), "1,5 GB");
  eq(lib().formatBytes(2 * 1024 * 1024 * 1024), "2,0 GB");
  eq(lib().formatBytes(null), "ukendt");
});

test("formatSpeed (m/s to km/t)", () => {
  eq(lib().formatSpeed(10), "36 km/t");
  eq(lib().formatSpeed(0), "0 km/t");
  eq(lib().formatSpeed(null), "–");
  eq(lib().formatSpeed(-1), "–");
  eq(lib().formatSpeed(NaN), "–");
});

test("formatCourse", () => {
  eq(lib().formatCourse(90.4), "90°");
  eq(lib().formatCourse(359.6), "0°");
  eq(lib().formatCourse(null), "–");
  eq(lib().formatCourse(NaN), "–");
  eq(lib().formatCourse(-1), "–");
});

test("fixIsSure: fresh and accurate", () => {
  eq(lib().fixIsSure(1000, 10), true);
  eq(lib().fixIsSure(5000, 30), true);
});

test("fixIsSure: stale, inaccurate or unknown", () => {
  eq(lib().fixIsSure(5001, 10), false);
  eq(lib().fixIsSure(1000, 30.5), false);
  eq(lib().fixIsSure(1000, null), false);
  eq(lib().fixIsSure(null, 10), false);
});

test("formatAge", () => {
  eq(lib().formatAge(30 * 1000), "under 1 min");
  eq(lib().formatAge(5 * 60000), "5 min");
  eq(lib().formatAge(90 * 60000), "1 t 30 min");
  eq(lib().formatAge(26 * 3600000), "1 dag 2 t");
  eq(lib().formatAge(48 * 3600000), "2 dage 0 t");
});

test("trackCsv: header and rows, empty cells for missing values", () => {
  const csv = lib().trackCsv([
    { t: Date.UTC(2026, 10, 20, 12, 0, 0), lat: 55.123456789, lon: 9.5, acc: 4.2, speed: 13.9, heading: 271.5 },
    { t: Date.UTC(2026, 10, 20, 12, 0, 1), lat: 55.1, lon: 9.6, acc: 6, speed: null, heading: null },
  ]);
  eq(csv,
    "tid,bredde,laengde,noejagtighed_m,fart_m_s,kurs_grader\n" +
    "2026-11-20T12:00:00.000Z,55.1234568,9.5000000,4.2,13.90,271.5\n" +
    "2026-11-20T12:00:01.000Z,55.1000000,9.6000000,6.0,,\n");
});

test("maxGap in seconds", () => {
  eq(lib().maxGap([]), 0);
  eq(lib().maxGap([{ t: 0 }]), 0);
  eq(lib().maxGap([{ t: 0 }, { t: 1000 }, { t: 61000 }, { t: 62000 }]), 60);
});

// ---------- pkglib.js (S4) ----------

function pkg() {
  if (typeof PKG === "undefined") throw new Error("pkglib.js not loaded");
  return PKG;
}

function throwsCode(code, fn) {
  try {
    fn();
  } catch (err) {
    if (err instanceof pkg().PackageError && err.code === code) return;
    throw new Error(`expected ${code}, got ${err && (err.code || err.message)}`);
  }
  throw new Error(`expected ${code}, nothing thrown`);
}

function near(actual, expected, tol) {
  if (!(Math.abs(actual - expected) <= tol)) throw new Error(`expected ${expected} ± ${tol}, got ${actual}`);
}

// A small ustar writer for the tests, written apart from the reader (the real files come from prep/pack.py; the
// browser run imports one of those too).
function header(name, size, opts) {
  const o = opts || {};
  const h = new Uint8Array(512);
  const put = (text, at) => { for (let i = 0; i < text.length; i++) h[at + i] = text.charCodeAt(i); };
  const oct = (n, len) => n.toString(8).padStart(len - 1, "0");
  put(name, 0);
  put(oct(0o644, 8), 100);
  put(oct(0, 8), 108);
  put(oct(0, 8), 116);
  put(oct(size, 12), 124);
  put(oct(0, 12), 136);
  h[156] = (o.type || "0").charCodeAt(0);
  put(o.magic || "ustar\u000000", 257);
  for (let i = 148; i < 156; i++) h[i] = 0x20;
  let sum = 0;
  for (let i = 0; i < 512; i++) sum += h[i];
  put(oct(sum, 7) + "\u0000", 148);
  if (o.badSum) h[150] = h[150] === 0x30 ? 0x31 : 0x30;
  return h;
}

function makeTar(entries, opts) {
  const parts = [];
  for (const [name, data, o] of entries) {
    const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
    parts.push(header(name, bytes.length, o));
    const body = new Uint8Array(Math.ceil(bytes.length / 512) * 512);
    body.set(bytes);
    parts.push(body);
  }
  if (!(opts && opts.noEnd)) parts.push(new Uint8Array(1024));
  const total = parts.reduce((n, p) => n + p.length, 0);
  const out = new Uint8Array(total);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

function reader(bytes) {
  return (offset, length) => bytes.subarray(offset, Math.min(offset + length, bytes.length));
}

function scan(bytes) {
  return pkg().scanTar(reader(bytes), bytes.length);
}

const MANIFEST = {
  format: 1, complete: true, crs: "EPSG:25832", series: "kort25", created: "2026-12-18T10:00:00+00:00",
  area: [690000, 6156000, 694000, 6160000], levels: [0, 5],
  grid: { origin: [400000, 6420000], tile_px: 512, metres_per_pixel: { 0: 1.25, 5: 40 } },
  tiles: { total: 2, per_level: { 0: 1, 5: 1 } },
};

// The first bytes of a PNG of w x h pixels (signature and IHDR), padded with zeros to `size` bytes.
function png(size, w, h) {
  const b = new Uint8Array(size);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
  const dv = new DataView(b.buffer);
  dv.setUint32(16, w === undefined ? 512 : w);
  dv.setUint32(20, h === undefined ? 512 : h);
  return b;
}

function goodTar(manifest) {
  return makeTar([
    ["manifest.json", JSON.stringify(manifest || MANIFEST)],
    ["tiles/kort25_L5_7_4.png", png(700)],
    ["tiles/kort25_L0_461_405.png", png(1300)],
  ]);
}

test("readHeader reads a header written by Python's tarfile (prep/pack.py)", () => {
  const b64 = "dGlsZXMva29ydDI1X0w1XzdfNC5wbmcAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAwMDA2NDQAMDAwMDAwMAAwMDAwMDAwADAwMDAwMDAyMzIyADAwMDAwMDAwMDAwADAxMTczMQAgMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAB1c3RhcgAwMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const h = pkg().readHeader(bytes);
  eq(h.name, "tiles/kort25_L5_7_4.png");
  eq(h.size, 1234);
});

test("readHeader: an all-zero block is the end", () => {
  eq(pkg().readHeader(new Uint8Array(512)), null);
});

test("readHeader: wrong checksum, not ustar, a folder or a link are refused", () => {
  throwsCode("NOT_PACKAGE", () => pkg().readHeader(header("manifest.json", 2, { badSum: true })));
  throwsCode("NOT_PACKAGE", () => pkg().readHeader(header("manifest.json", 2, { magic: "PK\u0003\u0004\u0000" })));
  throwsCode("UNKNOWN_PART", () => pkg().readHeader(header("tiles/", 0, { type: "5" })));
  throwsCode("UNKNOWN_PART", () => pkg().readHeader(header("manifest.json", 0, { type: "2" })));
  throwsCode("CUT", () => pkg().readHeader(new Uint8Array(100)));
});

test("classify: fixed names and grid tile names only", () => {
  eq(pkg().classify("manifest.json").kind, "manifest");
  eq(pkg().classify("objects/objects.bin").kind, "objects-bin");
  eq(pkg().classify("intersections/intersections.json").kind, "intersections");
  const t = pkg().classify("tiles/kort25_L3_37_12.png");
  eq(t.kind, "tile"); eq(t.level, 3); eq(t.col, 37); eq(t.row, 12); eq(t.key, "3_37_12");
  for (const bad of ["../manifest.json", "/manifest.json", "tiles/../manifest.json", "tiles/kort25_L6_1_1.png",
    "tiles/kort25_L0_-1_1.png", "tiles/kort100_L3_1_1.png", "tiles/kort25_L0_1_1.png.tmp", "notes.txt",
    "intersections/roads/vejmidte_0_0.sqlite", "Manifest.json", "tiles\\kort25_L0_1_1.png"]) {
    throwsCode("UNKNOWN_PART", () => pkg().classify(bad));
  }
});

test("scanTar finds every part with its place and size", () => {
  const bytes = goodTar();
  const s = scan(bytes);
  eq(s.tileCount, 2);
  eq(JSON.stringify(s.levels), JSON.stringify({ 0: 1, 5: 1 }));
  const [mOff, mSize] = s.files.manifest;
  eq(mOff, 512);
  eq(JSON.parse(new TextDecoder().decode(bytes.subarray(mOff, mOff + mSize))).format, 1);
  const [tOff, tSize] = s.tiles["0_461_405"];
  eq(tSize, 1300);
  eq(tOff % 512, 0);
});

test("scanTar: a cut-off file is found", () => {
  const bytes = goodTar();
  throwsCode("CUT", () => scan(bytes.subarray(0, 512 + 512 + 512 + 300)));      // inside a tile
  throwsCode("CUT", () => scan(bytes.subarray(0, bytes.length - 1024)));        // end blocks missing
  throwsCode("CUT", () => scan(makeTar([["manifest.json", "{}"]], { noEnd: true })));
});

test("scanTar: unknown names, duplicates and empty tiles are refused", () => {
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"], ["../x.png", "x"]])));
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"], ["manifest.json", "{}"]])));
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"],
    ["tiles/kort25_L0_1_1.png", png(40)], ["tiles/kort25_L0_1_1.png", png(40)]])));
  throwsCode("MISSING_TILES", () => scan(makeTar([["manifest.json", "{}"], ["tiles/kort25_L0_1_1.png", ""]])));
  throwsCode("BAD_DESCRIPTION", () => scan(makeTar([["tiles/kort25_L0_1_1.png", png(40)]])));
});

test("scanTar: sizes over the limits are refused before use", () => {
  throwsCode("TOO_BIG", () => pkg().scanTar(reader(goodTar()), pkg().LIMITS.package + 1));
  const big = header("tiles/kort25_L0_1_1.png", pkg().LIMITS.tile + 1);
  const bytes = new Uint8Array(4096);
  bytes.set(header("manifest.json", 0), 0);
  bytes.set(big, 512);
  throwsCode("TOO_BIG", () => scan(bytes));
  throwsCode("NOT_PACKAGE", () => scan(new Uint8Array(100)));
});

test("isTilePng: only a 512 x 512 PNG passes", () => {
  eq(pkg().isTilePng(png(24)), true);
  eq(pkg().isTilePng(png(24, 30000, 30000)), false);   // a small file that says it is a huge picture
  eq(pkg().isTilePng(png(24, 512, 1)), false);
  eq(pkg().isTilePng(new Uint8Array(24)), false);
  eq(pkg().isTilePng(png(24).subarray(0, 20)), false);
});

test("scanTar: a tile that is not a 512 x 512 PNG is refused", () => {
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"], ["tiles/kort25_L0_1_1.png", "GIF89a"]])));
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"],
    ["tiles/kort25_L0_1_1.png", png(100, 30000, 30000)]])));
});

test("checkManifest: only O-Rens's Kort25 grid inside Denmark is accepted", () => {
  const s = scan(goodTar());
  const with_ = (change) => Object.assign(JSON.parse(JSON.stringify(MANIFEST)), change);
  const grid = (origin, mpp) => ({ grid: { origin, tile_px: 512, metres_per_pixel: mpp } });
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_(grid([400000, 6420001], { 0: 1.25, 5: 40 })), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_(grid([400000, 6420000], { 0: 1.25, 5: 20 })), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ area: [100000, 6156000, 104000, 6160000] }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ area: [600000, 6156000, 701000, 6160000] }), s));
});

test("checkManifest: a good manifest gives the grid", () => {
  const m = pkg().checkManifest(MANIFEST, scan(goodTar()));
  eq(JSON.stringify(m.levels), "[0,5]");
  eq(m.mpp[5], 40);
  eq(m.tiles, 2);
  eq(m.objects, false);
});

test("checkManifest: unfinished, other grid or missing tiles are refused", () => {
  const s = scan(goodTar());
  const with_ = (change) => Object.assign(JSON.parse(JSON.stringify(MANIFEST)), change);
  throwsCode("NOT_FINISHED", () => pkg().checkManifest(with_({ complete: false }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ format: 2 }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ crs: "EPSG:3857" }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ area: [1, 2, 0, 3] }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ levels: [0, 0] }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(with_({ grid: { origin: [0, 0], tile_px: 256,
    metres_per_pixel: { 0: 1.25, 5: 40 } } }), s));
  throwsCode("MISSING_TILES", () => pkg().checkManifest(with_({ tiles: { total: 3 } }), s));
  throwsCode("UNKNOWN_PART", () => pkg().checkManifest(with_({ levels: [0], grid: { origin: [400000, 6420000],
    tile_px: 512, metres_per_pixel: { 0: 1.25 } } }), s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest(null, s));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkManifest([], s));
});

test("tileGrid: coarse to fine, as the map wants it", () => {
  const g = pkg().tileGrid(pkg().checkManifest(MANIFEST, scan(goodTar())));
  eq(JSON.stringify(g.levels), "[5,0]");
  eq(JSON.stringify(g.resolutions), "[40,1.25]");
  eq(g.tileSize, 512);
});

test("tileExtent matches O-Rens's TileKey.bbox (hand-checked tiles)", () => {
  const m = pkg().checkManifest(MANIFEST, scan(goodTar()));
  // orens.fetch.tiles.TileKey("kort25", 5, 7, 4).bbox and ("kort25", 0, 461, 405).bbox
  eq(JSON.stringify(pkg().tileExtent(m, 5, 7, 4)), "[543360,6317600,563840,6338080]");
  eq(JSON.stringify(pkg().tileExtent(m, 0, 461, 405)), "[695040,6160160,695680,6160800]");
});

test("toUtm: GPS lat/lon to EPSG:25832, against PROJ (pyproj) values, within 0.1 m", () => {
  if (typeof proj4 === "undefined") throw new Error("vendor/proj4.js not loaded");
  // Central meridian of zone 32: east is exactly 500 000 m.
  const cases = [
    [56.0, 9.0, 500000.000, 6206079.587],
    [55.55, 12.1, 695546.362, 6160361.672],   // near Havdrup
    [54.9, 8.2, 448698.541, 6083956.643],
    [55.68, 12.6, 726321.534, 6176340.799],   // Copenhagen
    [55.1, 15.1, 888982.341, 6122928.564],    // Bornholm, outside the zone but still the same grid
  ];
  for (const [lat, lon, x, y] of cases) {
    const [e, n] = pkg().toUtm(proj4, lat, lon);
    near(e, x, 0.1);
    near(n, y, 0.1);
  }
  eq(pkg().toUtm(proj4, null, 9), null);
});

test("the Havdrup point lies in the tile the S1 grid formula gives", () => {
  const m = pkg().checkManifest(MANIFEST, scan(goodTar()));
  const [e, n] = pkg().toUtm(proj4, 55.55, 12.1);
  const [x0, y0, x1, y1] = pkg().tileExtent(m, 0, 461, 405);
  eq(e >= x0 && e < x1 && n > y0 && n <= y1, true);
});

test("Follow: moving the map stops following; 2 minutes later it follows again", () => {
  const f = new (pkg().Follow)();
  eq(f.following, true);
  eq(f.tick(0), false);
  f.touched(1000);
  eq(f.following, false);
  eq(f.tick(1000 + 119999), false);
  f.touched(60000);                       // a new touch starts the 2 minutes again
  eq(f.tick(1000 + 120000), false);
  eq(f.tick(60000 + 120000), true);
  eq(f.following, true);
  eq(f.tick(60000 + 500000), false);      // already following
});

test("Follow: the button turns following on at once", () => {
  const f = new (pkg().Follow)();
  f.touched(5);
  f.resume();
  eq(f.following, true);
  eq(f.tick(10 ** 9), false);
});

// ---------- checksums (S5) ----------

const HASH_A = "a".repeat(64);
const HASH_B = "b".repeat(64);

function sums(covered, pieces, extra) {
  return Object.assign({ format: 1, algorithm: "SHA-256", piece_bytes: 8 * 1024 * 1024, covered_bytes: covered,
    pieces }, extra || {});
}

test("scanTar: checksums.json must be the last part, and its header place is kept", () => {
  const bytes = makeTar([["manifest.json", "{}"], ["tiles/kort25_L0_1_1.png", png(40)], ["checksums.json", "{}"]]);
  const s = scan(bytes);
  eq(s.checksumsAt, 512 + 512 + 512 + 512);
  eq(s.files.checksums[0], s.checksumsAt + 512);
  throwsCode("UNKNOWN_PART", () => scan(makeTar([["manifest.json", "{}"], ["checksums.json", "{}"],
    ["tiles/kort25_L0_1_1.png", png(40)]])));
  eq(scan(goodTar()).checksumsAt, null);
});

test("checkChecksums: matching pieces pass", () => {
  const p = 8 * 1024 * 1024;
  eq(pkg().checkChecksums(sums(p + 10, [HASH_A, HASH_B]), p + 10, [HASH_A, HASH_B]), true);
  eq(pkg().checkChecksums(sums(2048, [HASH_A]), 2048, [HASH_A]), true);
});

test("checkChecksums: a changed piece is DAMAGED", () => {
  const p = 8 * 1024 * 1024;
  throwsCode("DAMAGED", () => pkg().checkChecksums(sums(p + 10, [HASH_A, HASH_B]), p + 10, [HASH_A, HASH_A]));
});

test("checkChecksums: no checksums is OLD_PACKAGE; a wrong layout is BAD_DESCRIPTION", () => {
  throwsCode("OLD_PACKAGE", () => pkg().checkChecksums(null, null, []));
  const bad = [
    sums(2048, [HASH_A], { format: 2 }), sums(2048, [HASH_A], { algorithm: "MD5" }),
    sums(2048, [HASH_A], { piece_bytes: 4096 }), sums(4096, [HASH_A]), sums(2048, [HASH_A, HASH_B]),
    sums(2048, ["A".repeat(64)]), sums(2048, ["a".repeat(63)]), sums(2048, "aaa"), [1, 2],
  ];
  for (const doc of bad) throwsCode("BAD_DESCRIPTION", () => pkg().checkChecksums(doc, 2048, [HASH_A]));
});

test("hex gives lowercase hex of bytes", () => {
  eq(pkg().hex(new Uint8Array([0, 15, 16, 255]).buffer), "000f10ff");
});

test("textFor gives Danish text for every code, and a general one for others", () => {
  for (const code of Object.keys(pkg().TEXTS)) eq(pkg().textFor(code).length > 10, true);
  eq(pkg().textFor("SOMETHING"), pkg().TEXTS.FAILED);
});

// ---------- measure.js (S5) ----------

function M() {
  if (typeof MEASURE === "undefined") throw new Error("measure.js not loaded");
  return MEASURE;
}

// Fixes 1 s apart along a polyline at a steady speed (m/s), with the GPS course of each piece (grid degrees).
function drive(path, speed, opts) {
  const o = opts || {};
  const fixes = [];
  let t = o.t0 || 1000000;
  let carry = 0;
  for (let k = 0; k + 1 < path.length; k++) {
    const a = path[k], b = path[k + 1];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const course = M().bearing(a, b);
    let d = carry;
    for (; d < len; d += speed) {
      const f = d / len;
      fixes.push({ t, xy: [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])], speed, sure: true,
        course: o.noCourse ? null : course });
      t += 1000;
    }
    carry = d - len;
  }
  const end = path[path.length - 1];
  fixes.push({ t, xy: end.slice(), speed, sure: true, course: o.noCourse ? null : fixes[fixes.length - 1].course });
  return fixes;
}

function run(tracker, fixes) {
  let st = null;
  for (const f of fixes) st = tracker.update(f);
  return st;
}

function ix(points) {
  return new (M().Intersections)({ format: 1, crs: "EPSG:25832", count: points.length, points }, null);
}

test("convergence: grid north against true north at Esbjerg, Havdrup and Rønne (hand-computed, 0.05°)", () => {
  // gamma = atan(tan(lon - 9°) * sin(lat)), worked out by hand for each place.
  near(M().convergence(proj4, pkg().UTM32N, 55.47, 8.45), -0.453, 0.05);
  near(M().convergence(proj4, pkg().UTM32N, 55.55, 12.10), 2.558, 0.05);
  near(M().convergence(proj4, pkg().UTM32N, 55.10, 14.70), 4.680, 0.05);
  near(M().gridCourse(90, 2.558), 87.442, 1e-9);
  near(M().gridCourse(1, 2.5), 358.5, 1e-9);
});

test("angles: ahead, right, left, behind and across north", () => {
  const car = [600000, 6200000];
  const rel = (heading, dx, dy) => M().angleText(M().relative(heading, M().bearing(car, [car[0] + dx, car[1] + dy])));
  eq(rel(0, 0, 100), "Ligeud");
  eq(rel(0, 100, 0), "H 90°");
  eq(rel(0, -100, 0), "V 90°");
  eq(rel(0, 0, -100), "Bagud");
  eq(rel(350, 100 * Math.sin(10 * Math.PI / 180), 100 * Math.cos(10 * Math.PI / 180)), "H 20°");
  eq(rel(10, 100 * Math.sin(-30 * Math.PI / 180), 100 * Math.cos(30 * Math.PI / 180)), "V 40°");
  eq(rel(90, 0, -100), "H 90°");
  eq(M().angleText(-179.6), "Bagud");
  eq(M().angleText(0.4), "Ligeud");
});

test("distText in whole metres with a thousands point", () => {
  eq(M().distText(83), "83 m");
  eq(M().distText(82.4), "82 m");
  eq(M().distText(0.4), "0 m");
  eq(M().distText(1247.6), "1.248 m");
  eq(M().distText(12345), "12.345 m");
});

test("scales: 20 mm on the map at 1:10.000 is 200 m, and 20 mm on the screen", () => {
  // 1:10.000 at 132 points per inch: 10000 * 0.0254 / 132 m per point.
  near(M().resolutionFor(10000, 132), 1.92424, 1e-5);
  const pts = M().pointsFor(20, 132);
  near(pts, 103.937, 1e-3);                                  // 20 mm = 103.9 points on a 132 ppi screen
  near(pts * M().resolutionFor(10000, 132), 200, 1e-9);      // ... which is 200 m on the ground at 1:10.000
  near(M().pointsFor(20, 132) * M().resolutionFor(1000, 132), 20, 1e-9);
  eq(M().SCALES.join(","), "1000,2000,5000,10000,20000");
  eq(M().scaleText(20000), "1:20.000");
  eq(M().scaleText(1000), "1:1.000");
});

test("scales: the 20 mm test line corrects the screen's points per inch", () => {
  // Drawn at 132 ppi but measured 16.2 mm (an iPad mini: 163 ppi): 132 * 20 / 16.2 = 162.96.
  near(M().correctedPpi(132, 20, 16.2), 162.963, 1e-3);
  eq(M().correctedPpi(132, 20, 20), 132);
  eq(M().correctedPpi(132, 20, 5), null);
  eq(M().correctedPpi(132, 20, 45), null);
  eq(M().correctedPpi(132, 20, NaN), null);
});

test("scales: repeated corrections stop at the range read back from storage (security review L2)", () => {
  const once = M().correctedPpi(132, 20, 40);
  eq(once, 66);
  eq(M().correctedPpi(once, 20, 40), null);         // 33 ppi would be thrown away at the next start
  eq(M().correctedPpi(400, 20, 10), null);          // 800 ppi
  eq(M().okPpi(132), true);
  eq(M().okPpi(Infinity), false);
  eq(M().okPpi(Number(null)), false);
});

test("time control: the stored value is checked (security review L3)", () => {
  const now = 1.8e12;
  eq(M().parseTimeControl(null, now), null);
  eq(M().parseTimeControl("garbage", now), null);
  eq(M().parseTimeControl('{"t0":"1","metres":5}', now), null);
  eq(M().parseTimeControl('{"t0":1000,"metres":-1}', now), null);
  eq(M().parseTimeControl('{"t0":1000,"metres":1e400}', now), null);
  eq(M().parseTimeControl(JSON.stringify({ t0: now + 3600000, metres: 5 }), now), null);
  const v = M().parseTimeControl(JSON.stringify({ t0: now - 60000, metres: 850 }), now);
  eq(v.t0, now - 60000);
  eq(v.metres, 850);
  eq(v.unsure, false);
  eq(M().parseTimeControl(JSON.stringify({ t0: 1, metres: 0, unsure: true }), now).unsure, true);
});

test("time control text", () => {
  eq(M().timeControlText(2345.4, 14 * 60000 + 59000), "2.345 m · 14 min");
  eq(M().timeControlText(0, 0), "0 m · 0 min");
});

test("nearest point on a line: inside a segment and at an end", () => {
  const [q, d] = M().nearestOnSegment([5, 3], [0, 0], [10, 0]);
  eq(q[0], 5); eq(q[1], 0); eq(d, 3);
  const [q2, d2] = M().nearestOnSegment([13, 4], [0, 0], [10, 0]);
  eq(q2[0], 10); eq(d2, 5);
});

test("partDistance: point, line and area corners", () => {
  const p = [100, 100];
  eq(M().partDistance({ shape: M().POINT, xy: [[103, 104]] }, p).d, 5);
  const line = M().partDistance({ shape: M().LINE, xy: [[0, 0], [100, 90], [200, 90]] }, p);
  eq(line.d, 10); eq(line.at[0], 100); eq(line.at[1], 90);
  // A building 20 m east: its west wall is 20 m away, but its nearest corner is what counts (decision 2026-11-20).
  const house = M().partDistance({ shape: M().CORNERS, xy: [[120, 80], [140, 80], [140, 130], [120, 130]] }, p);
  near(house.d, Math.hypot(20, 20), 1e-9);
});

const TYPES = ["Trægruppe", "Sti", "Vandløb/grøft", "Højdekurve", "Bygning"];
const SW0 = [600000, 6200000];

function lm(parts) {
  return M().landmarks(parts, TYPES, SW0, 640);
}

function at(list) {
  return list.map((c) => `${c.key}@${Math.round(c.at[0] - SW0[0])},${Math.round(c.at[1] - SW0[1])}`).sort().join(" ");
}

const P = (x, y) => [SW0[0] + x, SW0[1] + y];

test("landmarks: points and area corners as they are", () => {
  const got = lm([
    { object: 1, type: 0, shape: M().POINT, xy: [P(10, 20)] },
    { object: 2, type: 4, shape: M().CORNERS, xy: [P(100, 100), P(120, 100), P(120, 130)] },
  ]);
  eq(at(got), "o1@10,20 o2@100,100 o2@120,100 o2@120,130");
});

test("landmarks: a line gives its ends and bends, never a place in the middle", () => {
  // A path: straight east, a 90° bend, a 10° wiggle, then on to its end.
  const got = lm([{ object: 3, type: 1, shape: M().LINE,
    xy: [P(100, 100), P(200, 100), P(200, 200), P(210, 257), P(220, 300)] }]);
  eq(at(got), "o3@100,100 o3@200,100 o3@220,300");
});

test("landmarks: an end where S3 cut the line at a cell edge is no end", () => {
  const got = lm([{ object: 4, type: 2, shape: M().LINE, xy: [P(0, 300), P(300, 300), P(640, 310)] }]);
  eq(at(got), "");
  const got2 = lm([{ object: 4, type: 2, shape: M().LINE, xy: [P(50, 640), P(50, 400)] }]);
  eq(at(got2), "o4@50,400");
});

test("landmarks: where two lines cross; contours never count", () => {
  const got = lm([
    { object: 5, type: 1, shape: M().LINE, xy: [P(0, 200), P(640, 200)] },            // path, cut at both ends
    { object: 6, type: 2, shape: M().LINE, xy: [P(300, 0), P(300, 640)] },            // stream, cut at both ends
    { object: 7, type: 3, shape: M().LINE, xy: [P(100, 100), P(500, 500)] },          // contour: crosses both
    { object: 8, type: 3, shape: M().POINT, xy: [P(320, 320)] },
  ]);
  eq(at(got), "x5_6_600300_6200200@300,200");
  eq(M().landmarkName(got[0].types, TYPES), "Sti × Vandløb/grøft");
});

test("nearestLandmarks: one per object, nothing nearer than 20 m, the right 3", () => {
  const cands = lm([
    { object: 1, type: 4, shape: M().CORNERS, xy: [P(10, 0), P(30, 0)] },     // a house: 10 m and 30 m corners
    { object: 2, type: 0, shape: M().POINT, xy: [P(0, 15)] },                 // a tree 15 m away: not shown
    { object: 3, type: 0, shape: M().POINT, xy: [P(0, 50)] },
    { object: 4, type: 0, shape: M().POINT, xy: [P(0, 60)] },
    { object: 5, type: 0, shape: M().POINT, xy: [P(0, 70)] },
  ]);
  const got = M().nearestLandmarks(cands, P(0, 0), 3, 20, 2000);
  eq(got.map((o) => `${o.key}:${Math.round(o.d)}`).join(" "), "o1:30 o3:50 o4:60");
});

test("searchObjects: a nearer landmark in the neighbour cell beats one in the car's own cell", () => {
  const grid = { origin: [400000, 6420000], cell: 640, col0: 300, row0: 400, cols: 3, rows: 3 };
  // Car in the middle cell (1, 1), 10 m from its east edge.
  const x0 = 400000 + 301 * 640, y1 = 6420000 - 401 * 640;
  const car = [x0 + 630, y1 - 320];
  const cells = {
    "1_1": [{ key: "o1", types: [0], at: [x0 + 330, y1 - 320] }],        // 300 m west
    "2_1": [{ key: "o2", types: [0], at: [x0 + 670, y1 - 320] }],        // 40 m east
  };
  const r = M().searchObjects(grid, (i, j) => cells[`${i}_${j}`] || [], car, 3, 2000, 20);
  eq(r.objects[0].key, "o2");
  near(r.objects[0].d, 40, 1e-6);
  eq(r.objects[1].key, "o1");
  eq(r.missing.length, 0);
  const r2 = M().searchObjects(grid, (i, j) => (i === 1 && j === 1 ? cells["1_1"] : undefined), car, 3, 2000, 20);
  eq(r2.missing.length, 8);
});

test("searchObjects: nothing further than the limit", () => {
  const grid = { origin: [400000, 6420000], cell: 640, col0: 0, row0: 0, cols: 20, rows: 20 };
  const car = [400000 + 5 * 640 + 320, 6420000 - 5 * 640 - 320];
  const far = [{ key: "o1", types: [0], at: [car[0] + 2500, car[1]] }];
  const r = M().searchObjects(grid, (i, j) => (i === 9 && j === 5 ? far : []), car, 3, 2000, 20);
  eq(r.objects.length, 0);
});

test("Intersections: bad files are refused", () => {
  const bad = (doc) => {
    try { new (M().Intersections)(doc, [0, 0, 1000, 1000]); } catch (e) { if (e.code === "BAD_INTERSECTIONS") return; throw e; }
    throw new Error("not refused");
  };
  bad(null);
  bad({ format: 2, crs: "EPSG:25832", count: 0, points: [] });
  bad({ format: 1, crs: "EPSG:25832", count: 1, points: [[1, 2]] });
  bad({ format: 1, crs: "EPSG:25832", count: 1, points: [[1, 2, 2]] });
  bad({ format: 1, crs: "EPSG:25832", count: 1, points: [[1, "2", 3]] });
  bad({ format: 1, crs: "EPSG:25832", count: 2, points: [[1, 2, 3]] });
  bad({ format: 1, crs: "EPSG:25832", count: 1, points: [[5000, 2, 3]] });
  const ok = new (M().Intersections)({ format: 1, crs: "EPSG:25832", count: 1, points: [[500, 500, 4]] }, [0, 0, 1000, 1000]);
  eq(ok.nearest([510, 500], 20).arms, 4);
  eq(ok.nearest([530, 500], 20), null);
});

test("counter: a straight 300 m road with an intersection at 100 m gives 200 m", () => {
  const t = new (M().Tracker)(ix([[0, 100, 4]]));
  const st = run(t, drive([[0, 0], [0, 300]], 12));
  eq(st.sinceKind, "kryds");
  near(st.since, 200, 3);
  eq(st.sinceSure, true);
});

test("counter (S8): a 90° turn is found at the corner (within 10 m) but no longer starts the counter", () => {
  const t = new (M().Tracker)(null);
  const st = run(t, drive([[0, 0], [0, 150], [150, 150]], 10));
  eq(st.sinceKind, null);
  eq(st.since, null);
  near(t.turn.xy[0], 0, 10); near(t.turn.xy[1], 150, 10);
});

test("counter: a slow 90° turn at 6 km/h is also found", () => {
  const t = new (M().Tracker)(null);
  const st = run(t, drive([[0, 0], [0, 120], [-120, 120]], 1.7));
  eq(st.sinceKind, null);
  near(t.turn.s, 120, 10);
});

test("counter: a gentle 20° bend is no turn", () => {
  const t = new (M().Tracker)(null);
  const a = 20 * Math.PI / 180;
  run(t, drive([[0, 0], [0, 200], [200 * Math.sin(a), 200 + 200 * Math.cos(a)]], 12));
  eq(t.turn, null);
});

test("counter: a turn at an intersection counts as the intersection", () => {
  const t = new (M().Tracker)(ix([[0, 150, 3]]));
  const st = run(t, drive([[0, 0], [0, 150], [150, 150]], 10));
  eq(st.sinceKind, "kryds");
  near(st.since, 150, 3);
});

test("counter: through a roundabout the counter starts at its last point", () => {
  // Four junction points on a circle of 15 m; the car goes round the east side and leaves to the north.
  const t = new (M().Tracker)(ix([[0, 85, 3], [15, 100, 3], [0, 115, 3], [-15, 100, 3]]));
  const st = run(t, drive([[0, 0], [0, 85], [10.6, 89.4], [15, 100], [10.6, 110.6], [0, 115], [0, 250]], 8));
  eq(st.sinceKind, "kryds");
  near(st.since, 135, 5);
});

function noisy(fixes, metres, seed0) {
  let seed = seed0 || 11;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 - 0.5; };
  return fixes.map((f) => Object.assign({}, f, { xy: [f.xy[0] + 2 * metres * rnd(), f.xy[1] + 2 * metres * rnd()] }));
}

test("counter: GPS noise of ±3 m on a straight 2 km road gives no turn (50 and 20 km/h)", () => {
  for (const speed of [14, 5.5]) {
    const t = new (M().Tracker)(null);
    run(t, noisy(drive([[0, 0], [300, 2000]], speed), 3));
    eq(t.turn, null);
  }
});

test("counter: a 90° turn with ±3 m GPS noise is found within 15 m", () => {
  const t = new (M().Tracker)(null);
  run(t, noisy(drive([[0, 0], [0, 200], [200, 200]], 8), 3, 5));
  near(t.turn.s, 200, 15);
});

test("counter: standing still with GPS jitter adds nothing", () => {
  const t = new (M().Tracker)(null);
  run(t, drive([[0, 0], [0, 100]], 10));
  const before = t.state().driven;
  let seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 - 0.5; };
  for (let k = 0; k < 60; k++) {
    t.update({ t: 2000000 + k * 1000, xy: [6 * rnd(), 100 + 6 * rnd()], speed: 0, course: 0, sure: true });
  }
  eq(t.state().driven, before);
});

test("counter: a GPS jump is not counted as driving and makes the counter unsure", () => {
  const t = new (M().Tracker)(ix([[0, 50, 4]]));
  run(t, drive([[0, 0], [0, 200]], 10));
  const before = t.state().driven;
  t.update({ t: 1000000 + 21 * 1000, xy: [3000, 200], speed: null, course: null, sure: true });   // 2.8 km in 1 s
  eq(t.state().driven, before);
  eq(t.state().sinceSure, false);
  eq(t.state().breaks, 1);                           // the time control turns unsure (security review H1)
  const st = run(t, drive([[3000, 200], [3000, 300]], 10, { t0: 1000000 + 22 * 1000 }));
  near(st.driven - before, 100, 1);
});

test("counter: a gap of more than 5 s makes it unsure until the next intersection", () => {
  const t = new (M().Tracker)(ix([[0, 50, 4], [0, 400, 4]]));
  run(t, drive([[0, 0], [0, 200]], 10));
  eq(t.state().sinceSure, true);
  eq(t.state().breaks, 0);
  run(t, drive([[0, 260], [0, 300]], 10, { t0: 1000000 + 30 * 1000 }));
  eq(t.state().sinceSure, false);
  eq(t.state().breaks, 1);
  const st = run(t, drive([[0, 300], [0, 500]], 10, { t0: 1000000 + 40 * 1000 }));
  eq(st.sinceSure, true);
  near(st.since, 100, 3);
});

test("driving direction: GPS course above 10 km/h, kept below it", () => {
  const t = new (M().Tracker)(null);
  t.update({ t: 1000, xy: [0, 0], speed: 15, course: 90, sure: true });
  t.update({ t: 2000, xy: [15, 0], speed: 15, course: 90, sure: true });
  eq(t.state().heading, 90);
  t.update({ t: 3000, xy: [16, 0], speed: 1, course: 180, sure: true });
  eq(t.state().heading, 90);
  t.update({ t: 4000, xy: [17, 0], speed: 2.5, course: 180, sure: true });     // 9 km/h
  eq(t.state().heading, 90);
  t.update({ t: 5000, xy: [17, -5], speed: 3, course: 180, sure: true });       // 10.8 km/h
  eq(t.state().heading, 180);
});

test("driving direction: a kept direction is unsure after a slow turn or a gap (security review H1)", () => {
  const t = new (M().Tracker)(null);
  run(t, drive([[0, 0], [0, 200]], 12));
  eq(t.state().headingSure, true);
  const st = run(t, drive([[0, 200], [120, 200]], 2, { t0: 2000000 }));        // 7 km/h right turn
  eq(st.heading, 0);
  eq(st.headingSure, false);
  const back = run(t, drive([[120, 200], [400, 200]], 12, { t0: 3000000 }));   // faster again: measured anew
  eq(back.heading, 90);
  eq(back.headingSure, true);
  run(t, drive([[600, 200], [700, 200]], 2, { t0: 3000000 + 60 * 1000 }));      // gap, then slow
  eq(t.state().headingSure, false);
});

test("driving direction: no GPS course gives the track's direction", () => {
  const t = new (M().Tracker)(null);
  const st = run(t, drive([[0, 0], [100, 100]], 12, { noCourse: true }));
  near(st.heading, 45, 0.5);
});

test("driving direction: unknown before the car has moved; unsure fixes are not used", () => {
  const t = new (M().Tracker)(null);
  eq(t.update({ t: 1000, xy: [0, 0], speed: 0, course: null, sure: true }).headingKnown, false);
  t.update({ t: 2000, xy: [0, 50], speed: 20, course: 0, sure: false });
  eq(t.state().headingKnown, false);
  eq(t.state().driven, 0);
});

// ---------- objreader.js (S5) ----------

function R() {
  if (typeof OBJREADER === "undefined") throw new Error("objreader.js not loaded");
  return OBJREADER;
}

// A small objects.bin, written here apart from the reader (the browser run also reads one from S3's Python writer).
// cells: [[parts of cell 0], [parts of cell 1], ...], a part: [object, type, shape, [[x, y], ...] in decimetres].
function makeObjects(cols, rows, cells, nObjects, nTypes) {
  const parts = [], verts = [], table = [];
  for (const cell of cells) {
    table.push([parts.length, cell.length]);
    for (const [object, type, shape, v] of cell) {
      parts.push([object, type, shape, v.length, verts.length]);
      for (const xy of v) verts.push(xy);
    }
  }
  const nCells = cols * rows;
  const size = 32 + nCells * 8 + parts.length * 12 + verts.length * 4;
  const b = new Uint8Array(size);
  const dv = new DataView(b.buffer);
  for (let i = 0; i < 8; i++) b[i] = "BILOOBJ1".charCodeAt(i);
  [cols, rows, parts.length, verts.length, nObjects, nTypes].forEach((v, k) => dv.setUint32(8 + 4 * k, v, true));
  table.forEach(([f, c], k) => { dv.setUint32(32 + 8 * k, f, true); dv.setUint32(36 + 8 * k, c, true); });
  const pAt = 32 + nCells * 8;
  parts.forEach(([o, t, sh, n, f], k) => {
    dv.setUint32(pAt + 12 * k, o, true); dv.setUint8(pAt + 12 * k + 4, t); dv.setUint8(pAt + 12 * k + 5, sh);
    dv.setUint16(pAt + 12 * k + 6, n, true); dv.setUint32(pAt + 12 * k + 8, f, true);
  });
  const vAt = pAt + parts.length * 12;
  verts.forEach(([x, y], k) => { dv.setUint16(vAt + 4 * k, x, true); dv.setUint16(vAt + 4 * k + 2, y, true); });
  const meta = {
    format: 1, crs: "EPSG:25832", cell_m: 640, vertex_unit_m: 0.1,
    grid: { col0: 461, row0: 405, cols, rows, origin: [400000.0, 6420000.0] },
    types: Array.from({ length: nTypes }, (_, k) => ({ id: k, name: `Type ${k}`, shape: "point" })),
    counts: { objects: nObjects, parts: parts.length, vertices: verts.length },
    layout: { header: 32, cell_table: 32, parts: pAt, vertices: vAt }, bytes: size,
  };
  return { bytes: b, meta, pAt, vAt };
}

const OBJ_CELLS = [
  [[0, 0, 0, [[100, 200]]], [1, 1, 1, [[0, 0], [6400, 6400]]]],
  [[1, 1, 1, [[0, 0], [10, 6400]]], [2, 2, 2, [[10, 10], [60, 10], [60, 90]]]],
];

function readAllCells(o) {
  const meta = R().checkMeta(o.meta, o.bytes.length);
  R().checkHeader(o.bytes.subarray(0, 32), meta);
  const table = R().readCellTable(o.bytes.subarray(32, 32 + meta.cols * meta.rows * 8), meta);
  const out = [];
  for (let k = 0; k < meta.cols * meta.rows; k++) {
    const first = table[2 * k], count = table[2 * k + 1];
    const pb = o.bytes.subarray(meta.partsAt + first * 12, meta.partsAt + (first + count) * 12);
    const [lo, hi] = R().vertexRange(pb, meta);
    const vb = o.bytes.subarray(meta.verticesAt + lo * 4, meta.verticesAt + hi * 4);
    out.push(R().decodeCell(meta, k % meta.cols, Math.floor(k / meta.cols), pb, vb, lo));
  }
  return out;
}

test("objects: written parts read back with metre coordinates", () => {
  const o = makeObjects(2, 1, OBJ_CELLS, 3, 3);
  const cells = readAllCells(o);
  eq(cells[0].length, 2);
  eq(cells[1].length, 2);
  // Cell (0, 0) is level-0 tile 461/405: south-west corner 400000 + 461 * 640, 6420000 - 406 * 640.
  const sw = [695040, 6160160];
  const p = cells[0][0];
  eq(p.object, 0); eq(p.shape, 0);
  near(p.xy[0][0], sw[0] + 10, 1e-6); near(p.xy[0][1], sw[1] + 20, 1e-6);
  near(cells[0][1].xy[1][0], sw[0] + 640, 1e-6);
  eq(cells[1][1].xy.length, 3);
  near(cells[1][1].xy[2][1], sw[1] + 9, 1e-6);
  near(cells[1][1].xy[0][0], sw[0] + 640 + 1, 1e-6);
});

test("objects: wrong layout, size, magic and counts are refused", () => {
  const code = (fn) => {
    try { fn(); } catch (e) { if (e.code === "BAD_OBJECTS") return; throw e; }
    throw new Error("not refused");
  };
  const o = makeObjects(2, 1, OBJ_CELLS, 3, 3);
  code(() => R().checkMeta(o.meta, o.bytes.length - 1));                                   // cut off
  code(() => R().checkMeta(Object.assign({}, o.meta, { format: 2 }), o.bytes.length));
  code(() => R().checkMeta(Object.assign({}, o.meta, { layout: Object.assign({}, o.meta.layout, { parts: 40 }) }),
    o.bytes.length));
  code(() => R().checkMeta(Object.assign({}, o.meta, { grid: Object.assign({}, o.meta.grid, { origin: [0, 0] }) }),
    o.bytes.length));
  const meta = R().checkMeta(o.meta, o.bytes.length);
  const head = o.bytes.slice(0, 32);
  head[0] = 0x58;
  code(() => R().checkHeader(head, meta));
  const head2 = o.bytes.slice(0, 32);
  head2[24] = 9;                                                                            // objects count
  code(() => R().checkHeader(head2, meta));
  const table = o.bytes.slice(32, 48);
  new DataView(table.buffer).setUint32(12, 50, true);                                     // cell 1: 50 parts
  code(() => R().readCellTable(table, meta));
});

test("objects: a broken part or a vertex outside its cell is refused", () => {
  const code = (cells, nObjects) => {
    const o = makeObjects(2, 1, cells, nObjects === undefined ? 3 : nObjects, 3);
    try { readAllCells(o); } catch (e) { if (e.code === "BAD_OBJECTS") return; throw e; }
    throw new Error("not refused");
  };
  code([[[0, 0, 0, [[6401, 0]]]], []]);                         // outside the cell
  code([[[0, 0, 0, [[1, 1], [2, 2]]]], []]);                     // a point with 2 vertices
  code([[[0, 0, 1, [[1, 1]]]], []]);                             // a line with 1 vertex
  code([[[0, 5, 0, [[1, 1]]]], []]);                             // no type 5
  code([[[0, 0, 3, [[1, 1]]]], []]);                             // no shape 3
  code([[[7, 0, 0, [[1, 1]]]], []]);                             // object number past the count
});

// ---------- S8: road lines, leaving the road, the junctions ahead ----------

function RD() {
  if (typeof ROADS === "undefined") throw new Error("roads.js not loaded");
  return ROADS;
}

// roads.bin bytes, as prep/roadlines.py writes them: lines are [[x, y], ...] in metres; every line goes in every cell
// of the grid its segments' boxes touch.
function makeRoads(lines, origin, cols, rows) {
  const o = origin || [-1000, -1000];
  cols = cols || 5;
  rows = rows || 5;
  const cells = Array.from({ length: cols * rows }, () => []);
  lines.forEach((ln, id) => {
    const seen = new Set();
    for (let k = 0; k + 1 < ln.length; k++) {
      const c0 = Math.max(0, Math.floor((Math.min(ln[k][0], ln[k + 1][0]) - o[0]) / 640));
      const c1 = Math.min(cols - 1, Math.floor((Math.max(ln[k][0], ln[k + 1][0]) - o[0]) / 640));
      const r0 = Math.max(0, Math.floor((Math.min(ln[k][1], ln[k + 1][1]) - o[1]) / 640));
      const r1 = Math.min(rows - 1, Math.floor((Math.max(ln[k][1], ln[k + 1][1]) - o[1]) / 640));
      for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) seen.add(r * cols + c);
    }
    for (const c of [...seen].sort((a, b) => a - b)) cells[c].push(id);
  });
  const nv = lines.reduce((a, l) => a + l.length, 0);
  const nr = cells.reduce((a, l) => a + l.length, 0);
  const size = 64 + 4 * (lines.length + 1) + 8 * nv + 4 * (cols * rows + 1) + 4 * nr;
  const b = new Uint8Array(size);
  const dv = new DataView(b.buffer);
  "BILOROAD".split("").forEach((ch, i) => { b[i] = ch.charCodeAt(0); });
  [1, cols, rows, lines.length, nv, nr].forEach((v, i) => dv.setUint32(8 + 4 * i, v, true));
  dv.setFloat64(32, o[0], true); dv.setFloat64(40, o[1], true); dv.setFloat64(48, 640, true);
  let at = 64, start = 0;
  dv.setUint32(at, 0, true); at += 4;
  for (const l of lines) { start += l.length; dv.setUint32(at, start, true); at += 4; }
  for (const l of lines) for (const p of l) {
    dv.setInt32(at, Math.round((p[0] - o[0]) * 10), true); dv.setInt32(at + 4, Math.round((p[1] - o[1]) * 10), true); at += 8;
  }
  let cs = 0;
  dv.setUint32(at, 0, true); at += 4;
  for (const c of cells) { cs += c.length; dv.setUint32(at, cs, true); at += 4; }
  for (const c of cells) for (const id of c) { dv.setUint32(at, id, true); at += 4; }
  return b;
}

function roadsOf(lines) {
  return new (RD().Roads)(makeRoads(lines));
}

test("roads: lines read back to a tenth of a metre; a box finds its lines", () => {
  const r = roadsOf([[[0, 0], [100.04, 0], [100.04, 50]], [[-900, -900], [-890, -900]]]);
  eq(r.lines, 2);
  const p = r.xy(1);
  near(p[0], 100, 0.051); near(p[1], 0, 1e-9);
  eq([...r.linesNear([50, 0], 5)].join(","), "0");
  eq([...r.linesNear([-895, -900], 5)].join(","), "1");
  near(r.distanceTo([50, 12], 30), 12, 1e-9);
  eq(r.distanceTo([50, 40], 30), Infinity);
});

test("roads: damaged files are refused", () => {
  const good = makeRoads([[[0, 0], [100, 0]], [[0, 0], [0, 100]]]);
  const bad = (change) => {
    const b = good.slice();
    change(b, new DataView(b.buffer));
    try { new (RD().Roads)(b); } catch (e) { if (e.code === "BAD_ROADS") return; throw e; }
    throw new Error("not refused");
  };
  bad((b) => { b[0] = 88; });                                           // magic
  bad((b, dv) => dv.setUint32(8, 2, true));                             // format
  bad((b, dv) => dv.setUint32(68, 1, true));                            // line 0 with one point
  bad((b, dv) => dv.setUint32(b.length - 4, 7, true));                  // a ref to line 7 of 2
  bad((b, dv) => dv.setFloat64(48, 500, true));                         // cell size
  const longer = new Uint8Array(good.length + 4);
  longer.set(good);
  try { new (RD().Roads)(longer); throw new Error("not refused"); } catch (e) { eq(e.code, "BAD_ROADS"); }
  new (RD().Roads)(good);
});

test("roads: the car is matched to the road going its way, also between two roads 15 m apart", () => {
  const r = roadsOf([[[0, 0], [0, 500]], [[15, 0], [15, 500]], [[0, 200], [300, 200]]]);
  const m = RD().match(r, [4, 100], 0);
  eq(m.line, 0); eq(m.sign, 1); near(m.d, 4, 1e-9);
  eq(RD().match(r, [11, 100], 180).line, 1);
  eq(RD().match(r, [11, 100], 180).sign, -1);
  eq(RD().match(r, [100, 203], 90).line, 2);
  eq(RD().match(r, [100, 203], 30), null);            // the road goes east, the car north-east: more than 45°
  eq(RD().match(r, [100, 240], 90), null);            // 40 m away
  eq(RD().match(r, [4, 100], null), null);            // no direction yet
});

test("roads: the next 5 junctions on a straight road, along the road", () => {
  // A road north with side roads every 100 m (split at the junctions, as GeoDanmark is).
  const lines = [];
  for (let y = 0; y < 800; y += 100) lines.push([[0, y], [0, y + 100]]);
  for (let y = 100; y < 800; y += 100) lines.push([[0, y], [-200, y]]);
  const r = roadsOf(lines);
  const junctions = ix([1, 2, 3, 4, 5, 6, 7].map((k) => [0, 100 * k, 3]));
  const got = RD().ahead(r, junctions, RD().match(r, [2, 30], 0));
  eq(got.map(Math.round).join(","), "70,170,270,370,470");
  eq(M().aheadText(got), "70 · 170 · 270 · 370 · 470 m");
  eq(M().aheadText([]), "–");
  eq(M().aheadText([1234.4]), "1.234 m");
  // Driving south from y = 450: 50, 150, 250, 350 m back to the 4 junctions behind, then the road ends.
  eq(RD().ahead(r, junctions, RD().match(r, [0, 450], 180)).map(Math.round).join(","), "50,150,250,350");
});

test("roads: at a T-junction the road goes on along the straightest way; at a dead end it stops", () => {
  // North to a T at y = 200: east goes on with a 20° bend, west with 90°; then east ends after 300 m.
  const a = 20 * Math.PI / 180;
  const east = [200 + 300 * Math.cos(a) * Math.tan(a), 200 + 300 * Math.cos(a)];
  const r = roadsOf([[[0, 0], [0, 200]], [[0, 200], [-300, 200]], [[0, 200], east], [[0, 600], [0, 700]]]);
  const junctions = ix([[0, 200, 3], [0, 650, 3]]);
  const got = RD().ahead(r, junctions, RD().match(r, [0, 50], 0));
  eq(got.map(Math.round).join(","), "150");          // the T, then the end of the road: nothing more
  const o = RD().onward(r, [0, 200], 0, { line: 0, sign: 1 });
  eq(o.line, 2);
});

test("roads: a T on an unsplit road and a fork follow the road the car is on, or the straightest", () => {
  // One unsplit road east with a side road ending on its inner vertex at x = 100 (S2 counts it).
  const r = roadsOf([[[0, 0], [100, 0], [400, 0]], [[100, 0], [100, 200]]]);
  const junctions = ix([[100, 0, 3]]);
  eq(RD().ahead(r, junctions, RD().match(r, [20, 0], 90)).map(Math.round).join(","), "80");
  // From the side road south onto the unsplit road: west 90°, east 90°: either, but just one, and not back north.
  const m = RD().match(r, [100, 150], 180);
  eq(RD().ahead(r, junctions, m).map(Math.round).join(","), "150");
});

test("roads: through a roundabout each junction counts once, the distances grow and the walk ends", () => {
  // A square "roundabout" of 4 lines with an arm at each corner; the car comes in from the south.
  const sq = [[0, 0], [30, 0], [30, 30], [0, 30]];
  const lines = [];
  for (let k = 0; k < 4; k++) lines.push([sq[k], sq[(k + 1) % 4]]);
  lines.push([[0, -300], [0, 0]], [[30, 0], [330, 0]], [[30, 30], [30, 330]], [[0, 30], [-300, 30]]);
  const r = roadsOf(lines);
  const junctions = ix(sq.map((p) => [p[0], p[1], 3]));
  const got = RD().ahead(r, junctions, RD().match(r, [0, -100], 0));
  eq(Math.round(got[0]), 100);
  eq(got.length >= 2 && got.length <= 4, true);
  for (let k = 1; k < got.length; k++) eq(got[k] > got[k - 1], true);
});

test("counter (S8): leaving the road for 30 m starts the counter where the car left it; rejoining does not", () => {
  const r = roadsOf([[[0, -500], [0, 500]]]);
  const t = new (M().Tracker)(ix([[0, -400, 3]]), r);
  run(t, drive([[0, -450], [0, 0]], 10));
  eq(t.state().sinceKind, "kryds");
  // Off east along a field track at y = 0.
  let st = run(t, drive([[0, 0], [100, 0]], 10, { t0: 1000000 + 46 * 1000 }));
  eq(st.offRoad, true);
  eq(st.sinceKind, "vej");
  near(st.since, 100, 11);
  near(st.event.xy[0], 0, 11);
  // Back onto the road and on north: still counting from where it left.
  st = run(t, drive([[100, 0], [100, 100], [0, 100], [0, 300]], 10, { t0: 1000000 + 57 * 1000 }));
  eq(st.offRoad, false);
  eq(st.sinceKind, "vej");
  near(st.since, 500, 15);
});

test("counter (S8): GPS noise next to the road does not count as leaving it", () => {
  const r = roadsOf([[[0, -500], [0, 1500]]]);
  const t = new (M().Tracker)(null, r);
  const st = run(t, noisy(drive([[8, -450], [8, 1400]], 12), 6, 3));
  eq(st.offRoad, false);
  eq(st.sinceKind, null);
});

test("counter (S8): without road lines (an older package) nothing is said about leaving the road", () => {
  const t = new (M().Tracker)(null, null);
  const st = run(t, drive([[0, 0], [500, 0]], 10));
  eq(st.offRoad, false);
  eq(st.sinceKind, null);
});

test("roads (security review M1): a cell with too many points, a repeated point or a far point is refused", () => {
  const refused = (lines) => {
    try { roadsOf(lines); } catch (e) { if (e.code === "BAD_ROADS") return; throw e; }
    throw new Error("not refused");
  };
  const many = [];
  for (let k = 0; k < 26000; k++) many.push([[0, k * 0.01 % 50], [1 + k * 0.01 % 50, 1]]);
  refused(many);                                                    // 52,000 points in one cell
  refused([[[0, 0], [0, 0], [10, 0]]]);                             // a repeated point
  refused([[[0, 0], [0, 60000]]]);                                  // 60 km outside
});

test("roads (security review M1): a look ahead over many lines meeting at one point ends quickly", () => {
  const lines = [[[0, -100], [0, 0]]];
  for (let k = 0; k < 2000; k++) lines.push([[0, 0], [Math.sin(k) * 50, 10 + Math.abs(Math.cos(k)) * 50]]);
  const r = roadsOf(lines);
  const junctions = ix([[0, 0, 3]]);
  const t0 = Date.now();
  const got = RD().ahead(r, junctions, RD().match(r, [0, -50], 0));
  eq(Math.round(got[0]), 50);
  eq(Date.now() - t0 < 2000, true);
});

test("roads (security review L1): the look ahead stops where the road only goes on with a sharp turn", () => {
  // North to a T at y = 100 (east and west, 90°), with a junction further along the east arm.
  const r = roadsOf([[[0, 0], [0, 100]], [[0, 100], [300, 100]], [[0, 100], [-300, 100]], [[300, 100], [300, 300]],
    [[300, 100], [600, 100]]]);
  const got = RD().ahead(r, ix([[0, 100, 3], [300, 100, 3]]), RD().match(r, [0, 20], 0));
  eq(got.map(Math.round).join(","), "80");
});

test("counter (security review M2): leaving the road during a GPS gap makes the counter unsure", () => {
  const r = roadsOf([[[0, -500], [0, 500]]]);
  const t = new (M().Tracker)(null, r);
  run(t, drive([[0, -450], [0, 0]], 10));
  // 20 s without GPS while the car turns off, then on along a field track.
  const st = run(t, drive([[150, 0], [300, 0]], 10, { t0: 1000000 + 66 * 1000 }));
  eq(st.offRoad, true);
  eq(st.sinceKind, "vej");
  eq(st.sinceSure, false);
});

// ---------- S7: map type files ----------

const MAPTYPE = {
  format: 1, type: "dtk50", label: "DTK50", kind: "raster",
  package: { created: MANIFEST.created, area: MANIFEST.area.slice() },
  levels: [0, 1, 2], grid: { origin: [400000, 6420000], tile_px: 512, metres_per_pixel: { 0: 1.25, 1: 2.5, 2: 5 } },
  tiles: { total: 2, per_level: { 0: 1, 2: 1 } },
};

function typeTar(doc, tiles) {
  return makeTar([["maptype.json", JSON.stringify(doc || MAPTYPE)],
    ...(tiles || [["tiles/dtk50_L2_115_101.png", png(600)], ["tiles/dtk50_L0_461_405.png", png(900)]])]);
}

function typeScan(bytes) {
  return pkg().scanTar(reader(bytes), bytes.length, "maptype");
}

const MAIN = () => pkg().checkManifest(MANIFEST, scan(goodTar()));

test("S7 classify: a map type file has its own fixed names and tile names", () => {
  eq(pkg().classify("maptype.json", "maptype").kind, "maptype");
  eq(pkg().classify("checksums.json", "maptype").kind, "checksums");
  const t = pkg().classify("tiles/vektor_L1_230_202.png", "maptype");
  eq(t.type, "vektor"); eq(t.level, 1); eq(t.key, "1_230_202");
  const h = pkg().classify("tiles/hoeje_L2_115_101.png", "maptype");
  eq(h.type, "hoeje"); eq(h.level, 2);
  eq(pkg().classify("tiles/lave_L1_230_202.png", "maptype").type, "lave");
  for (const bad of ["manifest.json", "tiles/kort25_L0_1_1.png", "tiles/hoje_L0_1_1.png", "objects/objects.bin",
    "tiles/dtk50_L0_1_1.png.tmp", "../maptype.json", "tiles/dtk50_L6_1_1.png"]) {
    throwsCode("UNKNOWN_PART", () => pkg().classify(bad, "maptype"));
  }
  // and a map type's names are no part of a race package
  throwsCode("UNKNOWN_PART", () => pkg().classify("maptype.json"));
  throwsCode("UNKNOWN_PART", () => pkg().classify("tiles/dtk50_L0_1_1.png"));
});

test("S7 scanTar: a map type file is read in its own mode", () => {
  const s = typeScan(typeTar());
  eq(s.tileCount, 2); eq(s.type, "dtk50");
  eq(Boolean(s.files.maptype), true);
  throwsCode("BAD_DESCRIPTION", () => typeScan(makeTar([["tiles/dtk50_L0_1_1.png", png(40)]])));
  throwsCode("UNKNOWN_PART", () => typeScan(typeTar(null, [["tiles/dtk50_L0_1_1.png", png(40)],
    ["tiles/vektor_L0_1_2.png", png(40)]])));
  throwsCode("UNKNOWN_PART", () => scan(typeTar()));        // not taken as a race package
});

test("S7 checkMapType: a good map type file gives its grid", () => {
  const t = pkg().checkMapType(MAPTYPE, typeScan(typeTar()), MAIN());
  eq(t.type, "dtk50"); eq(t.label, "DTK50"); eq(t.tiles, 2);
  eq(JSON.stringify(t.levels), "[0,1,2]"); eq(t.mpp[2], 5);
  const grid = pkg().tileGrid(t);
  eq(JSON.stringify(grid.resolutions), "[5,2.5,1.25]");
});

test("S7 checkMapType: the målebordsblade have levels 1 and 2 only", () => {
  const doc = Object.assign(JSON.parse(JSON.stringify(MAPTYPE)), { type: "lave", label: "Lave MB", levels: [1, 2],
    grid: { origin: [400000, 6420000], tile_px: 512, metres_per_pixel: { 1: 2.5, 2: 5 } } });
  const s = typeScan(typeTar(doc, [["tiles/lave_L2_115_101.png", png(600)], ["tiles/lave_L1_230_202.png", png(900)]]));
  const t = pkg().checkMapType(doc, s, MAIN());
  eq(t.label, "Lave MB"); eq(JSON.stringify(pkg().tileGrid(t).resolutions), "[5,2.5]");
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(Object.assign({}, doc, { levels: [0, 1, 2] }), s, MAIN()));
});

test("S7 checkMapType: it must belong to the stored package", () => {
  const s = typeScan(typeTar());
  const with_ = (change) => Object.assign(JSON.parse(JSON.stringify(MAPTYPE)), change);
  throwsCode("PACKAGE_FIRST", () => pkg().checkMapType(MAPTYPE, s, null));
  throwsCode("OTHER_PACKAGE", () => pkg().checkMapType(with_({ package: { created: "2026-12-19T10:00:00+00:00",
    area: MANIFEST.area } }), s, MAIN()));
  throwsCode("OTHER_PACKAGE", () => pkg().checkMapType(with_({ package: { created: MANIFEST.created,
    area: [690000, 6156000, 694000, 6160001] } }), s, MAIN()));
  throwsCode("OTHER_PACKAGE", () => pkg().checkMapType(with_({ package: null }), s, MAIN()));
});

test("S7 checkMapType: unknown types, other grids, levels and counts are refused", () => {
  const s = typeScan(typeTar());
  const with_ = (change) => Object.assign(JSON.parse(JSON.stringify(MAPTYPE)), change);
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ type: "hoje" }), s, MAIN()));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ type: "__proto__" }), s, MAIN()));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ format: 2 }), s, MAIN()));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ levels: [0, 1] }), s, MAIN()));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ grid: { origin: [400000, 6420000], tile_px: 512,
    metres_per_pixel: { 0: 1.25, 1: 2.5, 2: 4 } } }), s, MAIN()));
  throwsCode("BAD_DESCRIPTION", () => pkg().checkMapType(with_({ grid: { origin: [400001, 6420000], tile_px: 512,
    metres_per_pixel: { 0: 1.25, 1: 2.5, 2: 5 } } }), s, MAIN()));
  throwsCode("MISSING_TILES", () => pkg().checkMapType(with_({ tiles: { total: 3 } }), s, MAIN()));
  throwsCode("UNKNOWN_PART", () => pkg().checkMapType(with_({ type: "vektor" }), s, MAIN()));   // tiles are dtk50
});

test("S7 scanTar (security review L3): limits, PNG headers, duplicates and cut-off map type files", () => {
  const big = new Uint8Array(4096);
  big.set(header("maptype.json", pkg().LIMITS.maptype + 1), 0);
  throwsCode("TOO_BIG", () => typeScan(big));
  throwsCode("UNKNOWN_PART", () => typeScan(typeTar(null, [["tiles/dtk50_L0_1_1.png", "GIF89a"]])));
  throwsCode("UNKNOWN_PART", () => typeScan(typeTar(null, [["tiles/dtk50_L0_1_1.png", png(100, 30000, 30000)]])));
  throwsCode("UNKNOWN_PART", () => typeScan(makeTar([["maptype.json", "{}"], ["maptype.json", "{}"]])));
  throwsCode("UNKNOWN_PART", () => typeScan(typeTar(null, [["tiles/dtk50_L0_1_1.png", png(40)],
    ["tiles/dtk50_L0_1_1.png", png(40)]])));
  const bytes = typeTar();
  throwsCode("CUT", () => typeScan(bytes.subarray(0, bytes.length - 1024)));
  throwsCode("UNKNOWN_PART", () => typeScan(makeTar([["maptype.json", "{}"], ["checksums.json", "{}"],
    ["tiles/dtk50_L0_1_1.png", png(40)]])));
});

// ---------- S9: numbers on the map ----------

test("S9 roads: the junctions ahead come with their place on the map", () => {
  const lines = [];
  for (let y = 0; y < 800; y += 100) lines.push([[0, y], [0, y + 100]]);
  for (let y = 100; y < 800; y += 100) lines.push([[0, y], [-200, y]]);
  const r = roadsOf(lines);
  const junctions = ix([1, 2, 3, 4, 5, 6, 7].map((k) => [0, 100 * k, 3]));
  const got = RD().aheadAt(r, junctions, RD().match(r, [2, 30], 0));
  eq(got.map((a) => `${Math.round(a.d)}@${a.xy[0]},${a.xy[1]}`).join(" "),
    "70@0,100 170@0,200 270@0,300 370@0,400 470@0,500");
  // ahead() still gives the distances alone.
  eq(RD().ahead(r, junctions, RD().match(r, [2, 30], 0)).map(Math.round).join(","), "70,170,270,370,470");
});

test("S9 labels: the side away from the car (screen y down)", () => {
  const u = (car, at) => { const v = M().awayFromCar(car, at); return `${v[0].toFixed(2)},${v[1].toFixed(2)}`; };
  eq(u([0, 0], [100, 0]), "1.00,0.00");      // east of the car: label to the right
  eq(u([0, 0], [-100, 0]), "-1.00,0.00");    // west: to the left
  eq(u([0, 0], [0, 100]), "0.00,-1.00");     // north: above (screen y goes down)
  eq(u([0, 0], [0, 0]), "1.00,0.00");        // on the car: to the right
});

function boxesOverlap(a, b) {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
}

test("S9 labels: text starts beside the mark, away from the car, and never on the mark", () => {
  const [l, r] = M().placeLabels([
    { x: 100, y: 0, w: 80, h: 20, u: [1, 0], gap: 20 },
    { x: -100, y: 0, w: 80, h: 20, u: [-1, 0], gap: 20 },
  ]);
  eq(`${l.align} ${l.dx} ${l.dy}`, "left 20 0");
  eq(`${r.align} ${r.dx} ${r.dy}`, "right -20 0");
  eq(`${l.box.x0} ${l.box.x1} ${l.box.y0} ${l.box.y1}`, "120 200 -10 10");
  eq(`${r.box.x0} ${r.box.x1}`, "-200 -120");
  // Straight above the car: the text sits above the ring, centred.
  const [up] = M().placeLabels([{ x: 0, y: -100, w: 80, h: 20, u: [0, -1], gap: 20 }]);
  eq(`${up.align} ${up.dx} ${up.dy}`, "center 0 -30");
});

test("S9 labels: labels that would overlap are moved apart, the first ones stay", () => {
  const items = [
    { x: 100, y: 0, w: 80, h: 22, u: [1, 0], gap: 20 },
    { x: 105, y: 5, w: 120, h: 20, u: [1, 0.1], gap: 20 },
    { x: 110, y: -4, w: 60, h: 20, u: [1, -0.1], gap: 20 },
    { x: 95, y: 2, w: 60, h: 20, u: [1, 0], gap: 8 },
  ];
  const got = M().placeLabels(items);
  eq(`${got[0].dx} ${got[0].dy}`, "20 0");
  for (let a = 0; a < got.length; a++) {
    for (let b = a + 1; b < got.length; b++) {
      if (boxesOverlap(got[a].box, got[b].box)) throw new Error(`labels ${a} and ${b} overlap`);
    }
  }
  // Moved by whole lines only, not far.
  for (const g of got) if (Math.abs(g.dy) > 100) throw new Error(`moved too far: ${g.dy}`);
});

test("S9 labels: a label is never put on another mark's ring", () => {
  const got = M().placeLabels([
    { x: 0, y: 0, w: 100, h: 20, u: [1, 0], gap: 20 },
    { x: 60, y: 0, w: 40, h: 20, u: [1, 0], gap: 20, ring: 16 },
  ]);
  const ring = { x0: 44, x1: 76, y0: -16, y1: 16 };
  if (boxesOverlap(got[0].box, ring)) throw new Error("label 1 covers ring 2");
});

test("S9 labels: a label moved away from another label does not land on its own mark or on the car", () => {
  // The X straight below the car; another label already takes the place below the X.
  const got = M().placeLabels([
    { x: 40, y: 85, w: 120, h: 22, u: [1, 0], gap: 0 },
    { x: 0, y: 52, w: 70, h: 28, u: [0, 1], gap: 19, ring: 11 },
  ], [{ x0: -12, x1: 12, y0: -12, y1: 12 }]);
  const own = { x0: -11, x1: 11, y0: 41, y1: 63 };
  const car = { x0: -12, x1: 12, y0: -12, y1: 12 };
  if (boxesOverlap(got[1].box, own)) throw new Error(`label covers its own mark: ${JSON.stringify(got[1].box)}`);
  if (boxesOverlap(got[1].box, car)) throw new Error("label covers the car");
  if (boxesOverlap(got[1].box, got[0].box)) throw new Error("labels overlap");
});

test("S9 labels (security review L2): 9 crowded labels never overlap; the ones without room are left out", () => {
  const items = [];
  for (let k = 0; k < 9; k++) items.push({ x: 30 + k * 3, y: k * 2, w: 110, h: 22, u: [1, 0], gap: 20, ring: 10 });
  const got = M().placeLabels(items, [{ x0: -12, x1: 12, y0: -12, y1: 12 }]);
  const shown = got.filter((g) => !g.hidden);
  eq(got[0].hidden, undefined);
  for (let a = 0; a < shown.length; a++) {
    for (let b = a + 1; b < shown.length; b++) {
      if (boxesOverlap(shown[a].box, shown[b].box)) throw new Error(`labels ${a} and ${b} overlap`);
    }
  }
  if (shown.length === got.length) throw new Error("expected some labels to be left out");
});

test("S9 labels: object text is direction and distance", () => {
  eq(M().objectLabel("H 45°", "320 m"), "45° · 320 m");
  eq(M().objectLabel("V 108°", "63 m"), "108° · 63 m");
  eq(M().objectLabel("Ligeud", "80 m"), "Ligeud · 80 m");
  eq(M().objectLabel("Bagud", "80 m"), "Bagud · 80 m");
  eq(M().objectLabel(null, "80 m"), "80 m");
});

const failed = results.filter((r) => !r.ok);
const list = document.getElementById("results");
for (const r of results) {
  const li = document.createElement("li");
  li.textContent = (r.ok ? "OK   " : "FAIL ") + r.name + (r.ok ? "" : " – " + r.message);
  li.className = r.ok ? "ok" : "fail";
  list.appendChild(li);
}
document.getElementById("summary").textContent =
  failed.length ? `${failed.length} of ${results.length} tests FAILED` : `All ${results.length} tests passed`;
document.title = failed.length ? "FAIL" : "PASS";
