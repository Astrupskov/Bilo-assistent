// S5 local browser check of the measurements (agent's check; needs Node and Playwright, which the cloud session has).
// Serve ipad/ first:  python -m http.server 8765 --bind 127.0.0.1 --directory ipad
// Make the demo package: python tools/s5_demo_package.py
// Run:  node tools/s5_browser_check.js   -> screenshots in out/s5/, one line per check, exit code 1 on a failure.
"use strict";

const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "out", "s5");
const DEMO = path.join(ROOT, "packages", "s5-demo.bilo");
const EXPECTED = JSON.parse(fs.readFileSync(path.join(ROOT, "packages", "s5-demo.expected.json"), "utf-8"));
const URL = "http://127.0.0.1:8765/index.html";

let failures = 0;
function check(name, ok, detail) {
  console.log(`${ok ? "OK  " : "FAIL"} ${name}${detail ? " – " + detail : ""}`);
  if (!ok) failures++;
}

async function shot(page, name) {
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT, name) });
}

// The tar members of a .bilo file: [{name, at (header offset), size}].
function members(buf) {
  const out = [];
  for (let at = 0; at + 512 <= buf.length;) {
    const h = buf.subarray(at, at + 512);
    if (h.every((b) => b === 0)) break;
    const name = h.subarray(0, 100).toString("latin1").replace(/\0.*$/s, "");
    const size = parseInt(h.subarray(124, 136).toString("latin1").replace(/\0.*$/s, "").trim(), 8);
    out.push({ name, at, size });
    at += 512 + Math.ceil(size / 512) * 512;
  }
  return out;
}

async function importMsg(page, sel) {
  return (await page.textContent(sel)).trim();
}

async function importFile(page, file, sel) {
  await page.evaluate((s) => { document.querySelector(s).textContent = ""; }, sel);
  await page.setInputFiles(sel.startsWith("#more") ? "#file-more" : "#file-empty", file);
  await page.waitForFunction((s) => document.querySelector(s).textContent.length > 0, sel, { timeout: 30000 });
  return importMsg(page, sel);
}

// S9: the counter, the junctions ahead and the 3 map things are labels on the map (read from the map element).
async function panel(page) {
  return page.evaluate(() => {
    const labels = document.getElementById("map").__labels || [];
    const ev = labels.find((l) => l.kind === "event");
    return {
      labels,
      value: ev ? ev.text : "–",
      ahead: labels.filter((l) => l.kind === "junction").map((l) => l.text.replace(" m", "")).join(" · "),
      rows: labels.filter((l) => l.kind === "object").map((l) => {
        const parts = l.text.split(" · ");
        return { name: l.name, angle: parts.length > 1 ? parts[0] : "–", dist: parts[parts.length - 1] };
      }),
      note: document.getElementById("measure-note").textContent,
      unsure: document.getElementById("measure").classList.contains("unsure"),
      greyLabels: labels.filter((l) => l.grey).length,
      rotation: document.getElementById("map").__map.getView().getRotation(),
      track: (() => {
        const g = document.getElementById("map").__map.getLayers().item(1).getSource().getFeatures()[0].getGeometry();
        return g ? g.getCoordinates().length : 0;
      })(),
    };
  });
}

const metres = (text) => Number(text.replace(" m", "").replace(".", ""));
const degrees = (text) => (text === "Ligeud" ? 0 : text === "Bagud" ? 180 : Number(text.slice(0, -1)));

function labelsApart(labels) {
  for (let a = 0; a < labels.length; a++) {
    for (let b = a + 1; b < labels.length; b++) {
      const p = labels[a].box, q = labels[b].box;
      if (p.x0 < q.x1 && q.x0 < p.x1 && p.y0 < q.y1 && q.y0 < p.y1) return `${labels[a].text} / ${labels[b].text}`;
    }
  }
  return "";
}

function comparePanel(name, p, cp) {
  check(`${name}: junctions ahead written at the junctions: ${cp.ahead}`, (p.ahead ? `${p.ahead} m` : "–") === cp.ahead, p.ahead || "none");
  if (cp.since_kind === "vej") check(`${name}: note says the car is off the road`, p.note.includes("ikke på en vej"), p.note);
  check(`${name}: counter beside the X within 10 m of ${cp.since_m} m`, Math.abs(metres(p.value) - cp.since_m) <= 10, p.value);
  check(`${name}: 3 objects labelled on the map`, p.rows.length === 3, JSON.stringify(p.rows));
  cp.objects.forEach((o, k) => {
    const r = p.rows[k] || { name: "", angle: "", dist: "" };
    const da = Math.abs(degrees(r.angle) - Math.abs(o.rel));      // S9: no "H"/"V" on the map
    check(`${name}: object ${k + 1} has no H or V`, /^\d/.test(r.angle) || r.angle === "Ligeud" || r.angle === "Bagud", r.angle);
    check(`${name}: object ${k + 1} is ${o.name} ${o.angle} · ${Math.round(o.d)} m`,
      r.name === o.name && da <= 2 && Math.abs(metres(r.dist) - o.d) <= 5, `${r.name} ${r.angle} ${r.dist}`);
  });
  const clash = labelsApart(p.labels);
  check(`${name}: no two labels on top of each other`, clash === "", clash);
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const demo = fs.readFileSync(DEMO);
  const list = members(demo);
  const sums = list.find((m) => m.name === "checksums.json");
  check("the demo file ends with checksums.json", sums && list[list.length - 1] === sums);

  // A package from before S5 (no checksums), one with a changed byte in a tile and one in objects.bin.
  const old = Buffer.concat([demo.subarray(0, sums.at), Buffer.alloc(1024)]);
  const oldFile = path.join(OUT, "old.bilo");
  fs.writeFileSync(oldFile, old);
  const tile = list.find((m) => m.name.startsWith("tiles/"));
  const badTile = Buffer.from(demo);
  badTile[tile.at + 512 + 200] ^= 1;
  const badTileFile = path.join(OUT, "bad-tile.bilo");
  fs.writeFileSync(badTileFile, badTile);
  const bin = list.find((m) => m.name === "objects/objects.bin");
  const badBin = Buffer.from(demo);
  badBin[bin.at + 512 + bin.size - 2] ^= 1;        // a vertex
  const badBinFile = path.join(OUT, "bad-objects.bilo");
  fs.writeFileSync(badBinFile, badBin);

  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1180, height: 820 }, permissions: ["geolocation"],
    geolocation: { latitude: 55.53, longitude: 12.1, accuracy: 5 },
  });
  const page = await context.newPage();
  const problems = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("dialog", (d) => d.accept());

  await page.goto(URL);
  await page.waitForSelector("#empty:not([hidden])");

  const empty = "#empty [data-import-msg]";
  let msg = await importFile(page, oldFile, empty);
  check("a package without checksums is refused", msg.includes("ældre udgave"), msg);
  msg = await importFile(page, badTileFile, empty);
  check("a changed byte in a tile is found", msg.startsWith("Filen er blevet ødelagt"), msg);
  msg = await importFile(page, badBinFile, empty);
  check("a changed byte in objects.bin is found", msg.startsWith("Filen er blevet ødelagt"), msg);
  await shot(page, "1-damaged-file-refused.png");
  msg = await importFile(page, DEMO, empty);
  check("the demo package is imported", msg.includes("hentet"), msg);
  await page.waitForSelector("#measure:not([hidden])");

  // The app's object reader against S3's Python reader, part by part.
  const parts = await page.evaluate(async () => {
    const dir = await navigator.storage.getDirectory();
    const cur = JSON.parse(await (await (await dir.getFileHandle("current.json")).getFile()).text());
    const file = await (await dir.getFileHandle(`package-${cur.slot}.tar`)).getFile();
    const index = JSON.parse(await (await (await dir.getFileHandle(`index-${cur.slot}.json`)).getFile()).text());
    const readAt = async (o, n) => new Uint8Array(await file.slice(o, o + n).arrayBuffer());
    const [ia, is] = index.files["objects-index"];
    const [ba, bs] = index.files["objects-bin"];
    const r = await OBJREADER.ObjectReader.open(await file.slice(ia, ia + is).text(), readAt, ba, bs);
    const out = [];
    for (let j = 0; j < r.meta.rows; j++) {
      for (let i = 0; i < r.meta.cols; i++) {
        for (const p of await r.load(i, j)) out.push({ cell: [i, j], object: p.object, type: p.type, shape: p.shape, xy: p.xy });
      }
    }
    return out;
  });
  const same = parts.length === EXPECTED.parts.length && parts.every((p, k) => {
    const q = EXPECTED.parts[k];
    return p.cell[0] === q.cell[0] && p.cell[1] === q.cell[1] && p.object === q.object && p.type === q.type &&
      p.shape === q.shape && p.xy.length === q.xy.length &&
      p.xy.every((v, n) => Math.abs(v[0] - q.xy[n][0]) < 0.01 && Math.abs(v[1] - q.xy[n][1]) < 0.01);
  });
  check(`the app reads the same ${EXPECTED.parts.length} object parts as S3's Python reader`, same,
    `${parts.length} parts`);

  // Drive the route in 10 m steps (Chromium gives no speed or course: the app uses the track's direction).
  const toLatLon = (xy) => page.evaluate((p) => {
    const [lon, lat] = proj4(PKG.UTM32N, "EPSG:4326", p);
    return { latitude: lat, longitude: lon };
  }, xy);
  // Scales (round 2): the default is 1:10.000 at 132 points per inch; the test line is 20 mm = 103.9 points.
  const res = () => page.evaluate(() => document.getElementById("map").__map.getView().getResolution());
  check("the map starts at 1:10.000", Math.abs((await res()) - 10000 * 0.0254 / 132) < 1e-6, String(await res()));
  await page.click("#scales button[data-scale='5000']");
  check("1:5.000 shows 20 mm as 100 m", Math.abs((await res()) * 20 / 25.4 * 132 - 100) < 1e-6, String(await res()));
  await page.click("#more-open");
  const lineW = () => page.evaluate(() => document.getElementById("test-line").getBoundingClientRect().width);
  check("the test line is 20 mm at 132 points per inch", Math.abs((await lineW()) - 103.937) < 0.05, String(await lineW()));
  await shot(page, "1b-test-line.png");
  await page.fill("#measured", "16,2");
  await page.click("#measured-save");
  check("a measured 16,2 mm corrects the line and the scale",
    Math.abs((await lineW()) - 128.32) < 0.05 && Math.abs((await res()) - 5000 * 0.0254 / 162.963) < 1e-5,
    `${await lineW()} ${await res()}`);
  await page.click("#measured-reset");
  check("'Som fra start' sets it back", Math.abs((await lineW()) - 103.937) < 0.05);
  await page.click("#more-close");
  await page.click("#scales button[data-scale='10000']");

  // Time control at the start of the drive, once the car is there (the step from the old place is a jump).
  await context.setGeolocation(Object.assign(await toLatLon(EXPECTED.route[0]), { accuracy: 4 }));
  await page.waitForTimeout(600);
  await page.click("#tc-reset");

  // Record the tour: the driven track is drawn behind the car.
  await page.click("#more-open");
  await page.click("#record");
  await page.click("#more-close");
  const route = EXPECTED.route;
  const cps = EXPECTED.checkpoints;
  let cpNext = 0;
  for (let k = 0; k + 1 < route.length; k++) {
    const [a, b] = [route[k], route[k + 1]];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    for (let d = 0; d < len + 0.01; d += 10) {
      const xy = [a[0] + (b[0] - a[0]) * d / len, a[1] + (b[1] - a[1]) * d / len];
      await context.setGeolocation(Object.assign(await toLatLon(xy), { accuracy: 4 }));
      await page.waitForTimeout(150);
      const cp = cps[cpNext];
      if (cp && Math.hypot(xy[0] - cp.at[0], xy[1] - cp.at[1]) < 0.5) {
        await page.waitForTimeout(600);
        const p = await panel(page);
        comparePanel(`checkpoint ${cpNext + 1}`, p, cp);
        check(`checkpoint ${cpNext + 1}: the map stays north up`, p.rotation === 0, String(p.rotation));
        check(`checkpoint ${cpNext + 1}: the driven track is drawn behind the car`, p.track > 10, String(p.track));
        await shot(page, `${cpNext + 2}-checkpoint-${cpNext + 1}.png`);
        cpNext++;
      }
    }
  }
  check("both checkpoints reached", cpNext === cps.length);
  await page.waitForTimeout(1200);
  const tcText = (await page.textContent("#tc-value")).trim();
  check("time control: about 850 m driven, 0 min", Math.abs(metres(tcText.split(" · ")[0]) - 850) <= 10 &&
    tcText.endsWith("· 0 min"), tcText);
  check("time control: sure after a drive without GPS gaps",
    !(await page.$eval("#tc-value", (e) => e.classList.contains("tc-unsure"))) &&
    (await page.textContent("#tc-note")).trim() === "");
  await page.click("#tc-reset");
  await page.waitForTimeout(1200);
  check("'Tidskontrol' starts it again", (await page.textContent("#tc-value")).trim() === "0 m · 0 min",
    await page.textContent("#tc-value"));

  check("there is no button that turns the map", (await page.$("#rotate")) === null);

  // Security review L1: when no new reading comes (a tunnel), every label turns grey once the reading is stale.
  await page.waitForTimeout(6500);
  const stale = await panel(page);
  check("a stale reading greys every label on the map", stale.labels.length > 0 &&
    stale.greyLabels === stale.labels.length, `${stale.greyLabels}/${stale.labels.length}`);

  // An inaccurate reading greys the numbers (T9).
  await context.setGeolocation(Object.assign(await toLatLon(route[route.length - 1]), { accuracy: 45 }));
  await page.waitForTimeout(800);
  await page.waitForTimeout(400);                 // the time control is shown again every second
  let p = await panel(page);
  check("an unsure position greys the box and every label on the map",
    p.unsure && p.note.includes("Usikker position") && p.greyLabels === p.labels.length && p.labels.length > 0,
    `${p.note} ${p.greyLabels}/${p.labels.length}`);
  check("an unsure position greys the time control too",
    await page.$eval("#tc-value", (e) => e.classList.contains("tc-unsure")));
  await shot(page, "5-unsure.png");

  // Portrait iPad.
  await page.setViewportSize({ width: 820, height: 1180 });
  await context.setGeolocation(Object.assign(await toLatLon(route[route.length - 1]), { accuracy: 4 }));
  await page.waitForTimeout(800);
  await shot(page, "6-portrait.png");
  // S9: the top bar is gone; the panel at the right edge holds the buttons and the map stops at it.
  const side = await page.evaluate(() => {
    const r = (id) => document.getElementById(id).getBoundingClientRect();
    const panelBox = document.querySelector(".side").getBoundingClientRect();
    return { bar: document.querySelector(".bar") === null, panelLeft: panelBox.left, mapRight: r("map").right,
      more: r("more-open").left >= panelBox.left, scales: r("scales").left >= panelBox.left,
      boxRight: r("measure").right };
  });
  check("upright: no top bar; scales and 'Mere' in the right panel; map and box stop at the panel",
    side.bar && side.more && side.scales && Math.abs(side.mapRight - side.panelLeft) < 1 && side.boxRight <= side.panelLeft,
    JSON.stringify(side));

  // After the app is closed and opened again, driving in between is missing: the time control says so (H1).
  await page.reload();
  await page.waitForSelector("#measure:not([hidden])", { timeout: 15000 });
  await page.waitForTimeout(1500);
  check("time control after a restart is unsure, with a note",
    await page.$eval("#tc-value", (e) => e.classList.contains("tc-unsure")) &&
    (await page.textContent("#tc-note")).includes("kan mangle"), await page.textContent("#tc-note"));
  await page.click("#tc-reset");
  await page.waitForTimeout(1200);
  check("'Tidskontrol' makes it sure again",
    !(await page.$eval("#tc-value", (e) => e.classList.contains("tc-unsure"))) &&
    (await page.textContent("#tc-note")).trim() === "");

  const real = problems.filter((x) => !x.includes("ol.js.map"));
  check("no errors in the console (CSP or script)", real.length === 0, real.join(" | "));
  await browser.close();
  for (const f of [oldFile, badTileFile, badBinFile]) fs.unlinkSync(f);
  console.log(failures ? `${failures} checks FAILED` : "All checks passed");
  process.exit(failures ? 1 : 0);
})();
