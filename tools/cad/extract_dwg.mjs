// Expand a DWG model space (including nested block references) into world-space
// linework and text for the floor-asset pipeline. See ./README.md for the
// one-off setup and commands.
import { readFileSync, writeFileSync } from "node:fs";
import { basename, resolve } from "node:path";
import { LibreDwg, Dwg_File_Type } from "@mlightcad/libredwg-web";

const wasmDir = resolve("node_modules/@mlightcad/libredwg-web/wasm/");
const lib = await LibreDwg.create(wasmDir);

function matMul(a, b) {
  const r = new Array(16).fill(0);
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 4; j++)
      for (let k = 0; k < 4; k++) r[i * 4 + j] += a[i * 4 + k] * b[k * 4 + j];
  return r;
}
const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
function apply(m, x, y, z = 0) {
  return {
    x: m[0] * x + m[1] * y + m[2] * z + m[3],
    y: m[4] * x + m[5] * y + m[6] * z + m[7],
    z: m[8] * x + m[9] * y + m[10] * z + m[11],
  };
}
function insertMatrixWithBlockBase(e, base) {
  const p = e.insertionPoint ?? { x: 0, y: 0, z: 0 };
  const b = base ?? { x: 0, y: 0, z: 0 };
  const s = [e.xScale ?? 1, e.yScale ?? 1, e.zScale ?? 1];
  const a = e.rotation ?? 0;
  const c = Math.cos(a),
    sn = Math.sin(a);
  // T * R * S * T(-base)
  return [
    c * s[0],
    -sn * s[1],
    0,
    p.x - (c * s[0] * b.x - sn * s[1] * b.y),
    sn * s[0],
    c * s[1],
    0,
    p.y - (sn * s[0] * b.x + c * s[1] * b.y),
    0,
    0,
    s[2],
    (p.z ?? 0) - s[2] * (b.z ?? 0),
    0,
    0,
    0,
    1,
  ];
}

const file = process.argv[2];
const outFile = process.argv[3] ?? "cad/probe.json";
const bytes = readFileSync(file);
const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
const ptr = lib.dwg_read_data(buf, Dwg_File_Type.DWG);
if (!ptr) {
  console.error("FAILED TO OPEN", file);
  process.exit(1);
}
const db = lib.convert(ptr);
lib.dwg_free(ptr);

const blockArr = db.tables.BLOCK_RECORD.entries;
const blockMap = new Map(blockArr.map((b) => [b.name, b]));
const h = db.header;

const layers = new Map();
const blocksUsed = new Map();
const texts = [];
const worldEntities = [];
const entityTypeCounts = {};

function recordEntity(e, m, layerOverride) {
  const layer = layerOverride ?? e.layer;
  if (!layers.has(layer))
    layers.set(layer, {
      name: layer,
      count: 0,
      types: {},
      bbox: [Infinity, Infinity, -Infinity, -Infinity],
    });
  const L = layers.get(layer);
  L.count++;
  L.types[e.type] = (L.types[e.type] ?? 0) + 1;
  entityTypeCounts[e.type] = (entityTypeCounts[e.type] ?? 0) + 1;
  const bb = L.bbox;
  const add = (p) => {
    if (Number.isFinite(p.x) && Number.isFinite(p.y)) {
      bb[0] = Math.min(bb[0], p.x);
      bb[1] = Math.min(bb[1], p.y);
      bb[2] = Math.max(bb[2], p.x);
      bb[3] = Math.max(bb[3], p.y);
    }
  };

  if (e.type === "LINE") {
    const a = apply(m, e.startPoint.x, e.startPoint.y, e.startPoint.z ?? 0);
    const b = apply(m, e.endPoint.x, e.endPoint.y, e.endPoint.z ?? 0);
    worldEntities.push({ type: "LINE", layer, a, b });
    add(a);
    add(b);
  } else if (e.type === "LWPOLYLINE") {
    const verts = (e.vertices ?? []).map((v) => apply(m, v.x, v.y, e.elevation ?? 0));
    worldEntities.push({
      type: "LWPOLYLINE",
      layer,
      closed: !!(e.flag & 1),
      verts,
      bulges: (e.vertices ?? []).map((v) => v.bulge ?? 0),
    });
    for (const p of verts) add(p);
  } else if (e.type === "POLYLINE2D" || e.type === "POLYLINE3D") {
    const verts = (e.vertices ?? []).map((v) => apply(m, v.x, v.y, v.z ?? e.elevation ?? 0));
    worldEntities.push({ type: e.type, layer, closed: !!(e.flag & 1), verts });
    for (const p of verts) add(p);
  } else if (e.type === "ARC") {
    const c = apply(m, e.center.x, e.center.y, e.center.z ?? 0);
    worldEntities.push({
      type: "ARC",
      layer,
      center: c,
      radius: e.radius,
      startAngle: e.startAngle,
      endAngle: e.endAngle,
    });
    add(c);
  } else if (e.type === "CIRCLE") {
    const c = apply(m, e.center.x, e.center.y, e.center.z ?? 0);
    worldEntities.push({ type: "CIRCLE", layer, center: c, radius: e.radius });
    add(c);
  } else if (e.type === "TEXT" || e.type === "MTEXT") {
    const p0 = e.startPoint ?? e.insertionPoint ?? { x: 0, y: 0, z: 0 };
    const p = apply(m, p0.x, p0.y, p0.z ?? 0);
    add(p);
    texts.push({
      text: String(e.text ?? ""),
      x: p.x,
      y: p.y,
      z: p.z,
      layer,
      height: e.textHeight,
      rotation: e.rotation,
      type: e.type,
    });
  } else if (e.type === "HATCH") {
    for (const path of e.boundaryPaths ?? []) {
      if (path.vertices) {
        const verts = path.vertices.map((v) => apply(m, v.x, v.y, 0));
        worldEntities.push({ type: "HATCH_POLY", layer, closed: !!path.isClosed, verts });
        for (const p of verts) add(p);
      } else if (path.edges) {
        for (const ed of path.edges) {
          if (ed.type === 1) {
            const a = apply(m, ed.start.x, ed.start.y, 0);
            const b = apply(m, ed.end.x, ed.end.y, 0);
            worldEntities.push({ type: "LINE", layer, a, b });
            add(a);
            add(b);
          } else if (ed.type === 2) {
            const c = apply(m, ed.center.x, ed.center.y, 0);
            worldEntities.push({
              type: "ARC",
              layer,
              center: c,
              radius: ed.radius,
              startAngle: ed.startAngle,
              endAngle: ed.endAngle,
            });
            add(c);
          }
        }
      }
    }
    for (const s of e.seedPoints ?? []) add(apply(m, s.x, s.y, 0));
  } else if (e.type === "SOLID" || e.type === "TRACE") {
    const pts = [e.point1, e.point2, e.point3, e.point4]
      .filter(Boolean)
      .map((p) => apply(m, p.x, p.y, p.z ?? 0));
    worldEntities.push({ type: e.type, layer, pts });
    for (const p of pts) add(p);
  } else if (e.type === "ELLIPSE") {
    const c = apply(m, e.center.x, e.center.y, e.center.z ?? 0);
    add(c);
    worldEntities.push({
      type: "ELLIPSE",
      layer,
      center: c,
      major: e.majorAxisEndPoint,
      radius: e.minorAxisLength,
    });
  } else if (e.type === "POINT") {
    const p = apply(m, e.point?.x ?? 0, e.point?.y ?? 0, e.point?.z ?? 0);
    add(p);
  }
}

function visit(entities, m, depth = 0) {
  if (depth > 10) return;
  for (const e of entities) {
    if (e.type === "INSERT") {
      blocksUsed.set(e.name, (blocksUsed.get(e.name) ?? 0) + 1);
      const blk = blockMap.get(e.name);
      if (!blk) continue;
      const rows = Math.max(1, e.rowCount ?? 1),
        cols = Math.max(1, e.columnCount ?? 1);
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const arrOffset = { x: c * (e.columnSpacing ?? 0), y: r * (e.rowSpacing ?? 0) };
          const shift = [1, 0, 0, arrOffset.x, 0, 1, 0, arrOffset.y, 0, 0, 1, 0, 0, 0, 0, 1];
          const local = insertMatrixWithBlockBase(e, blk.basePoint);
          const m2 = matMul(m, matMul(local, shift));
          visit(blk.entities ?? [], m2, depth + 1);
        }
      }
      // ignore attached attrs for now (handled as separate ATTRIB type if present)
      for (const a of e.attribs ?? []) {
        const p0 = a.startPoint ?? a.insertionPoint ?? { x: 0, y: 0, z: 0 };
        const p = apply(m, p0.x, p0.y, p0.z ?? 0);
        texts.push({
          text: String(a.text ?? ""),
          x: p.x,
          y: p.y,
          z: p.z,
          layer: a.layer,
          height: a.textHeight,
          rotation: a.rotation,
          type: "ATTRIB",
        });
      }
    } else {
      recordEntity(e, m);
    }
  }
}

visit(
  db.entities.filter((e) => !e.isInPaperSpace),
  I,
);

// layer bboxes
const layerReport = [...layers.values()]
  .map((l) => ({
    ...l,
    bbox: l.bbox.map((v) => (Number.isFinite(v) ? Math.round(v * 10) / 10 : v)),
  }))
  .sort((a, b) => a.name.localeCompare(b.name, "zh"));

const textsSorted = texts
  .filter(
    (t) =>
      t.text?.trim() &&
      !/图框|标题|会签|审核|校对|设计|制图|比例|日期|图纸|项目|建设单位|西南|东南|西北|东北/.test(
        t.text,
      ),
  )
  .sort((a, b) => a.y - b.y || a.x - b.x);

const result = {
  file: basename(file),
  header: {
    ACADVER: h.ACADVER,
    INSUNITS: h.INSUNITS,
    MEASUREMENT: h.MEASUREMENT,
    EXTMIN: h.EXTMIN,
    EXTMAX: h.EXTMAX,
    DIMSCALE: h.DIMSCALE,
  },
  entityTypeCounts,
  blockCount: blockArr.length,
  usedBlocks: [...blocksUsed.entries()]
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count),
  layers: layerReport,
  texts: textsSorted,
  worldEntities,
};
writeFileSync(outFile, JSON.stringify(result));
console.log(
  "wrote",
  outFile,
  "texts",
  texts.length,
  "entities",
  worldEntities.length,
  "layers",
  layers.size,
);
