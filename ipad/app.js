"use strict";

// S4: the map screen. Imports a race package (.bilo) into the app's storage, shows the offline Kort25 map and the
// car's GPS position, keeps the screen on, and keeps S0's track recorder in the "Mere" panel.
// S5: the measurement panel (metres since the last intersection or turn, the 3 nearest map objects with angle and
// distance from the driving direction). The map stays north up (product owner, 2026-12-18).
// S8: the counter starts at road junctions and where the car left the road; the next 5 junctions along the road.
// S7: more map types (DTK50, DTK100, Vektor), each imported as its own file next to the package, chosen in the top bar.
// S9: the buttons are in a panel at the right edge; the counter, the junctions ahead and the 3 map things are numbers
// on the map; the box in the lower left corner holds only the time control and notes (product owner, 2026-12-19).

const APP_VERSION = "0.7.0";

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
let mainTiles = null;    // {index, file}: the package's own DTK25 tiles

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
  showMapList();
}

// ---------- S7: map types ----------

let mapType = localStorage.getItem("bilo-maptype") || PKG.MAIN_TYPE;

function mapTypes() {
  const list = [{ type: PKG.MAIN_TYPE, label: PKG.MAIN_LABEL }];
  if (current && current.maps) {
    for (const type of Object.keys(PKG.MAP_TYPES)) {
      if (current.maps[type]) list.push({ type, label: PKG.MAP_TYPES[type].label });
    }
  }
  return list;
}

// The map type buttons in the right panel: only the types that are on the iPad, and only when there is a choice.
function showMapTypeButtons() {
  const bar = $("maptypes");
  bar.textContent = "";
  const list = current ? mapTypes() : [];
  bar.hidden = list.length < 2;
  for (const m of list) {
    const b = document.createElement("button");
    b.textContent = m.label;
    b.dataset.type = m.type;
    b.setAttribute("aria-pressed", String(m.type === mapType));
    b.addEventListener("click", () => chooseMapType(m.type).catch(() => showImportMsg(PKG.textFor("FAILED"))));
    bar.appendChild(b);
  }
}

async function chooseMapType(type) {
  if (!mapTypes().some((m) => m.type === type)) type = PKG.MAIN_TYPE;
  mapType = type;
  localStorage.setItem("bilo-maptype", type);
  showMapTypeButtons();
  if (!view || !current) return;
  if (type === PKG.MAIN_TYPE) {
    view.setTiles(current.pkg, mainTiles.index, mainTiles.file);
    return;
  }
  const m = current.maps[type];
  const dir = await navigator.storage.getDirectory();
  const file = await (await dir.getFileHandle(`map-${type}-${m.slot}.tar`)).getFile();
  const index = JSON.parse(await (await (await dir.getFileHandle(`mapindex-${type}-${m.slot}.json`)).getFile()).text());
  if (mapType === type) view.setTiles(m.info, index, file);
}

// "Mere": the map types in the package, each with its size and a button to delete it.
function showMapList() {
  const list = $("map-list");
  list.textContent = "";
  const c = current;
  show("pkg-maps", c ? mapTypes().map((m) => m.label).join(", ") : "–");
  if (!c) return;
  for (const type of Object.keys(PKG.MAP_TYPES)) {
    const m = c.maps && c.maps[type];
    if (!m) continue;
    const li = document.createElement("li");
    const text = document.createElement("span");
    text.textContent = `${PKG.MAP_TYPES[type].label}: ${m.info.tiles.toLocaleString("da-DK")} kortstykker, ` +
      `${S0.formatBytes(m.bytes)}`;
    const del = document.createElement("button");
    del.className = "quiet";
    del.textContent = `Slet ${PKG.MAP_TYPES[type].label}`;
    del.addEventListener("click", () => {
      if (worker && confirm(`Slet kortet ${PKG.MAP_TYPES[type].label} fra iPad'en?`)) {
        setBusy(`Sletter ${PKG.MAP_TYPES[type].label} ...`, 1);
        worker.postMessage({ cmd: "delete-map", type });
      }
    });
    li.append(text, del);
    list.appendChild(li);
  }
}

async function openPackage(c) {
  if (view) {
    view.destroy();
    view = null;
  }
  // The new package gets a new tracker that starts at 0 m: keep the time control's metres so far.
  if (tc) tc = { t0: tc.t0, metres: timeControlMetres(), base: 0, breaks: 0, unsure: timeControlUnsure() };
  measures = null;
  $("measure").hidden = true;
  current = c;
  mainTiles = null;
  showPackageFacts();
  showMapTypeButtons();
  $("empty").hidden = Boolean(c);
  if (!c) return;
  const dir = await navigator.storage.getDirectory();
  const file = await (await dir.getFileHandle(`package-${c.slot}.tar`)).getFile();
  const index = JSON.parse(await (await (await dir.getFileHandle(`index-${c.slot}.json`)).getFile()).text());
  mainTiles = { index, file };
  view = BiloMap.create($("map"), c.pkg, index, file, (following) => { $("follow").hidden = following; },
    MEASURE.resolutionFor(scale, ppi));
  view.showTrack(trackXy);
  await chooseMapType(mapType);
  await openMeasures(c, index, file);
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
    const what = m.what === "map" ? "kortfilen" : "løbspakken";
    const text = m.phase === "copy"
      ? `Henter ${what} ... ${S0.formatBytes(m.done)} af ${S0.formatBytes(m.total)}`
      : `Kontrollerer ${what} ...`;
    setBusy(text, m.phase === "copy" ? m.done / m.total : 1);
  } else if (m.type === "imported-map") {
    setBusy(null);
    const info = m.current.maps[m.mapType];
    showImportMsg(`Kortet ${info.info.label} er hentet: ${info.info.tiles.toLocaleString("da-DK")} kortstykker, ` +
      `${S0.formatBytes(info.bytes)}.`);
    mapType = m.mapType;
    openPackage(m.current).catch(() => showImportMsg(PKG.textFor("FAILED")));
    showEstimate();
  } else if (m.type === "deleted-map") {
    setBusy(null);
    showImportMsg(`Kortet ${PKG.MAP_TYPES[m.mapType].label} er slettet.`);
    openPackage(m.current).catch(() => showImportMsg(PKG.textFor("FAILED")));
    showEstimate();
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
let trackXy = [];        // the recorded positions in EPSG:25832, drawn on the map behind the car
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
    const txy = PKG.toUtm(proj4, c.latitude, c.longitude);
    if (txy) {
      trackXy.push(txy);
      if (view) view.showTrack(trackXy);
    }
  }
  if (view) {
    const xy = PKG.toUtm(proj4, c.latitude, c.longitude);
    const sure = S0.fixIsSure(Date.now() - pos.timestamp, c.accuracy);
    if (xy) {
      view.showPosition(xy, c.accuracy, sure);
      measure(pos, xy, sure);
    }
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
  // A reading that turns stale greys the numbers, the map marks and the note at once (security review L1).
  if (measures && lastMeasure && lastMeasure.sure !== sure) showMeasures(lastMeasure.r, sure);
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

// ---------- Measurements (S5) ----------

let measures = null;     // {tracker, objects (OBJREADER.ObjectReader or null), types, error}
let measureBusy = false;
let measurePending = null;
let lastMeasure = null;  // {r, sure}: the last shown result, shown again when the reading turns stale

function sliceText(file, part) {
  return file.slice(part[0], part[0] + part[1]).text();
}

async function openMeasures(c, index, file) {
  const m = { tracker: null, objects: null, roads: null, ix: null, error: false, landmarks: new Map() };
  let ix = null;
  try {
    if (index.files.intersections) {
      ix = new MEASURE.Intersections(JSON.parse(await sliceText(file, index.files.intersections)), c.pkg.area);
    }
    if (index.files.roads) {                     // S8: the road lines, held in memory (about 15-40 MB for a race; at most 100 MiB)
      const [at, size] = index.files.roads;
      m.roads = new ROADS.Roads(new Uint8Array(await file.slice(at, at + size).arrayBuffer()));
    }
    if (index.files["objects-index"] && index.files["objects-bin"]) {
      const readAt = async (offset, length) => new Uint8Array(await file.slice(offset, offset + length).arrayBuffer());
      const [binAt, binSize] = index.files["objects-bin"];
      m.objects = await OBJREADER.ObjectReader.open(await sliceText(file, index.files["objects-index"]), readAt,
        binAt, binSize);
    }
  } catch (err) {
    // The import checked these parts; this only happens if the stored file was changed afterwards.
    m.error = true;
    ix = null;
    m.objects = null;
    m.roads = null;
  }
  m.hasIntersections = Boolean(ix);
  m.ix = ix;
  m.tracker = new MEASURE.Tracker(ix, m.roads);
  measures = m;
  $("measure").hidden = false;
  showMeasures(null, false);
}

// One GPS reading: update the counter and direction now, then look up the nearest objects (reading cells from the
// stored package when needed). Readings that arrive during a lookup replace each other; the newest is used next.
function measure(pos, xy, sure) {
  if (!measures) return;
  const c = pos.coords;
  let course = null;
  if (typeof c.heading === "number" && Number.isFinite(c.heading)) {
    course = MEASURE.gridCourse(c.heading, MEASURE.convergence(proj4, PKG.UTM32N, c.latitude, c.longitude));
  }
  const speed = typeof c.speed === "number" && Number.isFinite(c.speed) ? c.speed : null;
  const st = measures.tracker.update({ t: pos.timestamp, xy, speed, course, sure });
  measurePending = { xy, sure, st };
  if (!measureBusy) nextLookup();
}

async function nextLookup() {
  const m = measures;
  if (!m || !measurePending) return;
  const { xy, sure, st } = measurePending;
  measurePending = null;
  measureBusy = true;
  let found = [];
  try {
    if (m.objects) {
      const grid = m.objects.grid();
      for (let round = 0; round < 6; round++) {
        const r = MEASURE.searchObjects(grid, (i, j) => m.landmarks.get(`${i}_${j}`), xy, MEASURE.C.OBJECTS,
          MEASURE.C.OBJECT_MAX_M, MEASURE.C.OBJECT_MIN_M);
        found = r.objects;
        if (!r.missing.length) break;
        for (const [i, j] of r.missing) {
          const parts = await m.objects.load(i, j);
          if (m.landmarks.size >= 200) m.landmarks.delete(m.landmarks.keys().next().value);
          m.landmarks.set(`${i}_${j}`, MEASURE.landmarks(parts, m.objects.meta.types,
            OBJREADER.cellSW(m.objects.meta, i, j), grid.cell));
        }
      }
    }
  } catch (err) {
    m.error = true;
    m.objects = null;
    found = [];
  }
  measureBusy = false;
  if (m !== measures) return;
  // S8: the next junctions along the road the car is on, in its driving direction.
  let ahead = null;
  try {
    if (m.roads && m.ix && st.headingKnown && !st.offRoad) {
      const on = ROADS.match(m.roads, xy, st.heading);
      ahead = on ? ROADS.aheadAt(m.roads, m.ix, on) : null;
    }
  } catch (err) {
    ahead = null;              // security review L4: a bad road file must not stop the labels
  }
  // The names are worked out now, while the object reader is known to be there (security review L4).
  if (m.objects) found = found.map((o) => Object.assign({}, o, { name: MEASURE.landmarkName(o.types, m.objects.meta.types) }));
  showMeasures({ xy, st, found, ahead }, sure);
  if (measurePending) nextLookup();
}

// S9: everything but the time control is drawn on the map as text beside its mark. A label is grey when its number
// is unsure: the counter after a GPS gap, a direction while the driving direction is unsure, anything while the
// position is unsure.
function showMeasures(r, sure) {
  const m = measures;
  if (!m) return;
  $("measure").classList.toggle("unsure", !sure);
  lastMeasure = r ? { r, sure } : null;
  const notes = [];
  if (!r) {
    show("measure-note", m.error ? "Løbspakkens kryds og kortting kan ikke læses." : "Venter på GPS ...");
    if (view) view.showMeasures({ objects: [], event: null, junctions: [] });
    return;
  }
  const { xy, st, found, ahead } = r;
  if (st.since !== null && !st.sinceSure) notes.push("Afstanden er usikker: GPS'en var væk et øjeblik.");
  const event = st.event && st.since !== null ? {
    xy: st.event.xy, text: MEASURE.distText(st.since), sure: sure && st.sinceSure,
  } : null;
  const objects = found.map((o) => ({
    at: o.at,
    text: MEASURE.objectLabel(st.headingKnown ? MEASURE.angleText(MEASURE.relative(st.heading, MEASURE.bearing(xy, o.at))) : null,
      MEASURE.distText(o.d)),
    name: o.name,   // not drawn: the map symbol shows it; read by the browser check
    sure: sure && (!st.headingKnown || st.headingSure),
  }));
  const junctions = (ahead || []).map((a) => ({ xy: a.xy, text: MEASURE.distText(a.d), sure: sure && st.headingSure }));
  if (!sure) notes.unshift("Usikker position.");
  if (!st.headingKnown) notes.push("Kør for at finde retningen.");
  else if (!st.headingSure) notes.push("Retningen er usikker: kør lidt hurtigere.");
  if (!m.hasIntersections && !m.error) notes.push("Løbspakken har ingen kryds.");
  if (m.roads && m.ix && st.offRoad) notes.push("Du er ikke på en vej.");
  else if (m.roads && m.ix && st.headingKnown && !ahead) notes.push("Kan ikke finde vejen, du kører på.");
  if (m.error) notes.push("Løbspakkens kryds og kortting kan ikke læses.");
  else if (!m.objects) notes.push("Løbspakken har ingen kortting.");
  else if (!found.length) notes.push("Ingen kortting mellem 20 m og 2 km.");
  show("measure-note", notes.join(" "));
  if (view) view.showMeasures({ objects, event, junctions }, sure);
}

// ---------- Fixed scales and the 20 mm test line (product owner, 2026-12-18) ----------

function storedNumber(key, ok, fallback) {
  const v = Number(localStorage.getItem(key));
  return ok(v) ? v : fallback;
}

let scale = storedNumber("bilo-scale", (v) => MEASURE.SCALES.includes(v), MEASURE.DEFAULT_SCALE);
let ppi = storedNumber("bilo-ppi", MEASURE.okPpi, MEASURE.DEFAULT_PPI);

function applyScale() {
  for (const b of $("scales").children) b.setAttribute("aria-pressed", String(Number(b.dataset.scale) === scale));
  $("test-line").style.width = `${MEASURE.pointsFor(20, ppi)}px`;
  if (view) view.setResolution(MEASURE.resolutionFor(scale, ppi));
  // S9: the labels are placed in screen points, so place them again at the new scale.
  if (measures && lastMeasure) showMeasures(lastMeasure.r, lastMeasure.sure);
}

for (const s of MEASURE.SCALES) {
  const b = document.createElement("button");
  b.textContent = MEASURE.scaleText(s);
  b.dataset.scale = String(s);
  b.addEventListener("click", () => {
    scale = s;
    localStorage.setItem("bilo-scale", String(s));
    applyScale();
  });
  $("scales").appendChild(b);
}

$("measured-save").addEventListener("click", () => {
  const mm = Number(String($("measured").value).replace(",", "."));
  const next = MEASURE.correctedPpi(ppi, 20, mm);
  if (next === null) {
    show("scale-msg", MEASURE.correctedPpi(MEASURE.DEFAULT_PPI, 20, mm) === null
      ? "Skriv det, du målte, i millimeter (mellem 10 og 40)."
      : "Stregen kan ikke rettes mere. Tryk på \"Som fra start\" og mål igen.");
    return;
  }
  ppi = next;
  localStorage.setItem("bilo-ppi", String(ppi));
  $("measured").value = "";
  show("scale-msg", "Målestokken er rettet. Mål stregen igen: nu skal den være 20 mm.");
  applyScale();
});

$("measured-reset").addEventListener("click", () => {
  ppi = MEASURE.DEFAULT_PPI;
  localStorage.removeItem("bilo-ppi");
  show("scale-msg", "Målestokken er sat som fra start.");
  applyScale();
});
applyScale();

// ---------- Time control (product owner, 2026-12-18) ----------
// Metres driven and minutes since the last press of "Tidskontrol"; kept if the app is closed and opened again.

let tc = null;           // {t0 (ms), metres (before this tracker), base and breaks (tracker's at start or reset), unsure}

// Metres driven while the app was closed, in a GPS gap or at a jump are missing: then the time control is unsure
// (security review H1, 2026-12-19).
function loadTimeControl() {
  const v = MEASURE.parseTimeControl(localStorage.getItem("bilo-tidskontrol"), Date.now());
  tc = v ? { t0: v.t0, metres: v.metres, base: 0, breaks: 0, unsure: true } : null;
}

function timeControlMetres() {
  return tc ? tc.metres + ((measures ? measures.tracker.state().driven : 0) - tc.base) : 0;
}

function timeControlUnsure() {
  return Boolean(tc && (tc.unsure || (measures && measures.tracker.state().breaks > tc.breaks)));
}

function showTimeControl() {
  show("tc-value", tc ? MEASURE.timeControlText(timeControlMetres(), Date.now() - tc.t0) : "–");
  const unsure = timeControlUnsure() || Boolean(lastMeasure && !lastMeasure.sure);
  $("tc-value").classList.toggle("tc-unsure", Boolean(tc) && unsure);
  show("tc-note", tc && timeControlUnsure() ? "Tidskontrollens meter kan mangle noget: GPS'en var væk, eller appen var lukket." : "");
}

function saveTimeControl() {
  if (tc) {
    localStorage.setItem("bilo-tidskontrol",
      JSON.stringify({ t0: tc.t0, metres: timeControlMetres(), unsure: timeControlUnsure() }));
  }
}

$("tc-reset").addEventListener("click", () => {
  const st = measures ? measures.tracker.state() : null;
  tc = { t0: Date.now(), metres: 0, base: st ? st.driven : 0, breaks: st ? st.breaks : 0, unsure: false };
  saveTimeControl();
  showTimeControl();
});
loadTimeControl();
setInterval(() => { showTimeControl(); saveTimeControl(); }, 1000);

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
    trackXy = [];
    if (view) view.showTrack(trackXy);
    showTrack();
    show("duration", "–");
    show("gap", "–");
  }
  $("record").textContent = recording ? "Stop optagelse" : "Optag tur";
});
$("save").addEventListener("click", saveTrack);
showPackageFacts();
