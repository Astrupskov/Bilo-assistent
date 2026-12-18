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

test("textFor gives Danish text for every code, and a general one for others", () => {
  for (const code of Object.keys(pkg().TEXTS)) eq(pkg().textFor(code).length > 10, true);
  eq(pkg().textFor("SOMETHING"), pkg().TEXTS.FAILED);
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
