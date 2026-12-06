// Derive the committed floor geometry from the DWG probe files written by
// extract_dwg.mjs: wall segments, shelf rows, entrances/connectors, room labels
// and calibration control points. See ./README.md for the one-off commands.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

const OUT = "assets/models/eit-library/cad-v1/floor-data.json";
const floors = [
  {
    id: "2F",
    file: "cad/probe-2F.json",
    dwg: "I-10-02-二层平面布置、索引图(1).dwg",
    name: "二层",
    elevation: 5.4,
  },
  {
    id: "3F",
    file: "cad/probe-3F.json",
    dwg: "I-10-03-三层平面布置、索引图(1).dwg",
    name: "三层",
    elevation: 9.6,
  },
  {
    id: "5F",
    file: "cad/probe-5F.json",
    dwg: "I-10-05-五层平面布置、索引图(1).dwg",
    name: "五层",
    elevation: 18.0,
  },
];
const MODEL_VERSION = "eit-cad-v1";
const MM = 0.001;

const round = (v, n = 1) => Math.round(v / n) * n;
const suffix = (layer) => layer.split("$0$").pop();

// Return the parts of segment s0->s1 that lie OUTSIDE the axis-aligned rect
// [x0,y0,x1,y1] (Liang-Barsky). Used to cut door openings out of wall lines.
function clipOutsideRect(s0, s1, x0, y0, x1, y1) {
  const dx = s1[0] - s0[0];
  const dy = s1[1] - s0[1];
  const p = [-dx, dx, -dy, dy];
  const q = [s0[0] - x0, x1 - s0[0], s0[1] - y0, y1 - s0[1]];
  let u1 = 0;
  let u2 = 1;
  for (let k = 0; k < 4; k++) {
    if (p[k] === 0) {
      if (q[k] < 0) return [[s0, s1]];
    } else {
      const t = q[k] / p[k];
      if (p[k] < 0) {
        if (t > u2) return [[s0, s1]];
        if (t > u1) u1 = t;
      } else {
        if (t < u1) return [[s0, s1]];
        if (t < u2) u2 = t;
      }
    }
  }
  if (u1 > u2) return [[s0, s1]];
  const lerp = (t) => [s0[0] + t * dx, s0[1] + t * dy];
  const out = [];
  if (u1 > 1e-9) out.push([s0, lerp(u1)]);
  if (u2 < 1 - 1e-9) out.push([lerp(u2), s1]);
  return out;
}

function layerBBox(entities, predicate) {
  let minX = Infinity,
    minY = Infinity,
    maxX = -Infinity,
    maxY = -Infinity;
  const add = (p) => {
    if (!p || !Number.isFinite(p.x) || !Number.isFinite(p.y)) return;
    minX = Math.min(minX, p.x);
    maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y);
    maxY = Math.max(maxY, p.y);
  };
  for (const e of entities) {
    if (!predicate(e)) continue;
    if (e.type === "LINE") {
      add(e.a);
      add(e.b);
    } else if (e.verts) for (const v of e.verts) add(v);
    else if (e.center) add(e.center);
  }
  return [minX, minY, maxX, maxY];
}

function convexHull(points) {
  const pts = points.map((p) => [p.x, p.y]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (pts.length < 3) return pts;
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower = [];
  for (const p of pts) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0)
      lower.pop();
    lower.push(p);
  }
  const upper = [];
  for (let i = pts.length - 1; i >= 0; i--) {
    const p = pts[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0)
      upper.pop();
    upper.push(p);
  }
  lower.pop();
  upper.pop();
  return [...lower, ...upper];
}

function bulgePoints(p1, p2, bulge, maxChord = 300) {
  if (!bulge) return [p1, p2];
  const dx = p2.x - p1.x,
    dy = p2.y - p1.y;
  const L = Math.hypot(dx, dy);
  if (L < 1e-6) return [p1, p2];
  const theta = 4 * Math.atan(bulge);
  const ux = dx / L,
    uy = dy / L;
  const offset = (L * (1 - bulge * bulge)) / (4 * bulge);
  const cx = (p1.x + p2.x) / 2 - uy * offset;
  const cy = (p1.y + p2.y) / 2 + ux * offset;
  const r = Math.hypot(p1.x - cx, p1.y - cy);
  const a0 = Math.atan2(p1.y - cy, p1.x - cx);
  const sweep = theta;
  const steps = Math.max(2, Math.min(96, Math.ceil((Math.abs(sweep) * r) / maxChord)));
  const out = [];
  for (let i = 1; i <= steps; i++) {
    const a = a0 + (sweep * i) / steps;
    out.push({ x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) });
  }
  return out;
}

function entitySegments(e) {
  const segs = [];
  if (e.type === "LINE") {
    segs.push([e.a, e.b]);
  } else if (e.type === "LWPOLYLINE") {
    const vs = e.verts;
    const bulges = e.bulges ?? [];
    for (let i = 0; i < vs.length - 1; i++) {
      const pts = bulgePoints(vs[i], vs[i + 1], bulges[i] ?? 0);
      for (let j = 0; j < pts.length - 1; j++) segs.push([pts[j], pts[j + 1]]);
    }
    if (e.closed && vs.length > 2) {
      const pts = bulgePoints(vs[vs.length - 1], vs[0], bulges[vs.length - 1] ?? 0);
      for (let j = 0; j < pts.length - 1; j++) segs.push([pts[j], pts[j + 1]]);
    }
  } else if (e.type === "POLYLINE2D" || e.type === "POLYLINE3D") {
    const vs = e.verts;
    for (let i = 0; i < vs.length - 1; i++) segs.push([vs[i], vs[i + 1]]);
    if (e.closed && vs.length > 2) segs.push([vs[vs.length - 1], vs[0]]);
  } else if (e.type === "ARC") {
    let a0 = e.startAngle,
      a1 = e.endAngle;
    while (a1 <= a0) a1 += Math.PI * 2;
    const steps = Math.max(2, Math.min(96, Math.ceil(((a1 - a0) * e.radius) / 300)));
    let prev = { x: e.center.x + e.radius * Math.cos(a0), y: e.center.y + e.radius * Math.sin(a0) };
    for (let i = 1; i <= steps; i++) {
      const a = a0 + ((a1 - a0) * i) / steps;
      const p = { x: e.center.x + e.radius * Math.cos(a), y: e.center.y + e.radius * Math.sin(a) };
      segs.push([prev, p]);
      prev = p;
    }
  }
  return segs;
}

const WALL_RULES = [
  { match: (s) => s === "A—墙体", kind: "structural", thickness: 0.24, height: 2.8 },
  { match: (s) => s === "A-外包", kind: "facade", thickness: 0.16, height: 2.8 },
  { match: (s) => s === "I—隔墙—砖墙", kind: "partition", thickness: 0.12, height: 2.8 },
  { match: (s) => s === "I—隔墙—石膏板墙（到顶）", kind: "partition", thickness: 0.1, height: 2.8 },
  { match: (s) => s === "I—隔墙—玻璃（到顶）", kind: "glass", thickness: 0.05, height: 2.8 },
  { match: (s) => s === "I—隔墙—活动隔断", kind: "partition", thickness: 0.08, height: 2.8 },
  {
    match: (s) => s === "I—隔墙—石膏板墙（不到顶）",
    kind: "partition",
    thickness: 0.1,
    height: 1.2,
  },
  { match: (s) => s === "I—隔墙—玻璃（不到顶）", kind: "glass", thickness: 0.05, height: 1.2 },
  {
    match: (s) => s === "I—平面—卫生间隔断（到顶）",
    kind: "partition",
    thickness: 0.05,
    height: 2.0,
  },
  {
    match: (s) => s === "I—平面—卫生间隔断（不到顶）",
    kind: "partition",
    thickness: 0.05,
    height: 1.4,
  },
];

const roomNameLayers = new Set([
  "A-房间名称-初步",
  "I—平面—文字 @ 150",
  "I—平面—文字 @ 100",
  "I—平面—文字 @ 200",
  "I—平面—文字 @ 75",
]);
const areaArea = /^(\d+(?:\.\d+)?)\s*㎡$/;

const out = {
  asset: {
    model_version: MODEL_VERSION,
    building_id: "eit-library",
    created: "2026-12-04",
    source: {
      kind: "cad-dwg",
      units: "mm",
      note: "由 cad/ 目录中的 DWG 平面布置图提取；比例 1:1，INSUNITS=4(mm)。",
    },
  },
  floors: [],
};

for (const floor of floors) {
  const data = JSON.parse(readFileSync(floor.file, "utf8"));
  const all = data.worldEntities;
  const wallBBox = layerBBox(all, (e) => e.layer.includes("$0$") && suffix(e.layer) === "A—墙体");
  const pad = 1500;
  const bounds = [wallBBox[0] - pad, wallBBox[1] - pad, wallBBox[2] + pad, wallBBox[3] + pad];
  const inside = (p) =>
    p && p.x > bounds[0] && p.x < bounds[2] && p.y > bounds[1] && p.y < bounds[3];

  // walls
  const wallGroups = new Map();
  const seenSeg = new Set();
  let segCount = 0;
  for (const e of all) {
    const s = suffix(e.layer);
    const rule = WALL_RULES.find((r) => r.match(s));
    if (!rule) continue;
    if (!wallGroups.has(rule.kind))
      wallGroups.set(rule.kind, {
        kind: rule.kind,
        thickness_m: rule.thickness,
        height_m: rule.height,
        segments: [],
      });
    const group = wallGroups.get(rule.kind);
    for (const seg of entitySegments(e)) {
      const [a, b] = seg;
      if (!inside(a) || !inside(b)) continue;
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      if (len < 10) continue;
      const key = [
        Math.round(a.x / 2),
        Math.round(a.y / 2),
        Math.round(b.x / 2),
        Math.round(b.y / 2),
      ].join(",");
      const key2 = [
        Math.round(b.x / 2),
        Math.round(b.y / 2),
        Math.round(a.x / 2),
        Math.round(a.y / 2),
      ].join(",");
      if (seenSeg.has(key) || seenSeg.has(key2)) continue;
      seenSeg.add(key);
      group.segments.push([
        [round(a.x), round(a.y)],
        [round(b.x), round(b.y)],
      ]);
      segCount++;
    }
  }
  const walls = [...wallGroups.values()];

  // slab outline: convex hull of structural/facade wall points (entity points, not segment endpoints only)
  const hullPoints = [];
  for (const e of all) {
    const s = suffix(e.layer);
    if (s !== "A—墙体" && s !== "A-外包") continue;
    if (e.type === "LINE") {
      if (inside(e.a)) hullPoints.push(e.a);
      if (inside(e.b)) hullPoints.push(e.b);
    } else if (e.verts)
      for (const v of e.verts)
        if (inside(v)) hullPoints.push(v);
        else if (e.center && inside(e.center)) hullPoints.push(e.center);
  }
  const hull = convexHull(hullPoints).map((p) => [
    Math.round(p[0] * 10) / 10,
    Math.round(p[1] * 10) / 10,
  ]);
  let slabMinX = Infinity,
    slabMinY = Infinity,
    slabMaxX = -Infinity,
    slabMaxY = -Infinity;
  for (const [x, y] of hull) {
    slabMinX = Math.min(slabMinX, x);
    slabMaxX = Math.max(slabMaxX, x);
    slabMinY = Math.min(slabMinY, y);
    slabMaxY = Math.max(slabMaxY, y);
  }
  const origin = [Math.round((slabMinX + slabMaxX) / 2), Math.round((slabMinY + slabMaxY) / 2)];

  // shelves: plan rectangles 1000 x 450
  const shelfRects = [];
  for (const e of all) {
    if (e.type !== "LWPOLYLINE" && e.type !== "HATCH_POLY") continue;
    const vs = e.verts;
    if (!vs || vs.length > 8 || !vs.every(inside)) continue;
    let minX = Infinity,
      minY = Infinity,
      maxX = -Infinity,
      maxY = -Infinity;
    for (const v of vs) {
      minX = Math.min(minX, v.x);
      maxX = Math.max(maxX, v.x);
      minY = Math.min(minY, v.y);
      maxY = Math.max(maxY, v.y);
    }
    const w = maxX - minX,
      h = maxY - minY;
    const long = Math.max(w, h),
      short = Math.min(w, h);
    if (long < 950 || long > 1060 || short < 400 || short > 500) continue;
    shelfRects.push({ cx: (minX + maxX) / 2, cy: (minY + maxY) / 2, horizontal: w > h });
  }
  const uniq = [];
  for (const r of shelfRects) {
    if (
      uniq.some(
        (u) =>
          Math.abs(u.cx - r.cx) < 25 && Math.abs(u.cy - r.cy) < 25 && u.horizontal === r.horizontal,
      )
    )
      continue;
    uniq.push(r);
  }
  function groupRuns(rects, along, cross, orientation) {
    const lines = new Map();
    for (const r of rects) {
      const key = Math.round(r[cross] / 10);
      if (!lines.has(key)) lines.set(key, []);
      lines.get(key).push(r);
    }
    const runs = [];
    for (const arr of lines.values()) {
      arr.sort((a, b) => a[along] - b[along]);
      let run = [arr[0]];
      for (let i = 1; i < arr.length; i++) {
        if (Math.abs(arr[i][along] - arr[i - 1][along] - 1000) <= 60) run.push(arr[i]);
        else {
          runs.push(run);
          run = [arr[i]];
        }
      }
      runs.push(run);
    }
    return runs.map((run) => {
      const along0 = run[0][along],
        along1 = run[run.length - 1][along];
      const center =
        orientation === "H"
          ? { x: (along0 + along1) / 2, y: run[0].cy }
          : { x: run[0].cx, y: (along0 + along1) / 2 };
      return { orientation, bays: run.length, center, length_m: run.length * 1.0, depth_m: 0.45 };
    });
  }
  const ranges = [
    ...groupRuns(
      uniq.filter((r) => r.horizontal),
      "cx",
      "cy",
      "H",
    ),
    ...groupRuns(
      uniq.filter((r) => !r.horizontal),
      "cy",
      "cx",
      "V",
    ),
  ];
  ranges.sort((a, b) => a.center.y - b.center.y || a.center.x - b.center.x);
  const prefix = floor.id === "2F" ? "A" : floor.id === "3F" ? "B" : "C";
  // plan +y points south, so small y is the north side of the building
  const northLimit = bounds[1] + (bounds[3] - bounds[1]) / 3;
  const southLimit = bounds[1] + ((bounds[3] - bounds[1]) * 2) / 3;
  const shelves = ranges.map((r, i) => {
    const id = `${floor.id}-${prefix}${String(i + 1).padStart(2, "0")}`;
    const zone =
      r.center.y < northLimit
        ? "北侧书架区"
        : r.center.y > southLimit
          ? "南侧书架区"
          : "中部书架区";
    return {
      shelf_id: id,
      section: `${zone} · 双面书架`,
      plan: [round(r.center.x), round(r.center.y)],
      rotation_deg: r.orientation === "H" ? 0 : 90,
      length_m: r.length_m,
      depth_m: r.depth_m,
      bays: r.bays,
    };
  });

  // areas
  const texts = data.texts.filter((t) => inside(t) && t.text && !t.text.startsWith("[object"));
  const names = texts.filter(
    (t) =>
      roomNameLayers.has(suffix(t.layer)) &&
      /[\u4e00-\u9fa5]/.test(t.text) &&
      t.text.trim().length >= 2 &&
      t.text.trim().length <= 24,
  );
  const areaTexts = texts.filter((t) => areaArea.test(t.text.trim()));
  const areas = [];
  const seenName = new Set();
  const skipName =
    /^\d+人$|空调|新风|排烟|排风|强电|弱电|风机|集风|正压|前室|回风|水$|电$|^WC$|^[A-Za-z]+\d+$|^1%$|㎡|消防电梯|客梯|货梯|挂钩|纸盒|皂液|烘手|饮水|置物|电源|按钮|喷淋|烟感|广播|监控|插座|开关|给排水/;
  for (const t of names) {
    const txt = t.text.trim();
    if (skipName.test(txt)) continue;
    if (seenName.has(txt)) continue;
    let best = null,
      bestD = 1600;
    for (const a of areaTexts) {
      const d = Math.hypot(a.x - t.x, a.y - t.y);
      if (d < bestD) {
        bestD = d;
        best = a;
      }
    }
    seenName.add(txt);
    areas.push({
      name: txt,
      plan: [round(t.x), round(t.y)],
      area_m2: best ? Number(areaArea.exec(best.text.trim())[1]) : undefined,
    });
  }
  areas.sort((a, b) => a.plan[1] - b.plan[1] || a.plan[0] - b.plan[0]);

  // entrances: 2F has the building's main entrance; upper floors enter from
  // the east/west elevator lobbies (电梯厅), which are the only public access
  // points drawn on those sheets.
  const entrances = [];
  if (floor.id === "2F") {
    entrances.push({
      entrance_id: "2F-ENTRANCE-01",
      kind: "main-entrance",
      plan: [43200, 16475],
      width_m: 10.7,
      rotation_deg: 0,
    });
  } else {
    const lobbies = areas.filter((area) => area.name === "电梯厅").slice(0, 2);
    for (const [index, lobby] of lobbies.entries()) {
      entrances.push({
        entrance_id: `${floor.id}-ENTRY-0${index + 1}`,
        kind: "floor-entry",
        plan: lobby.plan,
        width_m: 3.0,
        rotation_deg: 0,
      });
    }
  }

  // connectors from texts DT/LT/fire elevator/freight elevator
  const connectorTexts = texts.filter((t) => {
    const txt = t.text.trim();
    return (
      /^DT\d+$/.test(txt) ||
      /^LT\d+$/.test(txt) ||
      txt === "消防电梯" ||
      txt === "客梯兼货梯" ||
      txt === "无障碍消防电梯"
    );
  });
  const connectors = [];
  const usedIds = new Map();
  const seenConnector = [];
  for (const t of connectorTexts) {
    const txt = t.text.trim();
    if (
      seenConnector.some(
        (c) => c.label === txt && Math.hypot(c.plan[0] - t.x, c.plan[1] - t.y) < 600,
      )
    )
      continue;
    let kind = "elevator",
      label = txt;
    if (/^LT\d+$/.test(txt)) kind = "stair";
    else if (txt === "消防电梯" || txt === "无障碍消防电梯") kind = "fire-elevator";
    else if (txt === "客梯兼货梯") kind = "freight-elevator";
    const base = /^[A-Za-z]+\d+$/.test(txt)
      ? `${kind === "stair" ? "STAIR" : "ELEV"}-${txt}`
      : `${kind === "stair" ? "STAIR" : "ELEV"}`;
    const count = (usedIds.get(base) ?? 0) + 1;
    usedIds.set(base, count);
    const suffixId =
      count > 1 || !/^[A-Za-z]+\d+$/.test(txt) ? `-${String(count).padStart(2, "0")}` : "";
    const item = {
      connector_id: `${floor.id}-${base}${suffixId}`,
      kind,
      label,
      plan: [round(t.x), round(t.y)],
    };
    connectors.push(item);
    seenConnector.push(item);
  }
  connectors.sort((a, b) => a.connector_id.localeCompare(b.connector_id));

  // calibration control points: shelf/entrance + elevator + slab corner
  const elevator = connectors.find((c) => c.kind === "elevator" || c.kind === "fire-elevator");
  const primary = shelves[0] ?? entrances[0] ?? connectors[0];
  const cpPoints = [];
  if (primary)
    cpPoints.push({
      id: "CP-1",
      feature: shelves[0] ? `shelf:${shelves[0].shelf_id}` : `entrance:${entrances[0].entrance_id}`,
      plan: primary.plan ?? primary.plan,
    });
  if (elevator)
    cpPoints.push({
      id: "CP-2",
      feature: `connector:${elevator.connector_id}`,
      plan: elevator.plan,
    });
  cpPoints.push({ id: "CP-3", feature: "slab:corner-0", plan: [hull[0][0], hull[0][1]] });
  // ensure non-collinear, swap in another hull corner if needed
  const area2 = (a, b, c) =>
    Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
  if (cpPoints.length === 3 && area2(cpPoints[0].plan, cpPoints[1].plan, cpPoints[2].plan) < 1e6) {
    let best = null,
      bestArea = 0;
    for (const p of hull) {
      const a = area2(cpPoints[0].plan, cpPoints[1].plan, p);
      if (a > bestArea) {
        bestArea = a;
        best = p;
      }
    }
    if (best) cpPoints[2] = { id: "CP-3", feature: "slab:corner-0", plan: [best[0], best[1]] };
  }

  const transform = {
    plan_origin: origin,
    meters_per_unit: MM,
    rotation_deg: 0,
    axes: { plan_x: "+X", plan_y: "+Z", up: "+Y" },
    north: "-Z",
  };

  // ---- detail geometry drawn on the sheet -------------------------------
  // Doors: cut openings into the wall segments and keep the leaf for the model.
  let doors = [];
  const doorsPath = `cad/doors-${floor.id}.json`;
  if (existsSync(doorsPath)) {
    doors = JSON.parse(readFileSync(doorsPath, "utf8")).doors.map((d) => ({
      plan: [round(d.cx), round(d.cy)],
      width_m: Number((d.width / 1000).toFixed(3)),
      rotation_deg: Number(d.rotDeg.toFixed(2)),
      block: d.block,
    }));
    const halfAcross = 0.28; // covers the wall face lines on both sides
    for (const door of doors) {
      const a = (door.rotation_deg * Math.PI) / 180;
      const ux = Math.cos(a),
        uy = Math.sin(a); // along the wall / leaf
      const nx = -uy,
        ny = ux; // across the wall
      const halfAlong = (door.width_m * 1000) / 2 + 40;
      const cx = door.plan[0],
        cy = door.plan[1];
      for (const wall of walls) {
        const kept = [];
        for (const seg of wall.segments) {
          // express endpoints in door-local (along, across) mm
          const toLocal = (p) => [
            (p[0] - cx) * ux + (p[1] - cy) * uy,
            (p[0] - cx) * nx + (p[1] - cy) * ny,
          ];
          const [s0, s1] = [toLocal(seg[0]), toLocal(seg[1])];
          // Liang-Barsky clip against the opening rect; keep the OUTSIDE parts
          const outside = clipOutsideRect(s0, s1, -halfAlong, -halfAcross, halfAlong, halfAcross);
          for (const piece of outside) {
            const toWorld = (q) => [cx + q[0] * ux + q[1] * nx, cy + q[0] * uy + q[1] * ny];
            const w0 = toWorld(piece[0]),
              w1 = toWorld(piece[1]);
            if (Math.hypot(w1[0] - w0[0], w1[1] - w0[1]) < 10) continue;
            kept.push([
              [round(w0[0]), round(w0[1])],
              [round(w1[0]), round(w1[1])],
            ]);
          }
        }
        wall.segments = kept;
      }
    }
  }

  // Atrium: the circular void labelled 中庭上空 on the upper floors.
  let atrium = null;
  const hasAtriumLabel = texts.some((t) => t.text.trim() === "中庭上空");
  if (hasAtriumLabel) {
    const ring = all.find(
      (e) => e.type === "CIRCLE" && /A-看线/.test(e.layer) && Math.abs(e.radius - 10500) < 400,
    );
    if (ring) {
      atrium = {
        center: [round(ring.center.x), round(ring.center.y)],
        radius_mm: round(ring.radius),
        railing_height_m: 1.1,
      };
    }
  }

  // Furniture: reading tables (1800x600) and chairs (450x400) drawn on layer 0.
  const tables = [];
  const chairs = [];
  for (const e of all) {
    if (e.type !== "LWPOLYLINE" || suffix(e.layer) !== "0") continue;
    const vs = e.verts;
    if (!vs || vs.length < 3 || !vs.every(inside)) continue;
    let x0 = Infinity,
      y0 = Infinity,
      x1 = -Infinity,
      y1 = -Infinity;
    for (const v of vs) {
      x0 = Math.min(x0, v.x);
      x1 = Math.max(x1, v.x);
      y0 = Math.min(y0, v.y);
      y1 = Math.max(y1, v.y);
    }
    const w = x1 - x0,
      h = y1 - y0,
      long = Math.max(w, h),
      short = Math.min(w, h);
    const cx = (x0 + x1) / 2,
      cy = (y0 + y1) / 2,
      rot = w > h ? 0 : 90;
    if (Math.abs(long - 1800) < 70 && Math.abs(short - 600) < 70)
      tables.push({ plan: [round(cx), round(cy)], rotation_deg: rot });
    else if (Math.abs(long - 450) < 70 && Math.abs(short - 400) < 70)
      chairs.push({ plan: [round(cx), round(cy)], rotation_deg: rot });
  }
  const dedupe = (arr) =>
    arr.filter(
      (p, i) =>
        !arr.some(
          (q, j) =>
            j < i &&
            Math.hypot(q.plan[0] - p.plan[0], q.plan[1] - p.plan[1]) < 120 &&
            q.rotation_deg === p.rotation_deg,
        ),
    );
  const furniture = { tables: dedupe(tables), chairs: dedupe(chairs) };

  // Stairs: curved flights drawn as paired r=1400 handrail arcs; use the midpoint
  // of each pair as the stair centre for a helical flight approximation.
  const stairArcs = all.filter(
    (e) =>
      e.type === "ARC" &&
      Math.abs(e.radius - 1400) < 60 &&
      /楼梯/.test(e.layer) &&
      inside(e.center),
  );
  const stairs = [];
  const usedArc = new Set();
  for (let i = 0; i < stairArcs.length; i++) {
    if (usedArc.has(i)) continue;
    const a = stairArcs[i];
    // find the complementary arc (same radius, offset centre, opposite sweep)
    let best = -1,
      bestD = Infinity;
    for (let j = 0; j < stairArcs.length; j++) {
      if (j === i || usedArc.has(j)) continue;
      const b = stairArcs[j];
      const d = Math.hypot(a.center.x - b.center.x, a.center.y - b.center.y);
      if (d > 1500 && d < 3200 && d < bestD) {
        bestD = d;
        best = j;
      }
    }
    if (best < 0) continue;
    usedArc.add(i);
    usedArc.add(best);
    const b = stairArcs[best];
    stairs.push({
      center: [round((a.center.x + b.center.x) / 2), round((a.center.y + b.center.y) / 2)],
      radius_mm: 1400,
    });
  }

  out.floors.push({
    floor_id: floor.id,
    name: floor.name,
    elevation_m: elevator ? floor.elevation : floor.elevation,
    source: {
      dwg: floor.dwg,
      plan_bbox_mm: bounds.map((v) => Math.round(v)),
      raw_entities: all.length,
    },
    plan: { width_mm: Math.round(slabMaxX - slabMinX), height_mm: Math.round(slabMaxY - slabMinY) },
    transform,
    slab: { outline: hull, thickness_m: 0.2 },
    walls,
    shelves,
    entrances,
    connectors,
    areas,
    doors,
    details: { atrium, furniture, stairs },
    calibration: { tolerance_m: 0.05, points: cpPoints },
  });
  console.log(
    floor.id,
    "walls",
    walls.map((w) => `${w.kind}:${w.segments.length}`).join(" "),
    "segments",
    segCount,
    "hull",
    hull.length,
    "shelves",
    shelves.length,
    "areas",
    areas.length,
    "connectors",
    connectors.length,
    "bounds",
    bounds.map(Math.round),
    "origin",
    origin,
  );
}

mkdirSync("assets/models/eit-library/cad-v1", { recursive: true });
writeFileSync(OUT, JSON.stringify(out));
console.log("wrote", OUT, "bytes", JSON.stringify(out).length);
