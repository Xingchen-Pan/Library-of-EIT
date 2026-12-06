// Extract door/window INSERT instances with world transforms and leaf widths
// from a DWG, for cutting wall openings and placing door leaves.
// Usage: node tools/cad/extract_doors.mjs <file.dwg> <out.json>
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { LibreDwg, Dwg_File_Type } from "@mlightcad/libredwg-web";

const lib = await LibreDwg.create(resolve("node_modules/@mlightcad/libredwg-web/wasm/"));
const bytes = readFileSync(process.argv[2]);
const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
const ptr = lib.dwg_read_data(buf, Dwg_File_Type.DWG);
const db = lib.convert(ptr);
lib.dwg_free(ptr);
const blockMap = new Map(db.tables.BLOCK_RECORD.entries.map((b) => [b.name, b]));

function matMul(a, b) {
  const r = new Array(16).fill(0);
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 4; j++)
      for (let k = 0; k < 4; k++) r[i * 4 + j] += a[i * 4 + k] * b[k * 4 + j];
  return r;
}
const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
function apply(m, x, y, z = 0) {
  return { x: m[0] * x + m[1] * y + m[2] * z + m[3], y: m[4] * x + m[5] * y + m[6] * z + m[7] };
}
function insertMatrix(e, base) {
  const p = e.insertionPoint ?? { x: 0, y: 0, z: 0 };
  const b = base ?? { x: 0, y: 0, z: 0 };
  const sx = e.xScale ?? 1,
    sy = e.yScale ?? 1;
  const a = e.rotation ?? 0,
    c = Math.cos(a),
    sn = Math.sin(a);
  return [
    c * sx,
    -sn * sy,
    0,
    p.x - (c * sx * b.x - sn * sy * b.y),
    sn * sx,
    c * sy,
    0,
    p.y - (sn * sx * b.x + c * sy * b.y),
    0,
    0,
    1,
    0,
    0,
    0,
    0,
    1,
  ];
}

// local bbox of a block's own geometry (one level, no nested inserts) to size the leaf
function blockLocalBox(blk) {
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  const add = (p) => {
    if (!p) return;
    x0 = Math.min(x0, p.x);
    x1 = Math.max(x1, p.x);
    y0 = Math.min(y0, p.y);
    y1 = Math.max(y1, p.y);
  };
  for (const e of blk.entities ?? []) {
    if (e.type === "LINE") {
      add(e.startPoint);
      add(e.endPoint);
    } else if (e.type === "LWPOLYLINE") for (const v of e.vertices ?? []) add(v);
    else if (e.type === "ARC") {
      add(e.center);
      add({ x: e.center.x + e.radius, y: e.center.y });
      add({ x: e.center.x - e.radius, y: e.center.y });
      add({ x: e.center.x, y: e.center.y + e.radius });
      add({ x: e.center.x, y: e.center.y - e.radius });
    } else if (e.type === "CIRCLE") {
      add({ x: e.center.x + e.radius, y: e.center.y });
      add({ x: e.center.x - e.radius, y: e.center.y });
      add({ x: e.center.x, y: e.center.y + e.radius });
      add({ x: e.center.x, y: e.center.y - e.radius });
    } else if (e.type === "ELLIPSE") add(e.center);
  }
  if (!Number.isFinite(x0)) return null;
  return { x0, y0, x1, y1, w: x1 - x0, h: y1 - y0 };
}

const doorRe = /门套门单扇|门套门对开|门套门子母|\$DorLib2D\$|\$DORLIB2D\$|M_单开门|M_双开门/;
const windowRe = /\$WINLIB2D\$|WINDOW/;
const doors = [];
const windows = [];
const inPlan = (p) => p.x > 5000 && p.x < 85000 && p.y > 10000 && p.y < 92000;

function walk(entities, m, depth = 0) {
  if (depth > 8) return;
  for (const e of entities) {
    if (e.type !== "INSERT") continue;
    const blk = blockMap.get(e.name);
    if (!blk) continue;
    const m2 = matMul(m, insertMatrix(e, blk.basePoint));
    const isDoor = doorRe.test(e.name);
    const isWin = windowRe.test(e.name);
    if (isDoor || isWin) {
      const box = blockLocalBox(blk);
      const origin = apply(m2, 0, 0);
      if (inPlan(origin) && box) {
        // leaf width along the block local X, scaled by the insert X scale
        const sx = Math.hypot(m2[0], m2[4]);
        const width = box.w * sx;
        const rotDeg = (Math.atan2(m2[4], m2[0]) * 180) / Math.PI;
        const center = apply(m2, (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2);
        const item = {
          block: e.name.split("$0$").pop(),
          x: origin.x,
          y: origin.y,
          cx: center.x,
          cy: center.y,
          width,
          rotDeg,
          localW: box.w,
          localH: box.h,
        };
        if (isDoor && width > 500 && width < 4000) doors.push(item);
        else if (isWin) windows.push(item);
      }
    }
    walk(blk.entities ?? [], m2, depth + 1);
  }
}
walk(
  db.entities.filter((e) => !e.isInPaperSpace),
  I,
);

// dedupe doors within 150mm
const uniq = [];
for (const d of doors) {
  if (
    uniq.some(
      (u) => Math.hypot(u.cx - d.cx, u.cy - d.cy) < 150 && Math.abs(u.width - d.width) < 200,
    )
  )
    continue;
  uniq.push(d);
}
writeFileSync(process.argv[3], JSON.stringify({ doors: uniq, windows }, null, 1));
console.log("doors", doors.length, "unique", uniq.length, "windows", windows.length);
