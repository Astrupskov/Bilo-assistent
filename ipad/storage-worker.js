"use strict";

// S0 storage test: writes and reads test files in the browser's own file storage (OPFS) with sync access
// handles, which work in a worker on iPad Safari 16.4+. Only files named "s0-*" are touched.

importScripts("s0lib.js");

const BLOCK_BYTES = 4 * S0.MIB;
const META = "s0-meta.json";

function stepName(step) {
  return `s0-step-${String(step).padStart(2, "0")}.bin`;
}

async function root() {
  return navigator.storage.getDirectory();
}

async function openHandle(name, create) {
  const fileHandle = await (await root()).getFileHandle(name, { create });
  if (typeof fileHandle.createSyncAccessHandle !== "function") {
    throw new Error("NO_SYNC_ACCESS");
  }
  return fileHandle.createSyncAccessHandle();
}

async function readMeta() {
  let access;
  try {
    access = await openHandle(META, false);
  } catch (err) {
    if (err.name === "NotFoundError") return null;
    throw err;
  }
  try {
    const size = access.getSize();
    if (size > 64 * 1024) throw new Error("meta file too large");
    const bytes = new Uint8Array(size);
    access.read(bytes, { at: 0 });
    const meta = JSON.parse(new TextDecoder().decode(bytes));
    if (!meta || !Array.isArray(meta.steps) || typeof meta.stepBytes !== "number") throw new Error("bad meta file");
    return meta;
  } finally {
    access.close();
  }
}

async function writeMeta(meta) {
  const access = await openHandle(META, true);
  try {
    const bytes = new TextEncoder().encode(JSON.stringify(meta));
    access.truncate(0);
    access.write(bytes, { at: 0 });
    access.flush();
  } finally {
    access.close();
  }
}

async function removeTestFiles() {
  const dir = await root();
  const names = [];
  for await (const name of dir.keys()) {
    if (name.startsWith("s0-")) names.push(name);
  }
  for (const name of names) await dir.removeEntry(name);
  return names.length;
}

async function writeSteps(steps, stepBytes) {
  await removeTestFiles();
  const meta = { stepBytes, started: Date.now(), steps: [] };
  await writeMeta(meta);
  const words = new Uint32Array(BLOCK_BYTES / 4);
  const bytes = new Uint8Array(words.buffer);
  let done = 0;
  for (let step = 0; step < steps; step++) {
    const t0 = Date.now();
    const access = await openHandle(stepName(step), true);
    try {
      access.truncate(0);
      for (let at = 0; at < stepBytes; at += BLOCK_BYTES) {
        const len = Math.min(BLOCK_BYTES, stepBytes - at);
        const view = len === BLOCK_BYTES ? words : new Uint32Array(words.buffer, 0, len / 4);
        S0.fillBlock(step, at / 4, view);
        const written = access.write(len === BLOCK_BYTES ? bytes : new Uint8Array(words.buffer, 0, len), { at });
        if (written !== len) throw new Error(`only ${written} of ${len} bytes written`);
        done += len;
      }
      access.flush();
    } catch (err) {
      err.bytesDone = done;
      err.step = step;
      throw err;
    } finally {
      access.close();
    }
    meta.steps.push({ written: Date.now(), ms: Date.now() - t0 });
    await writeMeta(meta);
    postMessage({ type: "progress", step: step + 1, steps, bytesDone: done });
  }
  return { type: "written", steps, bytesDone: done, ms: Date.now() - meta.started };
}

async function checkSteps() {
  const meta = await readMeta();
  if (!meta) return { type: "checked", results: [], started: null };
  const words = new Uint32Array(BLOCK_BYTES / 4);
  const results = [];
  for (let step = 0; step < meta.steps.length; step++) {
    let result = "ok";
    let access;
    try {
      access = await openHandle(stepName(step), false);
    } catch (err) {
      if (err.name !== "NotFoundError") throw err;
      result = "missing";
    }
    if (access) {
      try {
        if (access.getSize() !== meta.stepBytes) {
          result = "wrong_size";
        } else {
          for (let at = 0; at < meta.stepBytes && result === "ok"; at += BLOCK_BYTES) {
            const len = Math.min(BLOCK_BYTES, meta.stepBytes - at);
            const view = new Uint32Array(words.buffer, 0, len / 4);
            const read = access.read(new Uint8Array(words.buffer, 0, len), { at });
            if (read !== len || S0.checkBlock(step, at / 4, view) !== -1) result = "wrong";
          }
        }
      } finally {
        access.close();
      }
    }
    results.push({ step: step + 1, result, written: meta.steps[step].written });
    postMessage({ type: "checking", step: step + 1, steps: meta.steps.length });
  }
  return { type: "checked", results, started: meta.started, stepBytes: meta.stepBytes };
}

// Test mode only: change one byte in the first file, so the check must report it.
async function corruptFirst() {
  const access = await openHandle(stepName(0), false);
  try {
    const one = new Uint8Array(1);
    access.read(one, { at: 1000 });
    one[0] ^= 0xff;
    access.write(one, { at: 1000 });
    access.flush();
  } finally {
    access.close();
  }
  return { type: "corrupted" };
}

async function status() {
  const meta = await readMeta();
  return { type: "status", steps: meta ? meta.steps.length : 0, stepBytes: meta ? meta.stepBytes : 0,
    started: meta ? meta.started : null };
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  try {
    let reply;
    if (msg.cmd === "write") reply = await writeSteps(msg.steps, msg.stepBytes);
    else if (msg.cmd === "check") reply = await checkSteps();
    else if (msg.cmd === "delete") reply = { type: "deleted", files: await removeTestFiles() };
    else if (msg.cmd === "corrupt") reply = await corruptFirst();
    else if (msg.cmd === "status") reply = await status();
    else throw new Error("unknown command");
    postMessage(reply);
  } catch (err) {
    postMessage({ type: "error", cmd: msg.cmd, name: err.name || "Error", message: String(err.message || err),
      step: err.step, bytesDone: err.bytesDone });
  }
};
