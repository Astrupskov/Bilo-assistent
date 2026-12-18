"use strict";

// S0 helpers with no browser access (formatting, GPS reading quality, track files), used by the page (app.js).
// Tested by tests.html.

(function (root) {
  const MIB = 1024 * 1024;
  const GIB = 1024 * MIB;

  // Thresholds for a GPS reading shown as sure (T9). ASSUMPTION - confirm.
  const MAX_FIX_AGE_MS = 5000;
  const MAX_FIX_ACCURACY_M = 30;

  function isNumber(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function formatBytes(bytes) {
    if (!isNumber(bytes)) return "ukendt";
    if (bytes < GIB) return `${Math.round(bytes / MIB)} MB`;
    return `${(bytes / GIB).toFixed(1).replace(".", ",")} GB`;
  }

  function formatSpeed(metresPerSecond) {
    if (!isNumber(metresPerSecond) || metresPerSecond < 0) return "–";
    return `${Math.round(metresPerSecond * 3.6)} km/t`;
  }

  function formatCourse(degrees) {
    if (!isNumber(degrees) || degrees < 0) return "–";
    return `${Math.round(degrees) % 360}°`;
  }

  function fixIsSure(ageMs, accuracyM) {
    return isNumber(ageMs) && isNumber(accuracyM) && ageMs <= MAX_FIX_AGE_MS && accuracyM <= MAX_FIX_ACCURACY_M;
  }

  function formatAge(ms) {
    const minutes = Math.floor(ms / 60000);
    if (minutes < 1) return "under 1 min";
    if (minutes < 60) return `${minutes} min`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours} t ${minutes % 60} min`;
    const days = Math.floor(hours / 24);
    return `${days} ${days === 1 ? "dag" : "dage"} ${hours % 24} t`;
  }

  function cell(v, digits) {
    return isNumber(v) ? v.toFixed(digits) : "";
  }

  // Track points: {t (ms since 1970), lat, lon, acc (m), speed (m/s), heading (degrees)}.
  function trackCsv(points) {
    let out = "tid,bredde,laengde,noejagtighed_m,fart_m_s,kurs_grader\n";
    for (const p of points) {
      out += [new Date(p.t).toISOString(), cell(p.lat, 7), cell(p.lon, 7), cell(p.acc, 1),
        cell(p.speed, 2), cell(p.heading, 1)].join(",") + "\n";
    }
    return out;
  }

  // Longest pause between two readings, in whole seconds.
  function maxGap(points) {
    let gap = 0;
    for (let i = 1; i < points.length; i++) gap = Math.max(gap, points[i].t - points[i - 1].t);
    return Math.round(gap / 1000);
  }

  root.S0 = {
    MIB, GIB, MAX_FIX_AGE_MS, MAX_FIX_ACCURACY_M,
    formatBytes, formatSpeed, formatCourse, fixIsSure, formatAge, trackCsv, maxGap,
  };
})(typeof self !== "undefined" ? self : this);
