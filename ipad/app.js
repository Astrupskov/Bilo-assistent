"use strict";

const APP_VERSION = "0.0.1";

function show(id, text) {
  document.getElementById(id).textContent = text;
}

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
