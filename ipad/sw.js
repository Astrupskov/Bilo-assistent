"use strict";

// Keeps the app's own files offline. Race packages are stored separately (S4), not in this cache.
const CACHE = "bilo-observator-app-0.7.1";
const FILES = [
  "./", "index.html", "style.css", "app.js", "s0lib.js", "pkglib.js", "measure.js", "roads.js", "objreader.js", "map.js", "package-worker.js",
  "manifest.webmanifest", "vendor/ol.js", "vendor/ol.css", "vendor/proj4.js",
];

self.addEventListener("install", (event) => {
  // "reload" skips the browser's HTTP cache, so a new version never stores old files.
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: "reload" })))));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  event.respondWith(caches.match(event.request).then((hit) => hit || fetch(event.request)));
});
