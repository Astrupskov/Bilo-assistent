"use strict";

// S4: the map screen. Imports a race package (.bilo) into the app's storage, shows the offline Kort25 map and the
// car's GPS position, keeps the screen on, and keeps S0's track recorder in the "Mere" panel.

const APP_VERSION = "0.2.0";

function $(id) {
  return document.getElementById(id);
}

function show(id, text) {
  $(id).textContent = text;
}

function showImportMsg(text) {
  for (const el of document.querySelectorAll("[data-import-msg]")) el.textContent = text;
}

function formatDate(ms) {
  const d = new Date(ms);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()} kl. ${p(d.getHours())}.${p(d.getMinutes())}`;
}

// ---------- App ----------

show("version", APP_VERSION);
show("standalone", window.navigator.standalone || matchMedia("(display-mode: standalone)").matches ? "Ja" : "Nej");

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js")
    .then(() => navigator.serviceWorker.ready)
    .then(() => show("offline", "Ja"))
    .catch(() => show("offline", "Nej"));
} else {
  show("offline", "Nej");
}

$("more-open").addEventListener("click", () => { $("more").hidden = false; showEstimate(); });
$("more-close").addEventListener("click", () => { $("more").hidden = true; });

async function showEstimate() {
  if (!navigator.storage || !navigator.storage.estimate) return;
  try {
    const est = await navigator.storage.estimate();
    show("usage", S0.formatBytes(est.usage));
    show("quota", S0.formatBytes(est.quota));
  } catch (err) {
    show("usage", "ukendt");
  }
  if (navigator.storage.persisted) show("persisted", (await navigator.storage.persisted()) ? "Ja" : "Nej");
}

// ---------- Race package ----------

let worker = null;
let current = null;      // {slot, fileName, bytes, imported, pkg} from the worker
let view = null;         // BiloMap of the current package

function showPackageFacts() {
  const c = current;
  show("pkg-file", c ? c.fileName || "–" : "Ingen");
  show("pkg-created", c && c.pkg.created ? formatDate(Date.parse(c.pkg.created)) : "–");
  if (c) {
    const [minx, miny, maxx, maxy] = c.pkg.area;
    show("pkg-area", `${Math.round((maxx - minx) / 1000)} x ${Math.round((maxy - miny) / 1000)} km`);
  } else {
    show("pkg-area", "–");
  }
  show("pkg-tiles", c ? c.pkg.tiles.toLocaleString("da-DK") : "–");
  show("pkg-bytes", c ? S0.formatBytes(c.bytes) : "–");
  show("pkg-imported", c ? formatDate(c.imported) : "–");
  $("delete").disabled = !c;
}

async function openPackage(c) {
  if (view) {
    view.destroy();
    view = null;
  }
  current = c;
  showPackageFacts();
  $("empty").hidden = Boolean(c);
  if (!c) return;
  const dir = await navigator.storage.getDirectory();
  const file = await (await dir.getFileHandle(`package-${c.slot}.tar`)).getFile();
  const index = JSON.parse(await (await (await dir.getFileHandle(`index-${c.slot}.json`)).getFile()).text());
  view = BiloMap.create($("map"), c.pkg, index, file, (following) => { $("follow").hidden = following; });
  if (lastFix) onPosition(lastFix.raw);
}

function setBusy(text, fraction) {
  $("busy").hidden = text === null;
  if (text !== null) {
    show("busy-text", text);
    $("busy-progress").value = fraction;
  }
}

function onWorkerMessage(event) {
  const m = event.data;
  if (m.type === "status") {
    openPackage(m.current).catch(() => showImportMsg(PKG.textFor("FAILED")));
  } else if (m.type === "progress") {
    const text = m.phase === "copy"
      ? `Henter løbspakken ... ${S0.formatBytes(m.done)} af ${S0.formatBytes(m.total)}`
      : "Kontrollerer løbspakken ...";
    setBusy(text, m.phase === "copy" ? m.done / m.total : 1);
  } else if (m.type === "imported") {
    setBusy(null);
    showImportMsg(`Løbspakken er hentet: ${m.current.pkg.tiles.toLocaleString("da-DK")} kortstykker, ` +
      `${S0.formatBytes(m.current.bytes)}.`);
    if (navigator.storage.persist) navigator.storage.persist().catch(() => {}).then(showEstimate);
    openPackage(m.current).catch(() => showImportMsg(PKG.textFor("FAILED")));
  } else if (m.type === "deleted") {
    setBusy(null);
    showImportMsg("Løbspakken er slettet.");
    openPackage(null);
    showEstimate();
  } else if (m.type === "error") {
    setBusy(null);
    const kept = current ? " Den tidligere løbspakke er bevaret." : "";
    showImportMsg(PKG.textFor(m.code) + (m.cmd === "import" ? kept : ""));
    showEstimate();
  }
}

if (window.Worker && navigator.storage && navigator.storage.getDirectory) {
  worker = new Worker("package-worker.js");
  worker.addEventListener("message", onWorkerMessage);
  worker.addEventListener("error", () => showImportMsg(PKG.textFor("NO_STORAGE")));
  worker.postMessage({ cmd: "status" });
} else {
  $("empty").hidden = false;
  showImportMsg(PKG.textFor("NO_STORAGE"));
}

for (const id of ["file-empty", "file-more"]) {
  $(id).addEventListener("change", (event) => {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file || !worker) return;
    showImportMsg("");
    setBusy("Henter løbspakken ...", 0);
    worker.postMessage({ cmd: "import", file });
  });
}

$("delete").addEventListener("click", () => {
  if (worker && current && confirm("Slet løbspakken fra iPad'en?")) {
    setBusy("Sletter løbspakken ...", 1);
    worker.postMessage({ cmd: "delete" });
  }
});

$("follow").addEventListener("click", () => { if (view) view.followCar(); });

// ---------- GPS ----------

let lastFix = null;
let recording = false;
let track = [];
let wakeLock = null;

const GPS_ERRORS = {
  1: "Appen må ikke bruge din placering. Tillad det under Indstillinger → Anonymitet og sikkerhed → Lokalitetstjenester.",
  2: "Ingen placering lige nu.",
  3: "Det tog for lang tid at finde placeringen.",
};

function insideArea(xy) {
  const [minx, miny, maxx, maxy] = current.pkg.area;
  return xy[0] >= minx && xy[0] <= maxx && xy[1] >= miny && xy[1] <= maxy;
}

function onPosition(pos) {
  const c = pos.coords;
  lastFix = { raw: pos, t: pos.timestamp, lat: c.latitude, lon: c.longitude, acc: c.accuracy, speed: c.speed,
    heading: c.heading };
  show("accuracy", `± ${Math.round(c.accuracy)} m`);
  show("speed", S0.formatSpeed(c.speed));
  if (recording) {
    track.push({ t: lastFix.t, lat: lastFix.lat, lon: lastFix.lon, acc: lastFix.acc, speed: lastFix.speed,
      heading: lastFix.heading });
    showTrack();
  }
  if (view) {
    const xy = PKG.toUtm(proj4, c.latitude, c.longitude);
    if (xy) view.showPosition(xy, c.accuracy, S0.fixIsSure(Date.now() - pos.timestamp, c.accuracy));
  }
  refreshAge();
}

function onPositionError(err) {
  const el = $("gps-status");
  el.textContent = GPS_ERRORS[err.code] || "GPS virker ikke lige nu.";
  el.className = "gps-status unsure";
}

// Every second, so a stale reading turns grey even when no new reading arrives (T9).
function refreshAge() {
  if (!lastFix) return;
  const age = Date.now() - lastFix.t;
  const sure = S0.fixIsSure(age, lastFix.acc);
  show("age", `${Math.round(age / 1000)} sekunder siden`);
  show("quality", sure ? "God" : "Usikker");
  $("quality").className = sure ? "ok" : "fail";
  const el = $("gps-status");
  let text = sure ? `GPS ± ${Math.round(lastFix.acc)} m` : "Usikker position";
  if (!sure && age > S0.MAX_FIX_AGE_MS) text += ` (ingen måling i ${Math.round(age / 1000)} s)`;
  else if (!sure) text += ` (± ${Math.round(lastFix.acc)} m)`;
  if (current) {
    const xy = PKG.toUtm(proj4, lastFix.lat, lastFix.lon);
    if (xy && !insideArea(xy)) text += " · uden for løbspakkens område";
  }
  el.textContent = text;
  el.className = sure ? "gps-status" : "gps-status unsure";
  if (view && !sure) view.markUnsure();
}
setInterval(refreshAge, 1000);

if (navigator.geolocation) {
  navigator.geolocation.watchPosition(onPosition, onPositionError,
    { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
} else {
  show("gps-status", "Denne iPad kan ikke bruge GPS i appen.");
}

// The screen must stay on during a race: a locked screen stops the GPS (S0, 2026-12-18).
async function keepScreenOn() {
  if (!("wakeLock" in navigator)) {
    show("wakelock", "Nej (ikke muligt på denne iPad)");
    return;
  }
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    show("wakelock", "Ja");
    wakeLock.addEventListener("release", () => show("wakelock", "Nej (slået fra)"));
  } catch (err) {
    show("wakelock", "Nej");
  }
}
keepScreenOn();
// The lock is released when the app goes to the background; ask again when it comes back.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") keepScreenOn();
});

// ---------- Track recorder (from S0) ----------

function showTrack() {
  show("points", String(track.length));
  if (track.length > 1) {
    show("duration", S0.formatAge(track[track.length - 1].t - track[0].t));
    show("gap", `${S0.maxGap(track)} sekunder`);
  }
  $("save").disabled = track.length === 0;
}

function trackFileName() {
  const d = new Date(track.length ? track[0].t : Date.now());
  const p = (n) => String(n).padStart(2, "0");
  return `tur-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}.csv`;
}

// The track leaves the iPad only when the user saves or shares it (T4).
async function saveTrack() {
  const name = trackFileName();
  const file = new File([S0.trackCsv(track)], name, { type: "text/csv" });
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch (err) {
      if (err.name === "AbortError") return;
    }
  }
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

$("record").addEventListener("click", () => {
  recording = !recording;
  if (recording) {
    track = [];
    showTrack();
    show("duration", "–");
    show("gap", "–");
  }
  $("record").textContent = recording ? "Stop optagelse" : "Optag tur";
});
$("save").addEventListener("click", saveTrack);
showPackageFacts();
