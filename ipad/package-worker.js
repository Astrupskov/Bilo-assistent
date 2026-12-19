"use strict";

// S4: keeps the race package in the app's own storage (OPFS), from a Web Worker, because createSyncAccessHandle
// (the write path that worked for 2 GB in S0 on the iPad) exists only in workers.
//
// Storage layout (fixed names only):
//   package-a.tar / package-b.tar   the imported .bilo file, byte for byte (two slots, so the old package is kept
//                                   until a new one is fully in)
//   index-a.json / index-b.json     where each tile and part sits in that slot's tar (from pkglib.scanTar)
//   current.json                    which slot is in use, with the package facts the app shows
//
// Messages in:  {cmd: "status"} | {cmd: "import", file} | {cmd: "delete"}
// Messages out: {type: "status", current} | {type: "progress", done, total, phase} | {type: "imported", current}
//               | {type: "deleted"} | {type: "error", code, detail}

importScripts("pkglib.js", "measure.js", "roads.js", "objreader.js");

const CHUNK = PKG.PIECE_BYTES;   // S5: one copy step is one checksum piece
const SPARE = 64 * PKG.MIB;        // room left free besides the package itself
const CURRENT = "current.json";
const SLOTS = ["a", "b"];

function tarName(slot) {
  return `package-${slot}.tar`;
}

function indexName(slot) {
  return `index-${slot}.json`;
}

async function root() {
  return navigator.storage.getDirectory();
}

async function remove(dir, name) {
  try {
    await dir.removeEntry(name);
  } catch (err) {
    if (err.name !== "NotFoundError") throw err;
  }
}

async function writeWhole(dir, name, text) {
  const fh = await dir.getFileHandle(name, { create: true });
  const h = await fh.createSyncAccessHandle();
  try {
    const bytes = new TextEncoder().encode(text);
    h.truncate(0);
    h.write(bytes, { at: 0 });
    h.flush();
  } finally {
    h.close();
  }
}

async function readCurrent(dir) {
  try {
    const file = await (await dir.getFileHandle(CURRENT)).getFile();
    if (file.size > PKG.MIB) return null;
    const c = JSON.parse(await file.text());
    if (!c || !SLOTS.includes(c.slot)) return null;
    await dir.getFileHandle(tarName(c.slot));
    await dir.getFileHandle(indexName(c.slot));
    return c;
  } catch (err) {
    return null;     // no package, or a half-written current.json: shown as "no package"
  }
}

async function status() {
  postMessage({ type: "status", current: await readCurrent(await root()) });
}

async function enoughSpace(bytes) {
  if (!navigator.storage.estimate) return true;
  const est = await navigator.storage.estimate();
  if (typeof est.quota !== "number" || typeof est.usage !== "number") return true;
  return est.quota - est.usage >= bytes + SPARE;
}

async function importPackage(file) {
  if (!file || typeof file.size !== "number") throw new PKG.PackageError("NOT_PACKAGE", "no file");
  if (file.size > PKG.LIMITS.package) throw new PKG.PackageError("TOO_BIG", "file");
  if (file.size < 2 * PKG.BLOCK) throw new PKG.PackageError("NOT_PACKAGE", "too small");
  // A quick look at the first header, so a wrong file is refused before gigabytes are copied.
  const first = PKG.readHeader(new Uint8Array(await file.slice(0, PKG.BLOCK).arrayBuffer()));
  if (!first || first.name !== "manifest.json") throw new PKG.PackageError("NOT_PACKAGE", "manifest not first");
  if (!(await enoughSpace(file.size))) throw new PKG.PackageError("NO_SPACE");

  const dir = await root();
  const old = await readCurrent(dir);
  const slot = old && old.slot === "a" ? "b" : "a";
  await remove(dir, tarName(slot));
  await remove(dir, indexName(slot));

  let handle = null;
  try {
    const fh = await dir.getFileHandle(tarName(slot), { create: true });
    handle = await fh.createSyncAccessHandle();
    handle.truncate(0);
    const hashes = [];      // S5: SHA-256 of each copied piece, checked against checksums.json below
    for (let pos = 0; pos < file.size; pos += CHUNK) {
      const buf = new Uint8Array(await file.slice(pos, Math.min(pos + CHUNK, file.size)).arrayBuffer());
      if (!buf.length) throw new PKG.PackageError("CUT", "file shorter than it said");
      const n = handle.write(buf, { at: pos });
      if (n !== buf.length) throw new PKG.PackageError("NO_SPACE", "short write");
      hashes.push(buf.length === CHUNK ? PKG.hex(await crypto.subtle.digest("SHA-256", buf)) : null);
      postMessage({ type: "progress", phase: "copy", done: pos + buf.length, total: file.size });
    }
    handle.flush();
    const size = handle.getSize();
    if (size !== file.size) throw new PKG.PackageError("CUT", "stored size differs");

    postMessage({ type: "progress", phase: "check", done: 0, total: size });
    const readAt = (offset, length) => {
      const b = new Uint8Array(length);
      const n = handle.read(b, { at: offset });
      return b.subarray(0, n);
    };
    const scan = PKG.scanTar(readAt, size);
    const [mOff, mSize] = scan.files.manifest;
    let manifest;
    try {
      manifest = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(readAt(mOff, mSize)));
    } catch (err) {
      throw new PKG.PackageError("BAD_DESCRIPTION", "manifest is not JSON");
    }
    const pkg = PKG.checkManifest(manifest, scan);
    await checkPieces(scan, readAt, hashes);
    checkContent(scan, readAt, pkg);
    handle.close();
    handle = null;

    await writeWhole(dir, indexName(slot), JSON.stringify({ files: scan.files, tiles: scan.tiles }));
    const current = {
      slot,
      fileName: String(file.name || "").slice(0, 120),
      bytes: size,
      imported: Date.now(),
      pkg,
    };
    await writeWhole(dir, CURRENT, JSON.stringify(current));
    // Always clear the other slot, also when an unreadable current.json hid an older package there.
    const other = slot === "a" ? "b" : "a";
    await remove(dir, tarName(other));
    await remove(dir, indexName(other));
    postMessage({ type: "imported", current });
  } catch (err) {
    if (handle) {
      try { handle.close(); } catch (e) { /* already closed */ }
    }
    await remove(dir, tarName(slot)).catch(() => {});
    await remove(dir, indexName(slot)).catch(() => {});
    if (err && (err.name === "QuotaExceededError")) throw new PKG.PackageError("NO_SPACE", err.message);
    throw err;
  }
}

// S5: the pieces before checksums.json against its SHA-256 list. Whole pieces were hashed while copying; the last,
// shorter piece (it ends where the checksums' header starts) is read back and hashed here.
async function checkPieces(scan, readAt, hashes) {
  let doc = null;
  if (scan.files.checksums) {
    const [off, size] = scan.files.checksums;
    try {
      doc = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(readAt(off, size)));
    } catch (err) {
      throw new PKG.PackageError("BAD_DESCRIPTION", "checksums are not JSON");
    }
  }
  const covered = scan.checksumsAt;
  const computed = [];
  if (doc !== null && covered !== null) {
    const whole = Math.floor(covered / CHUNK);
    for (let i = 0; i < whole; i++) computed.push(hashes[i]);
    if (covered % CHUNK) {
      const start = whole * CHUNK;
      const piece = readAt(start, covered - start);
      computed.push(PKG.hex(await crypto.subtle.digest("SHA-256", piece)));
    }
  }
  PKG.checkChecksums(doc, covered, computed);
}

// S5: the intersections and the object index are read through the same checks the map screen uses, so a package
// whose parts cannot be read is refused at import, not found out while driving (T1, T9).
function checkContent(scan, readAt, pkg) {
  const text = (kind) => {
    const [off, size] = scan.files[kind];
    return new TextDecoder("utf-8", { fatal: true }).decode(readAt(off, size));
  };
  try {
    if (scan.files.intersections) new MEASURE.Intersections(JSON.parse(text("intersections")), pkg.area);
    if (scan.files.roads) new ROADS.Roads(readAt(scan.files.roads[0], scan.files.roads[1]));     // S8
    if (scan.files["objects-index"] || scan.files["objects-bin"]) {
      if (!scan.files["objects-index"] || !scan.files["objects-bin"]) throw new Error("objects: one part missing");
      const [binAt, binSize] = scan.files["objects-bin"];
      const meta = OBJREADER.checkMeta(JSON.parse(text("objects-index")), binSize);
      OBJREADER.checkHeader(readAt(binAt, OBJREADER.HEADER), meta);
      const table = OBJREADER.readCellTable(readAt(binAt + OBJREADER.HEADER, meta.cols * meta.rows * OBJREADER.CELL),
        meta);
      // Every cell is decoded once, so a broken part is found now and not while driving (security review L5).
      for (let k = 0; k < meta.cols * meta.rows; k++) {
        const first = table[2 * k], count = table[2 * k + 1];
        if (!count) continue;
        const pb = readAt(binAt + meta.partsAt + first * OBJREADER.PART, count * OBJREADER.PART);
        const [lo, hi] = OBJREADER.vertexRange(pb, meta);
        if ((hi - lo) * OBJREADER.VERTEX > 16 * PKG.MIB) throw new Error("objects: cell too big");
        const vb = readAt(binAt + meta.verticesAt + lo * OBJREADER.VERTEX, (hi - lo) * OBJREADER.VERTEX);
        OBJREADER.decodeCell(meta, k % meta.cols, Math.floor(k / meta.cols), pb, vb, lo);
      }
    }
  } catch (err) {
    throw new PKG.PackageError("BAD_CONTENT", err && err.message);
  }
}

async function deletePackage() {
  const dir = await root();
  await remove(dir, CURRENT);
  for (const slot of SLOTS) {
    await remove(dir, tarName(slot));
    await remove(dir, indexName(slot));
  }
  postMessage({ type: "deleted" });
}

async function run(m) {
  try {
    if (!navigator.storage || !navigator.storage.getDirectory) throw new PKG.PackageError("NO_STORAGE");
    if (m.cmd === "status") await status();
    else if (m.cmd === "import") await importPackage(m.file);
    else if (m.cmd === "delete") await deletePackage();
  } catch (err) {
    const known = err instanceof PKG.PackageError;
    let code = known ? err.code : "FAILED";
    if (!known && err && err.name === "NotSupportedError") code = "NO_STORAGE";
    postMessage({ type: "error", cmd: m.cmd, code, detail: known ? err.detail : `${err && err.name}: ${err && err.message}` });
  }
}

// One command at a time: a second import or a delete waits until the running one is done (they share the slots).
let queue = Promise.resolve();
onmessage = (event) => {
  const m = event.data || {};
  queue = queue.then(() => run(m));
};
