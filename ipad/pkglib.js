"use strict";

// S4 helpers with no browser access, shared by the page (app.js, map.js) and the package worker (importScripts).
// Tested by tests.html.
//
// A race package arrives as one `.bilo` file: a plain ustar tar written by the PC's `pack` command (prep/pack.py).
// It is read as a fixed layout only (threat model T1): 512-byte headers with a checksum, fixed names, sizes checked
// against limits before anything is used, and a cut-off file found before the package is taken into use.

(function (root) {
  const MIB = 1024 * 1024;
  const GIB = 1024 * MIB;
  const BLOCK = 512;

  const LIMITS = {
    package: 8 * GIB,          // ASSUMPTION - confirm: the same 8 GiB as prep/pack.py
    tiles: 40000,              // S1's tile limit for one race package
    manifest: MIB,             // S1's manifest limit
    tile: 4 * 512 * 512 + MIB, // O-Rens's tile size cap (orens.fetch.wms.tile_max_bytes)
    "objects-index": MIB,
    "objects-bin": 500 * MIB,  // S3's hard limit
    intersections: 64 * MIB,
    roads: 100 * MIB,          // S8: prep/pack.py PART_MAX_BYTES["roads/roads.bin"]
    checksums: MIB,            // S5: prep/pack.py PART_MAX_BYTES["checksums.json"]
    maptype: 64 * 1024,        // S7: prep/pack.py MAPTYPE_MAX_BYTES
  };
  const PIECE_BYTES = 8 * MIB; // S5: prep/pack.py PIECE_BYTES; the worker copies in pieces of this size

  const GRID_ORIGIN = [400000, 6420000];   // orens.fetch.tiles.GRID_ORIGIN
  const KORT25_MPP = 1.25;                 // level 0; level k is 1.25 m x 2**k
  const MAX_SIDE_M = 100000;               // S1's largest race area
  const DENMARK = [440000, 6040000, 900000, 6410000];  // orens.geo.DENMARK_BBOX, as S1 checks the area

  const FIXED_NAMES = {
    "manifest.json": "manifest",
    "intersections/intersections.json": "intersections",
    "roads/roads.bin": "roads",
    "objects/index.json": "objects-index",
    "objects/objects.bin": "objects-bin",
    "checksums.json": "checksums",
  };
  const TILE_NAME = /^tiles\/kort25_L([0-5])_(\d{1,6})_(\d{1,6})\.png$/;

  // S7: the extra map types, each in its own file next to the package (prep/maptypes.py TYPES). Only these names
  // are ever used, also in the app's own file names (T2). DTK25 is the package's own map.
  const MAP_TYPES = {
    dtk50: { label: "DTK50", levels: [0, 1, 2] },
    dtk100: { label: "DTK100", levels: [2] },
    vektor: { label: "Vektor", levels: [0, 1, 2] },
    hoeje: { label: "Høje MB", levels: [1, 2] },     // S7 step 2: høje målebordsblade (1842-1899)
    lave: { label: "Lave MB", levels: [1, 2] },      // lave målebordsblade (1901-1971)
  };
  const MAIN_TYPE = "dtk25";
  const MAIN_LABEL = "DTK25";
  const TYPE_FIXED_NAMES = { "maptype.json": "maptype", "checksums.json": "checksums" };
  const TYPE_TILE_NAME = /^tiles\/(dtk50|dtk100|vektor|hoeje|lave)_L([0-5])_(\d{1,6})_(\d{1,6})\.png$/;

  // Danish texts for the user, by error code. Plain words, no technical terms (CLAUDE.md).
  const TEXTS = {
    NOT_PACKAGE: "Filen er ikke en løbspakke. Vælg den .bilo-fil, som pc'en har lavet.",
    CUT: "Filen er ikke hel. Kopiér den til iPad'en igen, og prøv igen.",
    UNKNOWN_PART: "Filen indeholder noget, der ikke hører til en løbspakke. Lav den igen på pc'en.",
    TOO_BIG: "Løbspakken er for stor til appen.",
    BAD_DESCRIPTION: "Løbspakkens beskrivelse kan ikke læses. Lav den igen på pc'en.",
    NOT_FINISHED: "Løbspakken er ikke færdig. Hent kortet færdigt på pc'en, og lav pakken igen.",
    MISSING_TILES: "Der mangler kort i løbspakken. Lav den igen på pc'en.",
    NO_SPACE: "Der er ikke plads nok på iPad'en til løbspakken.",
    NO_STORAGE: "Denne iPad kan ikke gemme løbspakken i appen. Opdatér iPadOS, og prøv igen.",
    FAILED: "Løbspakken kunne ikke gemmes.",
    DAMAGED: "Filen er blevet ødelagt undervejs. Kopiér den til iPad'en igen, og prøv igen.",
    BAD_CONTENT: "Løbspakkens kryds eller kortting kan ikke læses. Lav den igen på pc'en.",
    OLD_PACKAGE: "Løbspakken er lavet med en ældre udgave af pc-programmet. Lav den igen på pc'en.",
    PACKAGE_FIRST: "Det er en kortfil. Hent løbspakken først, og hent så kortfilen.",
    OTHER_PACKAGE: "Kortfilen hører til en anden løbspakke. Vælg kortfilen, der blev lavet sammen med løbspakken.",
  };

  class PackageError extends Error {
    constructor(code, detail) {
      super(detail ? `${code}: ${detail}` : code);
      this.code = code;
      this.detail = detail || "";
    }
  }

  function fail(code, detail) {
    throw new PackageError(code, detail);
  }

  function textFor(code) {
    return TEXTS[code] || TEXTS.FAILED;
  }

  function isNumber(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function ascii(bytes, start, length) {
    let s = "";
    for (let i = start; i < start + length; i++) {
      const b = bytes[i];
      if (b === 0) break;
      if (b < 0x20 || b > 0x7e) fail("UNKNOWN_PART", "name is not plain text");
      s += String.fromCharCode(b);
    }
    return s;
  }

  function octal(bytes, start, length) {
    let s = "";
    for (let i = start; i < start + length; i++) {
      const b = bytes[i];
      if (b === 0 || b === 0x20) {
        if (s) break;
        continue;
      }
      if (b < 0x30 || b > 0x37) fail("NOT_PACKAGE", "number field is not octal");
      s += String.fromCharCode(b);
    }
    if (!s || s.length > 16) fail("NOT_PACKAGE", "empty or long number field");
    return parseInt(s, 8);
  }

  // One 512-byte tar header: null for an end block (all zero), else {name, size}. Only regular files of a ustar
  // tar with a right checksum are accepted.
  function readHeader(bytes) {
    if (!bytes || bytes.length < BLOCK) fail("CUT", "short header");
    let zero = true;
    for (let i = 0; i < BLOCK; i++) if (bytes[i] !== 0) { zero = false; break; }
    if (zero) return null;
    let sum = 0;
    for (let i = 0; i < BLOCK; i++) sum += i >= 148 && i < 156 ? 0x20 : bytes[i];
    const magic = [0x75, 0x73, 0x74, 0x61, 0x72];   // "ustar"
    if (!magic.every((b, i) => bytes[257 + i] === b)) fail("NOT_PACKAGE", "not a ustar tar");
    if (octal(bytes, 148, 8) !== sum) fail("NOT_PACKAGE", "header checksum");
    const type = bytes[156];
    if (type !== 0 && type !== 0x30) fail("UNKNOWN_PART", "not a regular file");
    const prefix = ascii(bytes, 345, 155);
    const name = (prefix ? prefix + "/" : "") + ascii(bytes, 0, 100);
    return { name, size: octal(bytes, 124, 12) };
  }

  // What a member is: {kind, key?, level?, col?, row?, type?}. Anything but the fixed names is refused (T1, T2).
  // mode "maptype" (S7): a map type file's names (maptype.json, its tiles, checksums.json).
  function classify(name, mode) {
    const fixed = mode === "maptype" ? TYPE_FIXED_NAMES : FIXED_NAMES;
    if (Object.prototype.hasOwnProperty.call(fixed, name)) return { kind: fixed[name] };
    const m = mode === "maptype" ? TYPE_TILE_NAME.exec(name) : TILE_NAME.exec(name);
    if (!m) fail("UNKNOWN_PART", "unexpected name");
    const n = mode === "maptype" ? 2 : 1;
    const level = Number(m[n]), col = Number(m[n + 1]), row = Number(m[n + 2]);
    return { kind: "tile", level, col, row, key: tileKey(level, col, row), type: mode === "maptype" ? m[1] : MAIN_TYPE };
  }

  function tileKey(level, col, row) {
    return `${level}_${col}_${row}`;
  }

  // A tile must start like a 512 x 512 PNG (signature and IHDR), as S1 stored it and prep/pack.py checks it: a
  // small file that says it is a huge picture never reaches the browser's image decoder (T1).
  const PNG_HEAD = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  function isTilePng(head) {
    if (!head || head.length < 24) return false;
    if (!PNG_HEAD.every((b, i) => head[i] === b)) return false;
    if (String.fromCharCode(head[12], head[13], head[14], head[15]) !== "IHDR") return false;
    const dv = new DataView(head.buffer, head.byteOffset, 24);
    return dv.getUint32(16) === 512 && dv.getUint32(20) === 512;
  }

  function padded(size) {
    return Math.ceil(size / BLOCK) * BLOCK;
  }

  // Reads every header of a tar of `fileSize` bytes through readAt(offset, length) -> Uint8Array (fewer bytes at
  // the end of the file), and returns where everything is: {files: {kind: [offset, size]}, tiles: {key: [offset,
  // size]}, tileCount, levels: {level: count}}. A cut-off file, an unknown name, a duplicate or a part over its
  // limit is refused.
  function scanTar(readAt, fileSize, mode) {
    if (!isNumber(fileSize) || fileSize < 2 * BLOCK) fail("NOT_PACKAGE", "too small");
    if (fileSize > LIMITS.package) fail("TOO_BIG", "package");
    const files = {};
    const tiles = {};
    const levels = {};
    let tileCount = 0;
    let offset = 0;
    let checksumsAt = null;
    const types = new Set();
    for (;;) {
      if (offset + BLOCK > fileSize) fail("CUT", "no end block");
      const header = readHeader(readAt(offset, BLOCK));
      if (header === null) break;
      // S5: the checksums cover every byte before their own header, so nothing may come after them.
      if (checksumsAt !== null) fail("UNKNOWN_PART", "a part after the checksums");
      const what = classify(header.name, mode);
      const limit = what.kind === "tile" ? LIMITS.tile : LIMITS[what.kind];
      if (header.size > limit) fail("TOO_BIG", what.kind);
      const at = offset + BLOCK;
      if (at + header.size > fileSize) fail("CUT", "member runs past the end");
      if (what.kind === "tile") {
        if (tiles[what.key]) fail("UNKNOWN_PART", "tile twice");
        if (++tileCount > LIMITS.tiles) fail("TOO_BIG", "tiles");
        if (header.size === 0) fail("MISSING_TILES", "empty tile");
        if (!isTilePng(readAt(at, 24))) fail("UNKNOWN_PART", "tile is not a 512 x 512 PNG");
        tiles[what.key] = [at, header.size];
        levels[what.level] = (levels[what.level] || 0) + 1;
        types.add(what.type);
      } else {
        if (files[what.kind]) fail("UNKNOWN_PART", "part twice");
        files[what.kind] = [at, header.size];
        if (what.kind === "checksums") checksumsAt = offset;
      }
      offset = at + padded(header.size);
    }
    if (mode === "maptype") {
      if (!files.maptype) fail("BAD_DESCRIPTION", "no map type description");
      if (types.size > 1) fail("UNKNOWN_PART", "tiles of two map types");
    } else if (!files.manifest) {
      fail("BAD_DESCRIPTION", "no manifest");
    }
    return { files, tiles, tileCount, levels, checksumsAt, type: types.size === 1 ? [...types][0] : null };
  }

  function finiteList(v, n) {
    return Array.isArray(v) && v.length === n && v.every(isNumber);
  }

  // The package manifest (S1's manifest.json, as a parsed object) checked against the tar's contents. Returns what
  // the app needs: {area, levels (fine to coarse), origin, tilePx, mpp: {level: m}, tiles, created, objects,
  // intersections}.
  function checkManifest(m, scan) {
    if (!m || typeof m !== "object" || Array.isArray(m)) fail("BAD_DESCRIPTION", "not an object");
    if (m.format !== 1) fail("BAD_DESCRIPTION", "format");
    if (m.crs !== "EPSG:25832") fail("BAD_DESCRIPTION", "crs");
    if (m.complete !== true) fail("NOT_FINISHED");
    const area = m.area;
    if (!finiteList(area, 4) || !(area[0] < area[2] && area[1] < area[3])) fail("BAD_DESCRIPTION", "area");
    const levels = m.levels;
    if (!Array.isArray(levels) || !levels.length || new Set(levels).size !== levels.length ||
        !levels.every((k) => Number.isInteger(k) && k >= 0 && k <= 5)) fail("BAD_DESCRIPTION", "levels");
    const grid = m.grid;
    // Only O-Rens's Kort25 grid is accepted (orens.fetch.tiles): another origin or pixel size would put every
    // tile in the wrong place under the GPS dot without anyone noticing (T9).
    if (!grid || !finiteList(grid.origin, 2) || grid.origin[0] !== GRID_ORIGIN[0] ||
        grid.origin[1] !== GRID_ORIGIN[1] || grid.tile_px !== 512 || !grid.metres_per_pixel) {
      fail("BAD_DESCRIPTION", "grid");
    }
    const mpp = {};
    for (const k of levels) {
      const v = grid.metres_per_pixel[String(k)];
      if (v !== KORT25_MPP * 2 ** k) fail("BAD_DESCRIPTION", "metres per pixel");
      mpp[k] = v;
    }
    const [dminx, dminy, dmaxx, dmaxy] = DENMARK;
    if (area[0] < dminx || area[1] < dminy || area[2] > dmaxx || area[3] > dmaxy ||
        area[2] - area[0] > MAX_SIDE_M || area[3] - area[1] > MAX_SIDE_M) fail("BAD_DESCRIPTION", "area");
    const total = m.tiles && m.tiles.total;
    if (!Number.isInteger(total) || total < 1) fail("BAD_DESCRIPTION", "tile count");
    if (scan) {
      if (scan.tileCount !== total) fail("MISSING_TILES", `${scan.tileCount} of ${total}`);
      for (const k of Object.keys(scan.levels)) if (!(Number(k) in mpp)) fail("UNKNOWN_PART", "tile level");
    }
    return {
      area: area.slice(),
      levels: levels.slice().sort((a, b) => a - b),
      origin: grid.origin.slice(),
      tilePx: 512,
      mpp,
      tiles: total,
      created: typeof m.created === "string" ? m.created.slice(0, 40) : "",
      objects: Boolean(scan && scan.files["objects-bin"]),
      intersections: Boolean(scan && scan.files.intersections),
      roads: Boolean(scan && scan.files.roads),
    };
  }

  // S7: a map type file's maptype.json (parsed) checked against its tar's contents and the package it must belong
  // to (pkg: checkManifest's result for the stored package). Returns {type, label, levels (fine to coarse), origin,
  // tilePx, mpp, tiles}, the same shape as the package's own grid, so the map uses either the same way.
  function checkMapType(doc, scan, pkg) {
    if (!doc || typeof doc !== "object" || Array.isArray(doc) || doc.format !== 1) fail("BAD_DESCRIPTION", "format");
    if (typeof doc.type !== "string" || !Object.prototype.hasOwnProperty.call(MAP_TYPES, doc.type)) {
      fail("BAD_DESCRIPTION", "map type");
    }
    const t = MAP_TYPES[doc.type];
    if (!pkg) fail("PACKAGE_FIRST");
    const p = doc.package;
    if (!p || typeof p !== "object" || p.created !== pkg.created || !finiteList(p.area, 4) ||
        !p.area.every((v, i) => v === pkg.area[i])) fail("OTHER_PACKAGE");
    const grid = doc.grid;
    if (!grid || !finiteList(grid.origin, 2) || grid.origin[0] !== GRID_ORIGIN[0] ||
        grid.origin[1] !== GRID_ORIGIN[1] || grid.tile_px !== 512 || !grid.metres_per_pixel) {
      fail("BAD_DESCRIPTION", "grid");
    }
    const levels = doc.levels;
    if (!Array.isArray(levels) || levels.length !== t.levels.length || !t.levels.every((k, i) => levels[i] === k)) {
      fail("BAD_DESCRIPTION", "levels");
    }
    const mpp = {};
    for (const k of levels) {
      if (grid.metres_per_pixel[String(k)] !== KORT25_MPP * 2 ** k) fail("BAD_DESCRIPTION", "metres per pixel");
      mpp[k] = KORT25_MPP * 2 ** k;
    }
    const total = doc.tiles && doc.tiles.total;
    if (!Number.isInteger(total) || total < 1) fail("BAD_DESCRIPTION", "tile count");
    if (scan) {
      if (scan.tileCount !== total) fail("MISSING_TILES", `${scan.tileCount} of ${total}`);
      if (scan.type !== doc.type) fail("UNKNOWN_PART", "tiles of another map type");
      for (const k of Object.keys(scan.levels)) if (!(Number(k) in mpp)) fail("UNKNOWN_PART", "tile level");
    }
    return {
      type: doc.type, label: t.label, levels: levels.slice().sort((a, b) => a - b), origin: grid.origin.slice(),
      tilePx: 512, mpp, tiles: total,
    };
  }

  // S5: the checksums written last by prep/pack.py (a SHA-256 per 8 MiB piece of the file before them) checked
  // against the hashes the worker computed (lowercase hex, one per piece). doc: the parsed checksums.json or null;
  // covered: scanTar's checksumsAt. True, or a PackageError.
  function checkChecksums(doc, covered, computed) {
    if (doc === null || doc === undefined || covered === null) fail("OLD_PACKAGE");
    if (typeof doc !== "object" || Array.isArray(doc) || doc.format !== 1 || doc.algorithm !== "SHA-256" ||
        doc.piece_bytes !== PIECE_BYTES || doc.covered_bytes !== covered || !Array.isArray(doc.pieces) ||
        doc.pieces.length !== Math.ceil(covered / PIECE_BYTES) ||
        !doc.pieces.every((h) => typeof h === "string" && /^[0-9a-f]{64}$/.test(h))) {
      fail("BAD_DESCRIPTION", "checksums");
    }
    if (computed.length !== doc.pieces.length) fail("DAMAGED", "piece count");
    for (let i = 0; i < computed.length; i++) if (computed[i] !== doc.pieces[i]) fail("DAMAGED", `piece ${i}`);
    return true;
  }

  function hex(buffer) {
    const b = new Uint8Array(buffer);
    let s = "";
    for (let i = 0; i < b.length; i++) s += b[i].toString(16).padStart(2, "0");
    return s;
  }

  // The map's tile grid: coarse to fine, as OpenLayers wants it (zoom 0 = the coarsest level).
  function tileGrid(pkg) {
    const levels = pkg.levels.slice().sort((a, b) => b - a);
    return { origin: pkg.origin, tileSize: pkg.tilePx, levels, resolutions: levels.map((k) => pkg.mpp[k]) };
  }

  // [minx, miny, maxx, maxy] of a tile in EPSG:25832 (the same formula as O-Rens's TileKey.bbox).
  function tileExtent(pkg, level, col, row) {
    const size = pkg.tilePx * pkg.mpp[level];
    const x0 = pkg.origin[0] + col * size;
    const y1 = pkg.origin[1] - row * size;
    return [x0, y1 - size, x0 + size, y1];
  }

  // ETRS89 / UTM 32N. The iPad's GPS gives WGS84; the two differ by under 1 m in Denmark, far below GPS accuracy.
  const UTM32N = "+proj=utm +zone=32 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs +type=crs";

  function toUtm(proj4, lat, lon) {
    if (!isNumber(lat) || !isNumber(lon)) return null;
    return proj4("EPSG:4326", UTM32N, [lon, lat]);
  }

  // Follow mode: the map follows the car until the user moves it by hand, and goes back to following it
  // FOLLOW_BACK_MS after the last touch (product owner, 2026-12-18).
  const FOLLOW_BACK_MS = 2 * 60 * 1000;

  class Follow {
    constructor() {
      this.following = true;
      this.lastTouch = null;
    }
    touched(now) {
      this.following = false;
      this.lastTouch = now;
    }
    resume() {
      this.following = true;
      this.lastTouch = null;
    }
    // True when this call turned following back on.
    tick(now) {
      if (this.following || this.lastTouch === null || now - this.lastTouch < FOLLOW_BACK_MS) return false;
      this.resume();
      return true;
    }
  }

  root.PKG = {
    MIB, GIB, BLOCK, LIMITS, TEXTS, PIECE_BYTES, checkChecksums, hex, FOLLOW_BACK_MS, UTM32N,
    MAP_TYPES, MAIN_TYPE, MAIN_LABEL, checkMapType,
    PackageError, textFor, readHeader, isTilePng, classify, tileKey, scanTar, checkManifest, tileGrid, tileExtent, toUtm,
    Follow,
  };
})(typeof self !== "undefined" ? self : this);
