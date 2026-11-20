"use strict";

// Browser tests for s0lib.js (no npm). Open ipad/tests.html through the local web server.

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

test("fillBlock is repeatable", () => {
  const a = new Uint32Array(1000), b = new Uint32Array(1000);
  lib().fillBlock(3, 500, a);
  lib().fillBlock(3, 500, b);
  for (let i = 0; i < a.length; i++) eq(a[i], b[i]);
});

test("fillBlock differs between steps", () => {
  const a = new Uint32Array(64), b = new Uint32Array(64);
  lib().fillBlock(0, 0, a);
  lib().fillBlock(1, 0, b);
  let same = 0;
  for (let i = 0; i < a.length; i++) if (a[i] === b[i]) same++;
  if (same > 2) throw new Error(`${same} of 64 words equal`);
});

test("fillBlock does not repeat inside a step", () => {
  const a = new Uint32Array(4096);
  lib().fillBlock(0, 0, a);
  eq(new Set(a).size > 4000, true);
});

test("fillBlock gives the same words whatever the block split", () => {
  const whole = new Uint32Array(8), first = new Uint32Array(4), second = new Uint32Array(4);
  lib().fillBlock(7, 100, whole);
  lib().fillBlock(7, 100, first);
  lib().fillBlock(7, 104, second);
  for (let i = 0; i < 4; i++) { eq(first[i], whole[i]); eq(second[i], whole[i + 4]); }
});

test("checkBlock accepts correct data", () => {
  const a = new Uint32Array(256);
  lib().fillBlock(2, 1000, a);
  eq(lib().checkBlock(2, 1000, a), -1);
});

test("checkBlock finds one changed byte", () => {
  const a = new Uint32Array(256);
  lib().fillBlock(2, 1000, a);
  new Uint8Array(a.buffer)[517] ^= 1;
  eq(lib().checkBlock(2, 1000, a), 129);
});

test("checkBlock finds data from the wrong step", () => {
  const a = new Uint32Array(16);
  lib().fillBlock(4, 0, a);
  eq(lib().checkBlock(5, 0, a), 0);
});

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
