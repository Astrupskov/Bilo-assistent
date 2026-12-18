"use strict";

// S5: reads the map-object index of a race package (S3: objects/index.json and objects/objects.bin) straight out of
// the stored package file, one cell at a time. A JavaScript copy of prep/src/bilo_observator/objindex.py's reader,
// with the same checks (threat model T1): a fixed little-endian layout, every size and count checked before use.
//
//   header      32 bytes   magic "BILOOBJ1", then u32: cols, rows, parts, vertices, objects, types
//   cell table  8 bytes per cell, row by row from the north-west cell: u32 first part, u32 part count
//   parts       12 bytes each: u32 object number, u8 type, u8 shape, u16 vertex count, u32 first vertex
//   vertices    4 bytes each: u16 x, u16 y in decimetres east and north of the cell's south-west corner (0-6400)

(function (root) {
  const MAGIC = "BILOOBJ1";
  const HEADER = 32, CELL = 8, PART = 12, VERTEX = 4;
  const CELL_M = 640, UNIT_M = 0.1, CELL_UNITS = 6400;
  const MAX_CELLS = 400 * 400;
  const GRID_ORIGIN = [400000, 6420000];
  const MAX_CELL_BYTES = 16 * 1024 * 1024;   // one cell's parts and vertices; far above a town cell (S3: ~100 KB)
  const POINT = 0, LINE = 1, CORNERS = 2;

  function bad(why) {
    const e = new Error(`objects: ${why}`);
    e.code = "BAD_OBJECTS";
    throw e;
  }

  const isCount = (v) => Number.isInteger(v) && v >= 0;

  // index.json (parsed) checked as objindex._read_meta does; binSize: the size of objects.bin in the package.
  function checkMeta(m, binSize) {
    if (!m || typeof m !== "object" || m.format !== 1 || m.crs !== "EPSG:25832") bad("format");
    if (m.cell_m !== CELL_M || m.vertex_unit_m !== UNIT_M) bad("cell size");
    const g = m.grid, c = m.counts, lay = m.layout;
    if (!g || !c || !lay || typeof lay !== "object") bad("fields");
    if (!isCount(g.col0) || !isCount(g.row0) || !(Number.isInteger(g.cols) && g.cols > 0) ||
        !(Number.isInteger(g.rows) && g.rows > 0) || g.cols * g.rows > MAX_CELLS) bad("grid");
    if (!Array.isArray(g.origin) || g.origin[0] !== GRID_ORIGIN[0] || g.origin[1] !== GRID_ORIGIN[1]) bad("origin");
    if (!Array.isArray(m.types) || !m.types.length || m.types.length > 255 ||
        !m.types.every((t) => t && typeof t.name === "string" && t.name.length <= 60)) bad("types");
    if (!isCount(c.objects) || !isCount(c.parts) || !isCount(c.vertices)) bad("counts");
    const nCells = g.cols * g.rows;
    const partsAt = HEADER + nCells * CELL;
    const verticesAt = partsAt + c.parts * PART;
    if (lay.header !== HEADER || lay.cell_table !== HEADER || lay.parts !== partsAt || lay.vertices !== verticesAt) {
      bad("layout");
    }
    const size = verticesAt + c.vertices * VERTEX;
    if (size !== binSize) bad("size");
    return {
      col0: g.col0, row0: g.row0, cols: g.cols, rows: g.rows, cell: CELL_M, origin: GRID_ORIGIN.slice(),
      types: m.types.map((t) => t.name), parts: c.parts, vertices: c.vertices, objects: c.objects,
      partsAt, verticesAt, size,
    };
  }

  // The 32-byte header must match index.json.
  function checkHeader(bytes, meta) {
    if (bytes.length < HEADER) bad("cut");
    for (let i = 0; i < 8; i++) if (bytes[i] !== MAGIC.charCodeAt(i)) bad("magic");
    const dv = new DataView(bytes.buffer, bytes.byteOffset, HEADER);
    const u = (at) => dv.getUint32(at, true);
    if (u(8) !== meta.cols || u(12) !== meta.rows || u(16) !== meta.parts || u(20) !== meta.vertices ||
        u(24) !== meta.objects || u(28) !== meta.types.length) bad("header does not match index.json");
    return true;
  }

  // The cell table as a Uint32Array [first, count, first, count, ...], checked against the part count.
  function readCellTable(bytes, meta) {
    const n = meta.cols * meta.rows;
    if (bytes.length !== n * CELL) bad("cut cell table");
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    const t = new Uint32Array(2 * n);
    for (let k = 0; k < 2 * n; k++) t[k] = dv.getUint32(4 * k, true);
    for (let k = 0; k < n; k++) if (t[2 * k] + t[2 * k + 1] > meta.parts) bad("cell points past the parts");
    return t;
  }

  // South-west corner of cell (i, j) in EPSG:25832.
  function cellSW(meta, i, j) {
    return [GRID_ORIGIN[0] + (meta.col0 + i) * CELL_M, GRID_ORIGIN[1] - (meta.row0 + j + 1) * CELL_M];
  }

  // A cell's parts from its part records and the vertex bytes that start at vertex number vFirst.
  // Returns [{object, type, shape, xy: [[x, y], ...]}].
  function decodeCell(meta, i, j, partBytes, vertBytes, vFirst) {
    const sw = cellSW(meta, i, j);
    const pv = new DataView(partBytes.buffer, partBytes.byteOffset, partBytes.length);
    const vv = new DataView(vertBytes.buffer, vertBytes.byteOffset, vertBytes.length);
    const nVert = vertBytes.length / VERTEX;
    const out = [];
    for (let k = 0; k * PART < partBytes.length; k++) {
      const at = k * PART;
      const object = pv.getUint32(at, true), type = pv.getUint8(at + 4), shape = pv.getUint8(at + 5);
      const n = pv.getUint16(at + 6, true), first = pv.getUint32(at + 8, true);
      if (object >= meta.objects || type >= meta.types.length || shape > CORNERS || n === 0 ||
          (shape === POINT && n !== 1) || (shape === LINE && n < 2)) bad("broken part");
      if (first + n > meta.vertices || first < vFirst || first - vFirst + n > nVert) bad("part points past the vertices");
      const xy = [];
      for (let q = first - vFirst; q < first - vFirst + n; q++) {
        const x = vv.getUint16(q * VERTEX, true), y = vv.getUint16(q * VERTEX + 2, true);
        if (x > CELL_UNITS || y > CELL_UNITS) bad("vertex outside its cell");
        xy.push([sw[0] + x * UNIT_M, sw[1] + y * UNIT_M]);
      }
      out.push({ object, type, shape, xy });
    }
    return out;
  }

  // The vertex range [first, end) a cell's parts use, read from its part records.
  function vertexRange(partBytes, meta) {
    const pv = new DataView(partBytes.buffer, partBytes.byteOffset, partBytes.length);
    let lo = Infinity, hi = 0;
    for (let at = 0; at < partBytes.length; at += PART) {
      const n = pv.getUint16(at + 6, true), first = pv.getUint32(at + 8, true);
      if (first + n > meta.vertices) bad("part points past the vertices");
      lo = Math.min(lo, first);
      hi = Math.max(hi, first + n);
    }
    return lo === Infinity ? [0, 0] : [lo, hi];
  }

  // The reader over the stored package. readAt(offset, length) -> Promise<Uint8Array> (absolute in the package
  // file); binAt/binSize: where objects.bin sits in it. Cells are read on demand and kept (a small cache).
  class ObjectReader {
    constructor(meta, readAt, binAt) {
      this.meta = meta;
      this.readAt = readAt;
      this.binAt = binAt;
      this.table = null;
      this.cache = new Map();
      this.maxCached = 120;
    }

    static async open(indexJson, readAt, binAt, binSize) {
      let m;
      try {
        m = JSON.parse(indexJson);
      } catch (err) {
        bad("index.json is not JSON");
      }
      const meta = checkMeta(m, binSize);
      const r = new ObjectReader(meta, readAt, binAt);
      checkHeader(await readAt(binAt, HEADER), meta);
      r.table = readCellTable(await readAt(binAt + HEADER, meta.cols * meta.rows * CELL), meta);
      return r;
    }

    grid() {
      const m = this.meta;
      return { origin: m.origin, cell: m.cell, col0: m.col0, row0: m.row0, cols: m.cols, rows: m.rows };
    }

    // Sync: the cell's parts if read, else undefined.
    cached(i, j) {
      return this.cache.get(j * this.meta.cols + i);
    }

    async load(i, j) {
      const m = this.meta;
      if (i < 0 || j < 0 || i >= m.cols || j >= m.rows) return [];
      const key = j * m.cols + i;
      if (this.cache.has(key)) return this.cache.get(key);
      const first = this.table[2 * key], count = this.table[2 * key + 1];
      let parts = [];
      if (count) {
        if (count * PART > MAX_CELL_BYTES) bad("cell too big");
        const partBytes = await this.readAt(this.binAt + m.partsAt + first * PART, count * PART);
        if (partBytes.length !== count * PART) bad("cut parts");
        const [lo, hi] = vertexRange(partBytes, m);
        if ((hi - lo) * VERTEX > MAX_CELL_BYTES) bad("cell too big");
        const vertBytes = await this.readAt(this.binAt + m.verticesAt + lo * VERTEX, (hi - lo) * VERTEX);
        if (vertBytes.length !== (hi - lo) * VERTEX) bad("cut vertices");
        parts = decodeCell(m, i, j, partBytes, vertBytes, lo);
      }
      if (this.cache.size >= this.maxCached) this.cache.delete(this.cache.keys().next().value);
      this.cache.set(key, parts);
      return parts;
    }
  }

  root.OBJREADER = { MAGIC, HEADER, CELL, PART, VERTEX, CELL_M, checkMeta, checkHeader, readCellTable, decodeCell,
    vertexRange, cellSW, ObjectReader };
})(typeof self !== "undefined" ? self : this);
