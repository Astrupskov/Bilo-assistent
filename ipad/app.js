"use strict";

const APP_VERSION = "0.1.0";

// Normal: 20 steps of 100 MB = 2 GB. "?test=1": 3 steps of 1 MB, for a quick check on a PC.
const TEST_MODE = new URLSearchParams(location.search).get("test") === "1";
const STEPS = TEST_MODE ? 3 : 20;
const STEP_BYTES = TEST_MODE ? S0.MIB : 100 * S0.MIB;

function $(id) {
  return document.getElementById(id);
}

function show(id, text) {
  $(id).textContent = text;
}

// ---------- App ----------

show("version", APP_VERSION);
show("standalone", window.navigator.standalone || matchMedia("(display-mode: standalone)").matches ? "Ja" : "Nej");
show("target", S0.formatBytes(STEPS * STEP_BYTES));
if (TEST_MODE) {
  $("testmode").hidden = false;
  $("corrupt").hidden = false;
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js")
    .then(() => navigator.serviceWorker.ready)
    .then(() => show("offline", "Ja"))
    .catch(() => show("offline", "Nej"));
} else {
  show("offline", "Nej");
}

// ---------- Storage ----------

const storageButtons = ["write", "check", "delete", "corrupt"];
let worker = null;
let lastBytesDone = 0;

function setBusy(busy) {
  for (const id of storageButtons) $(id).disabled = busy;
}

async function showEstimate() {
  if (!navigator.storage || !navigator.storage.estimate) return;
  try {
    const est = await navigator.storage.estimate();
    show("usage", S0.formatBytes(est.usage));
    show("quota", S0.formatBytes(est.quota));
  } catch (err) {
    show("usage", "ukendt");
  }
  if (navigator.storage.persisted) {
    show("persisted", (await navigator.storage.persisted()) ? "Ja" : "Nej");
  }
}

function showStored(steps, stepBytes, started) {
  show("stored", S0.formatBytes(steps * stepBytes));
  show("stored-age", started ? S0.formatAge(Date.now() - started) : "–");
}

const RESULT_TEXT = { ok: "i orden", wrong: "FORKERT indhold", wrong_size: "FORKERT størrelse", missing: "MANGLER" };

function onWorkerMessage(event) {
  const m = event.data;
  if (m.type === "progress") {
    lastBytesDone = m.bytesDone;
    show("storage-msg", `Gemmer ... ${S0.formatBytes(m.bytesDone)} af ${S0.formatBytes(STEPS * STEP_BYTES)}`);
    show("stored", S0.formatBytes(m.bytesDone));
    showEstimate();
  } else if (m.type === "written") {
    show("storage-msg", `Færdig: ${S0.formatBytes(m.bytesDone)} gemt på ${Math.round(m.ms / 1000)} sekunder.`);
    showStored(m.steps, STEP_BYTES, Date.now());
    setBusy(false);
    showEstimate();
  } else if (m.type === "checking") {
    show("storage-msg", `Kontrollerer ... del ${m.step} af ${m.steps}`);
  } else if (m.type === "checked") {
    const list = $("check-results");
    list.textContent = "";
    if (!m.results.length) {
      show("storage-msg", "Der er ingen testdata at kontrollere.");
    } else {
      const ok = m.results.filter((r) => r.result === "ok").length;
      show("storage-msg", `Kontrol færdig: ${ok} af ${m.results.length} dele i orden.`);
      for (const r of m.results) {
        const li = document.createElement("li");
        li.textContent = `Del ${r.step}: ${RESULT_TEXT[r.result] || r.result}`;
        li.className = r.result === "ok" ? "ok" : "fail";
        list.appendChild(li);
      }
      showStored(m.results.length, m.stepBytes, m.started);
    }
    setBusy(false);
    showEstimate();
  } else if (m.type === "deleted") {
    show("storage-msg", "Testdata er slettet.");
    $("check-results").textContent = "";
    showStored(0, 0, null);
    setBusy(false);
    showEstimate();
  } else if (m.type === "corrupted") {
    show("storage-msg", "Én byte i del 1 er ændret. Tryk Kontrollér.");
    setBusy(false);
  } else if (m.type === "status") {
    showStored(m.steps, m.stepBytes, m.started);
  } else if (m.type === "error") {
    let text;
    if (m.message === "NO_SYNC_ACCESS") {
      text = "Denne iPad kan ikke gemme filer på den måde, appen prøver. Opdatér iPadOS og prøv igen.";
    } else if (m.cmd === "write") {
      text = `Stoppede efter ${S0.formatBytes(lastBytesDone)}: der var ikke plads, eller iPad'en sagde nej.`;
    } else {
      text = "Noget gik galt.";
    }
    show("storage-msg", `${text} (${m.name}: ${m.message})`);
    setBusy(false);
    showEstimate();
  }
}

function send(cmd, extra) {
  setBusy(true);
  worker.postMessage(Object.assign({ cmd }, extra));
}

if (window.Worker && navigator.storage && navigator.storage.getDirectory) {
  worker = new Worker("storage-worker.js");
  worker.onmessage = onWorkerMessage;
  worker.onerror = () => {
    show("storage-msg", "Lager-prøven kunne ikke starte.");
    setBusy(false);
  };
  worker.postMessage({ cmd: "status" });
} else {
  show("storage-msg", "Denne browser kan ikke gemme filer til appen.");
  setBusy(true);
}
showEstimate();

$("write").addEventListener("click", async () => {
  if (navigator.storage.persist) {
    try {
      await navigator.storage.persist();
    } catch (err) {
      // The answer is shown by showEstimate().
    }
  }
  lastBytesDone = 0;
  $("check-results").textContent = "";
  show("storage-msg", "Gemmer ...");
  send("write", { steps: STEPS, stepBytes: STEP_BYTES });
});
$("check").addEventListener("click", () => {
  show("storage-msg", "Kontrollerer ...");
  send("check");
});
$("delete").addEventListener("click", () => {
  if (confirm("Slet alle testdata?")) send("delete");
});
$("corrupt").addEventListener("click", () => send("corrupt"));

// ---------- GPS ----------

let watchId = null;
let lastFix = null;
let recording = false;
let track = [];
let wakeLock = null;

const GPS_ERRORS = {
  1: "Appen må ikke bruge din placering. Tillad det under Indstillinger → Anonymitet og sikkerhed → Lokalitetstjenester.",
  2: "Ingen placering lige nu.",
  3: "Det tog for lang tid at finde placeringen.",
};

function onPosition(pos) {
  const c = pos.coords;
  lastFix = { t: pos.timestamp, lat: c.latitude, lon: c.longitude, acc: c.accuracy, speed: c.speed, heading: c.heading };
  show("gps-msg", "");
  show("position", `${c.latitude.toFixed(6)}, ${c.longitude.toFixed(6)}`);
  show("accuracy", `± ${Math.round(c.accuracy)} m`);
  show("speed", S0.formatSpeed(c.speed));
  show("course", S0.formatCourse(c.heading));
  if (recording) {
    track.push(lastFix);
    showTrack();
  }
  refreshAge();
}

function onPositionError(err) {
  show("gps-msg", GPS_ERRORS[err.code] || "GPS virker ikke lige nu.");
}

// Shown every second, so a stale reading is visible even when no new reading arrives (T9).
function refreshAge() {
  if (!lastFix) return;
  const age = Date.now() - lastFix.t;
  show("age", `${Math.round(age / 1000)} sekunder siden`);
  const sure = S0.fixIsSure(age, lastFix.acc);
  show("quality", sure ? "God" : "Usikker");
  $("quality").className = sure ? "ok" : "fail";
}
setInterval(refreshAge, 1000);

function showTrack() {
  show("points", String(track.length));
  if (track.length > 1) {
    show("duration", S0.formatAge(track[track.length - 1].t - track[0].t));
    show("gap", `${S0.maxGap(track)} sekunder`);
  }
  $("save").disabled = track.length === 0;
}

function startGps() {
  if (watchId !== null) return;
  if (!navigator.geolocation) {
    show("gps-msg", "Denne browser kan ikke bruge GPS.");
    return;
  }
  show("gps-msg", "Venter på GPS ...");
  watchId = navigator.geolocation.watchPosition(onPosition, onPositionError,
    { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
  $("gps").textContent = "Stop GPS";
  $("record").disabled = false;
}

function stopGps() {
  if (watchId !== null) navigator.geolocation.clearWatch(watchId);
  watchId = null;
  $("gps").textContent = "Start GPS";
  if (recording) stopRecording();
  $("record").disabled = true;
}

async function keepScreenOn() {
  if (!("wakeLock" in navigator)) {
    show("wakelock", "Nej (ikke muligt på denne iPad)");
    return;
  }
  try {
    wakeLock = await navigator.wakeLock.request("screen");
    show("wakelock", "Ja");
    wakeLock.addEventListener("release", () => {
      if (recording) show("wakelock", "Nej (slået fra)");
    });
  } catch (err) {
    show("wakelock", "Nej");
  }
}

function startRecording() {
  track = [];
  recording = true;
  showTrack();
  show("duration", "–");
  show("gap", "–");
  $("record").textContent = "Stop optagelse";
  keepScreenOn();
}

function stopRecording() {
  recording = false;
  $("record").textContent = "Optag tur";
  if (wakeLock) wakeLock.release().catch(() => {});
  wakeLock = null;
  show("wakelock", "–");
}

// The screen lock is released when the app goes to the background; ask again when it comes back.
document.addEventListener("visibilitychange", () => {
  if (recording && document.visibilityState === "visible") keepScreenOn();
});

function fileName() {
  const d = new Date(track.length ? track[0].t : Date.now());
  const p = (n) => String(n).padStart(2, "0");
  return `tur-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}.csv`;
}

// The track leaves the iPad only when the user saves or shares it (T4).
async function saveTrack() {
  const name = fileName();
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

$("gps").addEventListener("click", () => (watchId === null ? startGps() : stopGps()));
$("record").addEventListener("click", () => (recording ? stopRecording() : startRecording()));
$("save").addEventListener("click", saveTrack);
