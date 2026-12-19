// S7 local browser check of the iPad app: map type files next to the race package (agent's check; Node + Playwright).
// Serve ipad/ first:  python -m http.server 8765 --bind 127.0.0.1 --directory ipad
// Make the demo files: python tools/s7_demo_package.py
// Run:  node tools/s7_browser_check.js   -> screenshots in out/s7/, one line per check, exit code 1 on a failure.
"use strict";

const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "out", "s7");
const PKGS = path.join(ROOT, "packages");
const MAIN = path.join(PKGS, "s7-demo.bilo");
const TYPE = (t) => path.join(PKGS, `s7-demo.${t}.bilo`);
const OTHER = path.join(PKGS, "s7-other.dtk100.bilo");
const URL = "http://127.0.0.1:8765/index.html";
const HAVDRUP = { latitude: 55.55, longitude: 12.1, accuracy: 5 };

let failures = 0;
function check(name, ok, detail) {
  console.log(`${ok ? "OK  " : "FAIL"} ${name}${detail ? " – " + detail : ""}`);
  if (!ok) failures++;
}

async function shot(page, name) {
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, name) });
}

async function msg(page) {
  return (await page.textContent("#more [data-import-msg]")).trim();
}

async function importFile(page, file, until) {
  await page.evaluate(() => { for (const el of document.querySelectorAll("[data-import-msg]")) el.textContent = ""; });
  await page.setInputFiles("#file-more", file);
  await page.waitForFunction(() => document.querySelector("#more [data-import-msg]").textContent.length > 0,
    null, { timeout: 30000 });
  if (until) await page.waitForTimeout(500);
  return msg(page);
}

async function storedFiles(page) {
  return page.evaluate(async () => {
    const names = [];
    for await (const [name] of (await navigator.storage.getDirectory()).entries()) names.push(name);
    return names.sort();
  });
}

// What the map shows under the screen centre: the tile layer's grid, the tile there and the source's tile key
// for it (from the map's own tile URL function, i.e. which stored tile it would load).
async function centreTile(page) {
  return page.evaluate(() => {
    const map = document.getElementById("map").__map;
    const view = map.getView();
    const src = map.getLayers().item(0).getSource();
    const grid = src.getTileGrid();
    const z = grid.getZForResolution(view.getResolution());
    const c = grid.getTileCoordForCoordAndZ(view.getCenter(), z);
    return { resolutions: grid.getResolutions(), z, x: c[1], y: c[2], key: src.getTileUrlFunction()(c),
      res: view.getResolution(), centre: view.getCenter() };
  });
}

async function buttons(page) {
  return page.$$eval("#maptypes button", (bs) => bs.map((b) => b.textContent + (b.getAttribute("aria-pressed") === "true" ? "*" : "")));
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const cut = path.join(OUT, "cut.dtk50.bilo");
  const data = fs.readFileSync(TYPE("dtk50"));
  fs.writeFileSync(cut, data.subarray(0, Math.floor(data.length / 2)));
  const changed = path.join(OUT, "changed.dtk50.bilo");
  const ch = Buffer.from(data);
  ch[ch.length - 200000] ^= 0xff;                    // one byte in a tile, far from the start
  fs.writeFileSync(changed, ch);

  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1180, height: 820 }, permissions: ["geolocation"], geolocation: HAVDRUP,
  });
  const page = await context.newPage();
  const problems = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("dialog", (d) => d.accept());

  await page.goto(URL);
  await page.waitForSelector("#empty:not([hidden])");
  await page.evaluate(() => localStorage.clear());

  // A map file before any package.
  await page.setInputFiles("#file-empty", TYPE("dtk50"));
  await page.waitForFunction(() => document.querySelector("[data-import-msg]").textContent.length > 0);
  const first = (await page.textContent("[data-import-msg]")).trim();
  check("a map file before the package is refused", first.startsWith("Det er en kortfil. Hent løbspakken først"), first);

  await page.setInputFiles("#file-empty", MAIN);
  await page.waitForSelector("#empty[hidden]", { state: "attached", timeout: 30000 });
  await page.waitForTimeout(800);
  check("with only the package there is no map type choice", await page.isHidden("#maptypes"));
  await page.click("#scales button[data-scale='5000']");

  await page.click("#more-open");
  let m = await importFile(page, TYPE("dtk50"));
  check("DTK50 file imported", m.startsWith("Kortet DTK50 er hentet: 189 kortstykker"), m);
  m = await importFile(page, TYPE("vektor"));
  check("Vektor file imported", m.startsWith("Kortet Vektor er hentet"), m);
  m = await importFile(page, OTHER);
  check("a map file of another package is refused", m.startsWith("Kortfilen hører til en anden løbspakke"), m);
  m = await importFile(page, cut);
  check("a cut-off map file is refused", m.startsWith("Filen er ikke hel"), m);
  m = await importFile(page, changed);
  check("a map file with a changed byte is refused", m.startsWith("Filen er blevet ødelagt"), m);
  m = await importFile(page, TYPE("hoeje"));
  check("Høje målebordsblade file imported", m.startsWith("Kortet Høje MB er hentet"), m);
  m = await importFile(page, TYPE("lave"));
  check("Lave målebordsblade file imported", m.startsWith("Kortet Lave MB er hentet"), m);
  m = await importFile(page, TYPE("dtk100"));
  check("DTK100 file imported", m.startsWith("Kortet DTK100 er hentet: 32 kortstykker"), m);
  const maps = (await page.textContent("#pkg-maps")).trim();
  check("Mere lists the map types", maps === "DTK25, DTK50, DTK100, Vektor, Høje MB, Lave MB", maps);
  await shot(page, "1-more-with-map-types.png");
  let files = await storedFiles(page);
  check("one stored file per type, no leftovers from refused files",
    files.filter((n) => n.startsWith("map-")).join(",") ===
      "map-dtk100-a.tar,map-dtk50-a.tar,map-hoeje-a.tar,map-lave-a.tar,map-vektor-a.tar",
    files.join(", "));
  await page.click("#more-close");

  // The choice in the right panel: the newest import is shown; each button switches type, place and scale stay.
  check("map type buttons", JSON.stringify(await buttons(page)) === JSON.stringify(["DTK25", "DTK50", "DTK100*", "Vektor", "Høje MB", "Lave MB"]),
    JSON.stringify(await buttons(page)));
  let t = await centreTile(page);
  check("DTK100 shows its 5 m tiles", JSON.stringify(t.resolutions) === "[5]" && t.key === `2_${Math.floor((t.centre[0] - 400000) / 2560)}_${Math.floor((6420000 - t.centre[1]) / 2560)}`,
    JSON.stringify(t));
  await shot(page, "2-dtk100-at-5000.png");
  const before = t;
  await page.click("#maptypes button[data-type='dtk50']");
  await page.waitForTimeout(800);
  t = await centreTile(page);
  check("DTK50 at 1:5.000 shows its level-0 tile under the car",
    JSON.stringify(t.resolutions) === "[5,2.5,1.25]" && t.z === 2 && t.key === "0_461_405", JSON.stringify(t));
  check("place and scale kept when the type changes",
    t.res === before.res && Math.abs(t.centre[0] - before.centre[0]) < 0.01, JSON.stringify([t.res, before.res]));
  await shot(page, "3-dtk50-at-5000.png");
  await page.click("#maptypes button[data-type='vektor']");
  await page.click("#scales button[data-scale='20000']");
  await page.waitForTimeout(800);
  t = await centreTile(page);
  check("Vektor at 1:20.000 shows level 2", t.key === "2_115_101", JSON.stringify(t));
  await shot(page, "4-vektor-at-20000.png");
  await page.click("#maptypes button[data-type='hoeje']");
  await page.waitForTimeout(800);
  t = await centreTile(page);
  check("Høje MB at 1:20.000 shows its level 2", JSON.stringify(t.resolutions) === "[5,2.5]" && t.key === "2_115_101",
    JSON.stringify(t));
  await shot(page, "4b-hoeje-at-20000.png");
  await page.click("#scales button[data-scale='2000']");
  await page.click("#maptypes button[data-type='lave']");
  await page.waitForTimeout(800);
  t = await centreTile(page);
  check("Lave MB at 1:2.000 shows its finest level 1", t.key === "1_230_202", JSON.stringify(t));
  await shot(page, "4c-lave-at-2000.png");
  await page.click("#scales button[data-scale='20000']");
  await page.click("#maptypes button[data-type='dtk25']");
  await page.waitForTimeout(800);
  t = await centreTile(page);
  check("DTK25 again shows the package's own tiles", t.resolutions.length === 6 && t.key === "2_115_101", JSON.stringify(t));
  await page.click("#maptypes button[data-type='vektor']");

  // Offline reload keeps the chosen type.
  await context.setOffline(true);
  await page.reload();
  await page.waitForSelector("#empty[hidden]", { state: "attached" });
  await page.waitForTimeout(1500);
  check("offline reload keeps the chosen type",
    JSON.stringify(await buttons(page)) === JSON.stringify(["DTK25", "DTK50", "DTK100", "Vektor*", "Høje MB", "Lave MB"]),
    JSON.stringify(await buttons(page)));
  t = await centreTile(page);
  check("and shows its tiles", t.key === "2_115_101" && JSON.stringify(t.resolutions) === "[5,2.5,1.25]", JSON.stringify(t));
  await shot(page, "5-offline-reload-vektor.png");
  await context.setOffline(false);

  // Importing the same package again keeps the map files; deleting one type removes only it.
  await page.click("#more-open");
  m = await importFile(page, MAIN);
  files = await storedFiles(page);
  check("the same package again keeps the map types", (await page.textContent("#pkg-maps")).includes("Vektor") &&
    files.filter((n) => n.startsWith("map-")).length === 5, files.join(", "));
  await page.click("#map-list button:has-text('Slet Vektor')");
  await page.waitForFunction(() => document.querySelector("#more [data-import-msg]").textContent.includes("slettet"));
  files = await storedFiles(page);
  check("deleting Vektor removes only its files", !files.some((n) => n.includes("vektor")) &&
    files.some((n) => n.includes("dtk50")), files.join(", "));
  check("the chosen type falls back to DTK25", (await buttons(page)).includes("DTK25*"), JSON.stringify(await buttons(page)));
  await page.click("#more-close");
  await page.waitForTimeout(500);
  await page.setViewportSize({ width: 820, height: 1180 });
  await page.waitForTimeout(800);
  await shot(page, "6-upright-all-types.png");
  await page.click("#more-open");

  // Deleting the package removes every file, map files too.
  await page.click("#delete");
  await page.waitForSelector("#empty:not([hidden])");
  files = await storedFiles(page);
  check("delete removes every file", files.length === 0, files.join(", "));

  const real = problems.filter((p) => !p.includes("ol.js.map"));
  check("no errors in the console (CSP or script)", real.length === 0, real.join(" | "));
  await browser.close();
  fs.unlinkSync(cut);
  fs.unlinkSync(changed);
  console.log(failures ? `${failures} checks FAILED` : "All checks passed");
  process.exit(failures ? 1 : 0);
})();
