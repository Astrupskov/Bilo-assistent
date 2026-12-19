// S4 local browser check of the iPad app (agent's check; needs Node and Playwright, which the cloud session has).
// Serve ipad/ first:  python -m http.server 8765 --bind 127.0.0.1 --directory ipad
// Make the demo package: python tools/s4_demo_package.py
// Run:  node tools/s4_browser_check.js   -> screenshots in out/s4/, one line per check, exit code 1 on a failure.
"use strict";

const path = require("path");
const fs = require("fs");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "..");
const OUT = path.join(ROOT, "out", "s4");
const DEMO = path.join(ROOT, "packages", "s4-demo.bilo");
const URL = "http://127.0.0.1:8765/index.html";
const HAVDRUP = { latitude: 55.55, longitude: 12.1, accuracy: 5 };
// Make the demo package 24 km wide (python tools/s4_demo_package.py --size-km 24), so level 5 can be shown.

let failures = 0;
function check(name, ok, detail) {
  console.log(`${ok ? "OK  " : "FAIL"} ${name}${detail ? " – " + detail : ""}`);
  if (!ok) failures++;
}

async function shot(page, name) {
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(OUT, name) });
}

async function status(page) {
  return (await page.textContent("#gps-status")).trim();
}

async function importMsg(page) {
  return (await page.textContent("[data-import-msg]")).trim();
}

// The label of the tile under the screen centre, read from the map's own tile grid (the same numbers the demo
// tiles show as text).
async function centreTile(page) {
  return page.evaluate(() => {
    const map = window.__biloMap;
    const view = map.getView();
    const layer = map.getLayers().item(0);
    const grid = layer.getSource().getTileGrid();
    const z = grid.getZForResolution(view.getResolution());
    const c = grid.getTileCoordForCoordAndZ(view.getCenter(), z);
    return { z, x: c[1], y: c[2], res: view.getResolution(), centre: view.getCenter() };
  });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const cut = path.join(OUT, "cut.bilo");
  const demo = fs.readFileSync(DEMO);
  fs.writeFileSync(cut, demo.subarray(0, Math.floor(demo.length / 2)));
  const notPackage = path.join(ROOT, "ipad", "style.css");

  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1024, height: 768 }, permissions: ["geolocation"], geolocation: HAVDRUP,
  });
  const page = await context.newPage();
  const problems = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("dialog", (d) => d.accept());
  await page.clock.install();

  await page.goto(URL);
  await page.waitForSelector("#empty:not([hidden])");
  await shot(page, "1-no-package.png");
  check("without a package the app asks for one", (await page.textContent("#empty")).includes("Hent løbspakke"));

  // Wrong file and cut-off file, with no package yet.
  await page.setInputFiles("#file-empty", notPackage);
  await page.waitForFunction(() => document.querySelector("[data-import-msg]").textContent.length > 0);
  check("a file that is not a package is refused", (await importMsg(page)).startsWith("Filen er ikke en løbspakke"),
    await importMsg(page));

  // Import the demo package.
  await page.setInputFiles("#file-empty", DEMO);
  await page.waitForSelector("#empty[hidden]", { state: "attached", timeout: 30000 });
  await page.evaluate(() => { window.__biloMap = document.getElementById("map").__map; });
  check("import message", /\d kortstykker/.test(await importMsg(page)), await importMsg(page));
  await page.waitForTimeout(1500);
  await shot(page, "2-map-following.png");
  const st = await status(page);
  check("GPS status shows a sure fix", st.startsWith("GPS ± 5 m"), st);
  const t = await centreTile(page);
  // Havdrup (55.55 N, 12.1 E) = 695546.4, 6160361.7: level-0 tile 461/405, level 1 tile 230/202.
  check("map follows the car (centre on the GPS position)",
    Math.abs(t.centre[0] - 695546.4) < 1 && Math.abs(t.centre[1] - 6160361.7) < 1, JSON.stringify(t.centre));
  // S5 round 2: fixed scales; the default 1:10.000 at 132 points per inch shows level-1 tiles (2.5 m per pixel).
  check("centre tile is level 1, 230/202", Math.abs(t.res - 1.92424) < 1e-4 && t.z === 4 && t.x === 230 && t.y === 202,
    JSON.stringify(t));
  check("follow button hidden while following", await page.isHidden("#follow"));

  // A fresh but inaccurate fix.
  await context.setGeolocation({ latitude: 55.5502, longitude: 12.1003, accuracy: 45 });
  await page.waitForTimeout(800);
  const inacc = await status(page);
  check("inaccurate fix shown as unsure", inacc.startsWith("Usikker position (± 45 m)"), inacc);
  await context.setGeolocation({ latitude: 55.551, longitude: 12.101, accuracy: 4 });
  await page.waitForTimeout(800);
  check("good fix again", (await status(page)).startsWith("GPS ± 4 m"), await status(page));

  // Outside the package's area.
  await context.setGeolocation({ latitude: 55.7, longitude: 12.5, accuracy: 4 });
  await page.waitForTimeout(800);
  check("outside the area is said", (await status(page)).includes("uden for løbspakkens område"), await status(page));
  await context.setGeolocation(HAVDRUP);

  // S5 round 2: the scale buttons choose the tiles: 1:1.000 shows level 0, 1:20.000 level 2. The wheel does not zoom.
  await page.click("#scales button[data-scale='1000']");
  await page.waitForTimeout(800);
  let z = await centreTile(page);
  await shot(page, "3-level0-at-1000.png");
  check("1:1.000 shows level 0 tiles", z.z === 5 && Math.abs(z.res - 0.192424) < 1e-5, JSON.stringify(z));
  await page.mouse.move(512, 400);
  await page.mouse.wheel(0, 600);
  await page.waitForTimeout(600);
  check("the wheel does not zoom", Math.abs((await centreTile(page)).res - 0.192424) < 1e-5);
  // Moving the map by hand (drag) stops following.
  await page.mouse.move(512, 400);
  await page.mouse.down();
  await page.mouse.move(400, 300, { steps: 8 });
  await page.mouse.up();
  await page.waitForTimeout(400);
  check("moving the map by hand shows the follow button", await page.isVisible("#follow"));
  await page.click("#scales button[data-scale='20000']");
  await page.waitForTimeout(800);
  z = await centreTile(page);
  await shot(page, "4-at-20000.png");
  check("1:20.000 shows level 2 tiles", z.z === 3 && Math.abs(z.res - 3.84848) < 1e-4, JSON.stringify(z));

  // Follow mode comes back 2 minutes after the last touch (fake clock).
  await page.clock.runFor(60 * 1000);
  check("still not following after 1 minute", await page.isVisible("#follow"));
  await page.clock.runFor(61 * 1000);
  await page.waitForTimeout(300);
  check("following again 2 minutes after the last touch", await page.isHidden("#follow"));

  // A stale fix turns grey (no new reading for more than 5 s: the clock ran 2 minutes).
  const stale = await status(page);
  check("stale fix shown as unsure", stale.startsWith("Usikker position"), stale);
  await page.click("#scales button[data-scale='10000']");
  await page.waitForTimeout(800);
  await shot(page, "5-unsure-position.png");

  // A cut-off file keeps the old package.
  await page.click("#more-open");
  await page.setInputFiles("#file-more", cut);
  await page.waitForFunction(() => document.querySelector("#more [data-import-msg]").textContent.length > 0);
  const cutMsg = (await page.textContent("#more [data-import-msg]")).trim();
  check("cut-off file refused, old package kept",
    cutMsg.startsWith("Filen er ikke hel") && cutMsg.includes("tidligere løbspakke er bevaret"), cutMsg);
  check("package facts still shown", (await page.textContent("#pkg-tiles")).trim() !== "–");
  await shot(page, "6-more-panel-after-cut-file.png");

  // Import the same package again over the old one (slot swap).
  await page.setInputFiles("#file-more", DEMO);
  await page.waitForFunction(() => document.querySelector("#more [data-import-msg]").textContent.includes("hentet"));
  const files = await page.evaluate(async () => {
    const names = [];
    for await (const [name] of (await navigator.storage.getDirectory()).entries()) names.push(name);
    return names.sort();
  });
  check("only one package kept after a second import", files.filter((n) => n.endsWith(".tar")).length === 1,
    files.join(", "));

  // Reload offline: the app and the package come from the iPad's own storage.
  await page.click("#more-close");
  await context.setOffline(true);
  await page.reload();
  await page.waitForSelector("#empty[hidden]", { state: "attached" });
  await page.evaluate(() => { window.__biloMap = document.getElementById("map").__map; });
  await page.waitForTimeout(1500);
  const loaded = await page.evaluate(() => [...document.querySelectorAll("#map canvas")].length);
  await shot(page, "7-offline-reload.png");
  check("offline reload shows the map", loaded > 0 && await page.isHidden("#empty"));
  await context.setOffline(false);

  // Delete.
  await page.click("#more-open");
  await page.click("#delete");
  await page.waitForSelector("#empty:not([hidden])");
  const left = await page.evaluate(async () => {
    const names = [];
    for await (const [name] of (await navigator.storage.getDirectory()).entries()) names.push(name);
    return names;
  });
  check("delete removes every package file", left.length === 0, left.join(", "));

  const real = problems.filter((p) => !p.includes("ol.js.map"));
  check("no errors in the console (CSP or script)", real.length === 0, real.join(" | "));
  await browser.close();
  fs.unlinkSync(cut);
  console.log(failures ? `${failures} checks FAILED` : "All checks passed");
  process.exit(failures ? 1 : 0);
})();
