// Runs ipad/tests.html in Chromium (agent's check; needs Node and Playwright) and prints each result.
// Serve ipad/ first:  python -m http.server 8765 --bind 127.0.0.1 --directory ipad
// Run:  node tools/ipad_tests.js   -> exit code 1 when a test fails.
"use strict";

const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const problems = [];
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  await page.goto("http://127.0.0.1:8765/tests.html");
  await page.waitForFunction(() => document.title === "PASS" || document.title === "FAIL", null, { timeout: 20000 })
    .catch(() => {});
  const lines = await page.$$eval("#results li", (els) => els.map((e) => e.textContent));
  for (const l of lines) console.log(l);
  console.log(await page.textContent("#summary"));
  for (const p of problems) console.log("ERROR " + p);
  const ok = (await page.title()) === "PASS" && problems.length === 0;
  await browser.close();
  process.exit(ok ? 0 : 1);
})();
