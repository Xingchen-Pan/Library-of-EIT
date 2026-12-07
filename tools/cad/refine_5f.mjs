// 5F-only refinement of floor-data.json, run AFTER build_floor_data.mjs:
//   node tools/cad/refine_5f.mjs
//  * drop the outermost facade piers and perimeter structural columns/walls
//  * close small accidental wall gaps (not door openings)
//  * detect enclosed service / seminar rooms on a grid, add flat roofs over them
//    and delete their interior partitions / furniture / doors
//  * rebuild the whole shelf inventory from the CAD rectangles plus the
//    hand-annotated type map (see ai-docs/task/records/003-floor-assets.md)
//  * hide the dome and plants (details.show_dome / show_plants = false)
import { readFileSync, writeFileSync } from "node:fs";

const PATH = "assets/models/eit-library/cad-v1/floor-data.json";
const data = JSON.parse(readFileSync(PATH, "utf8"));
const f = data.floors.find((x) => x.floor_id === "5F");
if (!f) throw new Error("5F missing");
const probe = JSON.parse(readFileSync("cad/probe-5F.json", "utf8"));

const outline = f.slab.outline;
function distToOutline(p) {
  let best = Infinity;
  for (let i = 0; i < outline.length; i++) {
    const a = outline[i],
      b = outline[(i + 1) % outline.length];
    const dx = b[0] - a[0],
      dy = b[1] - a[1];
    const t = Math.max(
      0,
      Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)),
    );
    best = Math.min(best, Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)));
  }
  return best;
}

// 1) drop outermost facade + perimeter structural columns / short piers
f.walls = f.walls.filter((w) => w.kind !== "facade");
for (const w of f.walls) {
  if (w.kind !== "structural") continue;
  w.segments = w.segments.filter((s) => {
    const m = [(s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2];
    const d = distToOutline(m);
    const len = Math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]);
    if (d <= 600) return false;
    if (len < 700 && d < 1200) return false; // perimeter column / pier
    return true;
  });
}

// 2) close small accidental gaps
const doors0 = f.doors || [];
let doors = doors0;
function inDoor(p, margin = 150) {
  for (const d of doors) {
    const a = (d.rotation_deg * Math.PI) / 180;
    const ux = Math.cos(a),
      uy = Math.sin(a),
      nx = -uy,
      ny = ux;
    const along = (p[0] - d.plan[0]) * ux + (p[1] - d.plan[1]) * uy;
    const across = (p[0] - d.plan[0]) * nx + (p[1] - d.plan[1]) * ny;
    if (Math.abs(along) <= d.width_m * 500 + margin && Math.abs(across) <= 400 + margin)
      return true;
  }
  return false;
}
const allSegs = [];
for (const w of f.walls) for (const s of w.segments) allSegs.push({ w, s });
function distPointSeg(p, a, b) {
  const dx = b[0] - a[0],
    dy = b[1] - a[1];
  const t = Math.max(
    0,
    Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)),
  );
  return {
    d: Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)),
    q: [a[0] + t * dx, a[1] + t * dy],
  };
}
const added = [];
const dangling = [];
for (const { w, s } of allSegs) {
  for (const end of [s[0], s[1]]) {
    if (inDoor(end)) continue;
    // only close genuinely dangling ends (no other wall within 60mm)
    let nearest = Infinity;
    for (const o of allSegs) {
      if (o.s === s) continue;
      nearest = Math.min(nearest, distPointSeg(end, o.s[0], o.s[1]).d);
      if (nearest <= 60) break;
    }
    if (nearest <= 60) continue;
    dangling.push(end);
    let bestE = null,
      bestD = 300;
    for (const o of allSegs) {
      if (o.s === s) continue;
      for (const oe of [o.s[0], o.s[1]]) {
        const d = Math.hypot(end[0] - oe[0], end[1] - oe[1]);
        if (d > 40 && d < bestD) {
          bestD = d;
          bestE = oe;
        }
      }
    }
    if (bestE) {
      added.push({ w, seg: [end, bestE] });
      continue;
    }
    let bestQ = null;
    bestD = 120;
    for (const o of allSegs) {
      if (o.s === s) continue;
      const r = distPointSeg(end, o.s[0], o.s[1]);
      if (r.d > 20 && r.d < bestD) {
        bestD = r.d;
        bestQ = r.q;
      }
    }
    if (bestQ) added.push({ w, seg: [end, bestQ] });
  }
}
for (const a of added) a.w.segments.push(a.seg);
console.log("gap closers added:", added.length);

// drop door leaves whose wall was removed (floating boards)
f.doors = (f.doors || []).filter((d) => {
  for (const w of f.walls)
    for (const s of w.segments) {
      if (distPointSeg(d.plan, s[0], s[1]).d < 450) return true;
    }
  return false;
});
console.log("doors kept:", f.doors.length);

// remove small isolated wall fragments left floating near the perimeter
{
  const segs = [];
  for (const w of f.walls) for (const s of w.segments) segs.push({ w, s });
  const parent = segs.map((_, i) => i);
  const find = (i) => {
    while (parent[i] !== i) {
      parent[i] = parent[parent[i]];
      i = parent[i];
    }
    return i;
  };
  const union = (a, b) => {
    const ra = find(a),
      rb = find(b);
    if (ra !== rb) parent[ra] = rb;
  };
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      const a = segs[i].s,
        b = segs[j].s;
      let close = false;
      for (const p of a)
        for (const q of b) if (Math.hypot(p[0] - q[0], p[1] - q[1]) < 80) close = true;
      if (!close)
        close =
          distPointSeg(a[0], b[0], b[1]).d < 40 ||
          distPointSeg(a[1], b[0], b[1]).d < 40 ||
          distPointSeg(b[0], a[0], a[1]).d < 40 ||
          distPointSeg(b[1], a[0], a[1]).d < 40;
      if (close) union(i, j);
    }
  }
  const groups = new Map();
  segs.forEach((sg, i) => {
    const r = find(i);
    if (!groups.has(r)) groups.set(r, []);
    groups.get(r).push(sg);
  });
  let removed = 0;
  for (const g of groups.values()) {
    const len = g.reduce(
      (t, sg) => t + Math.hypot(sg.s[1][0] - sg.s[0][0], sg.s[1][1] - sg.s[0][1]),
      0,
    );
    if (len > 2500) continue;
    const cx = g.reduce((t, sg) => t + (sg.s[0][0] + sg.s[1][0]) / 2, 0) / g.length;
    const cy = g.reduce((t, sg) => t + (sg.s[0][1] + sg.s[1][1]) / 2, 0) / g.length;
    if (distToOutline([cx, cy]) > 1500) continue;
    for (const sg of g) {
      sg.w.segments = sg.w.segments.filter((x) => x !== sg.s);
      removed++;
    }
  }
  console.log("floating fragments removed:", removed);
}

// 3) grid cavity detection -> roofs
const CELL = 200;
const [bx0, by0, bx1, by1] = f.source.plan_bbox_mm;
const GW = Math.ceil((bx1 - bx0) / CELL),
  GH = Math.ceil((by1 - by0) / CELL);
const wall = new Uint8Array(GW * GH);
const idx = (x, y) => {
  const gx = Math.floor((x - bx0) / CELL),
    gy = Math.floor((y - by0) / CELL);
  if (gx < 0 || gy < 0 || gx >= GW || gy >= GH) return -1;
  return gy * GW + gx;
};
function markDisc(x, y, r) {
  const g0x = Math.max(0, Math.floor((x - r - bx0) / CELL)),
    g1x = Math.min(GW - 1, Math.ceil((x + r - bx0) / CELL));
  const g0y = Math.max(0, Math.floor((y - r - by0) / CELL)),
    g1y = Math.min(GH - 1, Math.ceil((y + r - by0) / CELL));
  for (let gy = g0y; gy <= g1y; gy++)
    for (let gx = g0x; gx <= g1x; gx++) {
      const cx = bx0 + (gx + 0.5) * CELL,
        cy = by0 + (gy + 0.5) * CELL;
      if (Math.hypot(cx - x, cy - y) <= r) wall[gy * GW + gx] = 1;
    }
}
for (const w of f.walls) {
  const r = w.thickness_m * 500 + CELL * 0.5;
  for (const s of w.segments) {
    const len = Math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]);
    const n = Math.max(1, Math.ceil(len / (CELL * 0.5)));
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      markDisc(s[0][0] + (s[1][0] - s[0][0]) * t, s[0][1] + (s[1][1] - s[0][1]) * t, r);
    }
  }
}
for (const d of doors) {
  const a = (d.rotation_deg * Math.PI) / 180;
  const ux = Math.cos(a),
    uy = Math.sin(a),
    nx = -uy,
    ny = ux;
  const h = d.width_m * 500;
  for (let t = -h; t <= h; t += CELL * 0.5) {
    for (let o = -300; o <= 300; o += CELL * 0.5) {
      markDisc(d.plan[0] + ux * t + nx * o, d.plan[1] + uy * t + ny * o, CELL * 0.5);
    }
  }
}
doors = f.doors;
// seal doorway-width gaps (300..1200mm) in the occupancy grid so that seminar /
// service rooms whose only opening is an unblocked doorway still count as enclosed
{
  const ends = [];
  for (const { s } of allSegs) ends.push(s[0], s[1]);
  let sealed = 0;
  for (const end of dangling) {
    let best = null,
      bd = 3000;
    for (const oe of ends) {
      const d = Math.hypot(end[0] - oe[0], end[1] - oe[1]);
      if (d > 250 && d < bd) {
        bd = d;
        best = oe;
      }
    }
    if (!best) continue;
    const n = Math.ceil(bd / (CELL * 0.5));
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      markDisc(end[0] + (best[0] - end[0]) * t, end[1] + (best[1] - end[1]) * t, CELL * 0.6);
    }
    sealed++;
  }
  console.log("doorway seals:", sealed);
}
// open seeds: border + atrium
const open = new Uint8Array(GW * GH);
const stack = [];
const seed = (i) => {
  if (i >= 0 && !wall[i] && !open[i]) {
    open[i] = 1;
    stack.push(i);
  }
};
for (let gx = 0; gx < GW; gx++) {
  seed(gx);
  seed((GH - 1) * GW + gx);
}
for (let gy = 0; gy < GH; gy++) {
  seed(gy * GW);
  seed(gy * GW + GW - 1);
}
const at = f.details.atrium;
if (at) {
  for (let gy = 0; gy < GH; gy++)
    for (let gx = 0; gx < GW; gx++) {
      const cx = bx0 + (gx + 0.5) * CELL,
        cy = by0 + (gy + 0.5) * CELL;
      if (Math.hypot(cx - at.center[0], cy - at.center[1]) < at.radius_mm) seed(gy * GW + gx);
    }
}
while (stack.length) {
  const i = stack.pop();
  const gx = i % GW,
    gy = (i / GW) | 0;
  if (gx > 0) seed(i - 1);
  if (gx < GW - 1) seed(i + 1);
  if (gy > 0) seed(i - GW);
  if (gy < GH - 1) seed(i + GW);
}
// components of enclosed non-wall cells
const comp = new Int32Array(GW * GH).fill(-1);
const comps = [];
for (let i = 0; i < GW * GH; i++) {
  if (wall[i] || open[i] || comp[i] >= 0) continue;
  const id = comps.length;
  const cells = [];
  const st = [i];
  comp[i] = id;
  while (st.length) {
    const c = st.pop();
    cells.push(c);
    const gx = c % GW,
      gy = (c / GW) | 0;
    const nb = [];
    if (gx > 0) nb.push(c - 1);
    if (gx < GW - 1) nb.push(c + 1);
    if (gy > 0) nb.push(c - GW);
    if (gy < GH - 1) nb.push(c + GW);
    for (const n of nb)
      if (!wall[n] && !open[n] && comp[n] < 0) {
        comp[n] = id;
        st.push(n);
      }
  }
  comps.push(cells);
}
function hull(points) {
  const pts = points.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lo = [],
    up = [];
  for (const p of pts) {
    while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop();
    lo.push(p);
  }
  for (let i = pts.length - 1; i >= 0; i--) {
    const p = pts[i];
    while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop();
    up.push(p);
  }
  lo.pop();
  up.pop();
  return lo.concat(up);
}
const roofs = [];
const roofedCell = new Uint8Array(GW * GH);
const circulation = [...(f.connectors || []), ...(f.entrances || [])].map((c) => c.plan);
for (const cells of comps) {
  const area = (cells.length * CELL * CELL) / 1e6;
  if (area < 2 || area > 150) continue;
  const cellSet = new Set(cells);
  // keep elevator lobbies / shafts / stair wells open (they hold connectors)
  if (
    circulation.some((p) => {
      const i = idx(p[0], p[1]);
      return i >= 0 && cellSet.has(i);
    })
  )
    continue;
  const pts = cells.map((c) => [
    bx0 + ((c % GW) + 0.5) * CELL,
    by0 + (((c / GW) | 0) + 0.5) * CELL,
  ]);
  const h = hull(pts);
  if (h.length < 3) continue;
  roofs.push({ outline: h, height_m: 2.8, area_m2: Math.round(area * 10) / 10 });
  for (const c of cells) roofedCell[c] = 1;
}
console.log(
  "enclosed components:",
  comps.length,
  "roofs:",
  roofs.length,
  "areas:",
  roofs.map((r) => r.area_m2).join(","),
);

// side glass-walled seminar rooms open onto the shelf aisle through a wide
// opening; roof them explicitly from their wall envelope
for (const [rx0, ry0, rx1, ry1] of [
  [10000, 44000, 16500, 56000],
  [69500, 44000, 75500, 56000],
]) {
  const pts = [];
  for (const w of f.walls)
    for (const s of w.segments) {
      for (const p of s) if (p[0] >= rx0 && p[0] <= rx1 && p[1] >= ry0 && p[1] <= ry1) pts.push(p);
    }
  if (pts.length < 6) continue;
  const h = hull(pts);
  if (h.length >= 3) roofs.push({ outline: h, height_m: 2.8, area_m2: 0, manual: true });
}

// remove interior walls (both sides roofed), furniture and doors inside roofs
function cellOf(p) {
  const i = idx(p[0], p[1]);
  return i;
}
// point-in-polygon cover for ALL rooms (auto hulls + the manual side rooms)
function inRoofPoly(p, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi > p[1] !== yj > p[1] && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi) + xi)
      inside = !inside;
  }
  return inside;
}
const insideAnyRoof = (p) => roofs.some((r) => inRoofPoly(p, r.outline));
for (const w of f.walls) {
  w.segments = w.segments.filter((s) => {
    const mx = (s[0][0] + s[1][0]) / 2,
      my = (s[0][1] + s[1][1]) / 2;
    const dx = s[1][0] - s[0][0],
      dy = s[1][1] - s[0][1];
    const L = Math.hypot(dx, dy) || 1;
    const nx = -dy / L,
      ny = dx / L;
    const off = w.thickness_m * 500 + CELL;
    const a = cellOf([mx + nx * off, my + ny * off]);
    const b = cellOf([mx - nx * off, my - ny * off]);
    const ra = (a >= 0 && roofedCell[a]) || insideAnyRoof(s[0]);
    const rb = (b >= 0 && roofedCell[b]) || insideAnyRoof(s[1]);
    return !(ra && rb);
  });
}
const furn = f.details.furniture;
for (const key of ["tables", "chairs"]) {
  furn[key] = furn[key].filter((it) => {
    const i = cellOf(it.plan);
    return !(insideAnyRoof(it.plan) || (i >= 0 && roofedCell[i]));
  });
}
f.doors = doors.filter((d) => {
  const i = cellOf(d.plan);
  return !(insideAnyRoof(d.plan) || (i >= 0 && roofedCell[i]));
});

// 4) rebuild the 5F shelf inventory
//    a) every 1000x450 CAD shelf rectangle at any rotation, grouped into rows
//    b) row types taken from the hand-annotated distribution plan:
//         diagonal 5-row banks -> 1号, diagonal 3-row groups -> 2号,
//         east/west axis rows -> 3号, south rows -> 1号
//    c) wall-adjacent "rectangle with an X" CAD symbols -> single-sided runs
//    d) bookcases that exist only in the annotation:
//         8 micro-curved classical units around the atrium (2 per quadrant)
//         ring nooks in the NW (10 bays) and NE (8 bays) corners
//         classical runs in the north reading room (2 diagonal + long wall)
const SHELF_TYPES = {
  no1: {
    name: "1号书柜",
    tiers: 6,
    double_sided: true,
    depth_m: 0.58,
    section: "对角·南侧书架区 · 1号双面书柜",
  },
  no2: {
    name: "2号书柜",
    tiers: 4,
    double_sided: true,
    depth_m: 0.56,
    section: "对角书架区 · 2号双面书柜",
  },
  no3: {
    name: "3号书柜",
    tiers: 6,
    double_sided: false,
    depth_m: 0.45,
    section: "东西两侧 · 3号单面书柜",
  },
  classic: {
    name: "古典书柜（3列5行）",
    tiers: 5,
    double_sided: false,
    depth_m: 0.45,
    section: "北侧经典阅览室 · 古典斜墙书柜",
  },
  "classic-long": {
    name: "古典书柜（5行）",
    tiers: 5,
    double_sided: false,
    depth_m: 0.45,
    section: "北侧经典阅览室 · 古典长墙书柜",
  },
  "curved-classic": {
    name: "微弧形古典书架（6层4列）",
    tiers: 6,
    double_sided: false,
    depth_m: 0.45,
    section: "中庭回廊 · 微弧形古典书架",
  },
  ring: {
    name: "环形书柜",
    tiers: 3,
    double_sided: false,
    depth_m: 0.35,
    section: "角部阅读区 · 环形书柜",
  },
};

function minAreaRect(pts) {
  let best = null;
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i],
      q = pts[(i + 1) % pts.length];
    const dx = q.x - p.x,
      dy = q.y - p.y;
    const len = Math.hypot(dx, dy);
    if (len < 1e-6) continue;
    const ux = dx / len,
      uy = dy / len;
    let u0 = Infinity,
      u1 = -Infinity,
      v0 = Infinity,
      v1 = -Infinity;
    for (const r of pts) {
      const u = r.x * ux + r.y * uy,
        v = r.x * -uy + r.y * ux;
      u0 = Math.min(u0, u);
      u1 = Math.max(u1, u);
      v0 = Math.min(v0, v);
      v1 = Math.max(v1, v);
    }
    const area = (u1 - u0) * (v1 - v0);
    if (!best || area < best.area) {
      best = { area, w: u1 - u0, h: v1 - v0, ux, uy, cu: (u0 + u1) / 2, cv: (v0 + v1) / 2 };
    }
  }
  if (!best) return null;
  const cx = best.cu * best.ux + best.cv * -best.uy;
  const cy = best.cu * best.uy + best.cv * best.ux;
  let dirx = best.ux,
    diry = best.uy;
  if (best.h > best.w) {
    dirx = -best.uy;
    diry = best.ux;
  }
  let ang = (Math.atan2(diry, dirx) * 180) / Math.PI;
  ang = ((ang % 180) + 180) % 180;
  return {
    cx,
    cy,
    dirx,
    diry,
    ang,
    long: Math.max(best.w, best.h),
    short: Math.min(best.w, best.h),
  };
}

const rects = [];
for (const e of probe.worldEntities) {
  if (e.type !== "LWPOLYLINE" || !e.verts || e.verts.length < 4 || e.verts.length > 6) continue;
  const r = minAreaRect(e.verts);
  if (!r) continue;
  if (r.long < 950 || r.long > 1060 || r.short < 380 || r.short > 520) continue;
  rects.push(r);
}
const uniq = [];
for (const r of rects) {
  if (
    uniq.some(
      (u) =>
        Math.abs(u.cx - r.cx) < 30 && Math.abs(u.cy - r.cy) < 30 && Math.abs(u.ang - r.ang) < 3,
    )
  )
    continue;
  uniq.push(r);
}

// group collinear 1 m bays into 3-bay rows
const rows = [];
const buckets = new Map();
for (const r of uniq) {
  const key = Math.round(r.ang / 7) % 26;
  if (!buckets.has(key)) buckets.set(key, []);
  buckets.get(key).push(r);
}
for (const arr of buckets.values()) {
  const taken = arr.map(() => false);
  for (let i = 0; i < arr.length; i++) {
    if (taken[i]) continue;
    const a = arr[i];
    const ux = Math.cos((a.ang * Math.PI) / 180),
      uy = Math.sin((a.ang * Math.PI) / 180);
    const run = [a];
    taken[i] = true;
    const tryAdd = (j) => {
      if (taken[j]) return false;
      const b = arr[j];
      const end = run[0];
      const ex = b.cx - end.cx,
        ey = b.cy - end.cy;
      const along = ex * ux + ey * uy,
        perp = -ex * uy + ey * ux;
      const end2 = run[run.length - 1];
      const ex2 = b.cx - end2.cx,
        ey2 = b.cy - end2.cy;
      const along2 = ex2 * ux + ey2 * uy,
        perp2 = -ex2 * uy + ey2 * ux;
      const ok = (d, p) => Math.abs(Math.abs(d) - 1000) <= 90 && Math.abs(p) <= 150;
      if (ok(along2, perp2)) {
        taken[j] = true;
        run.push(b);
        return true;
      }
      if (ok(along, perp)) {
        taken[j] = true;
        run.unshift(b);
        return true;
      }
      return false;
    };
    let grew = true;
    while (grew) {
      grew = false;
      for (let j = 0; j < arr.length; j++) if (tryAdd(j)) grew = true;
    }
    const cx = run.reduce((s, r) => s + r.cx, 0) / run.length;
    const cy = run.reduce((s, r) => s + r.cy, 0) / run.length;
    rows.push({ cx, cy, ang: a.ang, bays: run.length, ux, uy });
  }
}

// type each row
const isHoriz = (a) => Math.min(a, 180 - a) < 12;
const isVert = (a) => Math.abs(a - 90) < 12;
const diagGroups = new Map();
for (const r of rows) {
  if (isHoriz(r.ang) || isVert(r.ang)) continue;
  const along = r.cx * r.ux + r.cy * r.uy;
  const key = `${Math.round(r.ang / 45)}_${Math.round(along / 250)}`;
  if (!diagGroups.has(key)) diagGroups.set(key, []);
  diagGroups.get(key).push(r);
}
for (const g of diagGroups.values()) for (const r of g) r.type = g.length >= 5 ? "no1" : "no2";
for (const r of rows) if (!r.type) r.type = isVert(r.ang) ? "no1" : "no3";
for (const r of rows) r.type_name = SHELF_TYPES[r.type].name;

// b) regular CAD rows
const shelves = [];
const addShelf = (type, plan, rotation_deg, bays, length_m, extra = {}) => {
  const def = SHELF_TYPES[type];
  shelves.push({
    type,
    type_name: def.name,
    section: def.section,
    plan: [Math.round(plan[0]), Math.round(plan[1])],
    rotation_deg: Math.round(rotation_deg * 10) / 10,
    length_m: Math.round(length_m * 1000) / 1000,
    depth_m: def.depth_m,
    bays,
    tiers: def.tiers,
    double_sided: def.double_sided,
    ...extra,
  });
};

// d1) classical long-wall runs: triple horizontal lines at y~16.35..16.60 m
const longLines = probe.worldEntities.filter((e) => {
  if (e.type !== "LWPOLYLINE" || !e.verts || e.verts.length !== 2) return false;
  const [a, b] = e.verts;
  return (
    Math.abs(a.y - b.y) < 10 &&
    Math.abs(a.y - 16400) < 300 &&
    Math.abs(b.x - a.x) > 1200 &&
    Math.abs(b.x - a.x) < 4000
  );
});
const longRuns = [];
for (const e of longLines) {
  const x0 = Math.min(e.verts[0].x, e.verts[1].x);
  const x1 = Math.max(e.verts[0].x, e.verts[1].x);
  const y = (e.verts[0].y + e.verts[1].y) / 2;
  const hit = longRuns.find((r) => Math.abs(r.x0 - x0) < 80 && Math.abs(r.x1 - x1) < 80);
  if (hit) hit.ys.push(y);
  else longRuns.push({ x0, x1, ys: [y] });
}
const classicRuns = longRuns.filter((r) => r.ys.length >= 2);
for (const r of classicRuns) {
  const len = r.x1 - r.x0;
  addShelf(
    "classic-long",
    [(r.x0 + r.x1) / 2, r.ys.reduce((s, y) => s + y, 0) / r.ys.length],
    0,
    Math.max(1, Math.round(len / 1000)),
    len / 1000,
  );
}

// d2) classical bookcases on the two north diagonal (chamfer) walls
const chamferPolys = probe.worldEntities.filter((e) => {
  if (e.type !== "LWPOLYLINE" || !e.verts || e.verts.length !== 6) return false;
  const xs = e.verts.map((p) => p.x),
    ys = e.verts.map((p) => p.y);
  const w = Math.max(...xs) - Math.min(...xs),
    h = Math.max(...ys) - Math.min(...ys);
  return (
    w > 3400 &&
    w < 4000 &&
    h > 2300 &&
    h < 3000 &&
    Math.min(...ys) > 15400 &&
    Math.max(...ys) < 19500
  );
});
for (const e of chamferPolys) {
  const xs = e.verts.map((p) => p.x),
    ys = e.verts.map((p) => p.y);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2,
    cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  addShelf("classic", [cx, cy], cx < 43200 ? 135 : 45, 3, 3.0);
}

// b) regular rows (kept in group order: diagonals then axis rows)
const diagRows = rows
  .filter((r) => !isHoriz(r.ang) && !isVert(r.ang))
  .sort((a, b) => a.cy - b.cy || a.cx - b.cx);
for (const r of diagRows) addShelf(r.type, [r.cx, r.cy], r.ang, r.bays, r.bays * 1.0);
const axisRows = rows.filter((r) => isHoriz(r.ang)).sort((a, b) => a.cy - b.cy || a.cx - b.cx);
for (const r of axisRows) addShelf("no3", [r.cx, r.cy], r.ang, r.bays, r.bays * 1.0);
const southRows = rows.filter((r) => isVert(r.ang)).sort((a, b) => a.cx - b.cx);
for (const r of southRows) addShelf("no1", [r.cx, r.cy], r.ang, r.bays, r.bays * 1.0);

// c) wall-adjacent X-in-rectangle symbols -> single-sided runs
//
// The CAD draw block for a wall-mounted 3号 shelf is a 700/750 x 180 rectangle
// with an X, exported as two right-triangle polylines. Its axis-aligned
// bounding box is therefore not the shelf footprint (and a 45° symbol has a
// 622-657 mm square bbox), so recover the right triangle's two legs instead:
// the long leg is the shelf length/rotation, the hypotenuse midpoint is the
// rectangle centre.
const lines = probe.worldEntities.filter(
  (e) => e.type === "LINE" && e.layer.split("$0$").pop() === "0",
);
const near = (a, b, tol = 60) => Math.abs(a.x - b.x) < tol && Math.abs(a.y - b.y) < tol;
function symbolLegs(vs) {
  const unique = [];
  for (const v of vs) {
    if (!unique.some((u) => Math.hypot(u.x - v.x, u.y - v.y) < 1)) unique.push(v);
  }
  if (unique.length !== 3) return null;
  let best = null;
  for (let i = 0; i < 3; i++) {
    const a = unique[i],
      b = unique[(i + 1) % 3],
      c = unique[(i + 2) % 3];
    const abx = b.x - a.x,
      aby = b.y - a.y;
    const acx = c.x - a.x,
      acy = c.y - a.y;
    const lab = Math.hypot(abx, aby),
      lac = Math.hypot(acx, acy);
    if (lab < 1 || lac < 1) continue;
    const cos = Math.abs((abx * acx + aby * acy) / (lab * lac));
    // a right-angle triangle has a right angle between the two legs
    if (!best || cos < best.cos)
      best = {
        cos,
        a,
        b,
        c,
        lab,
        lac,
        legs: [lab, lac],
        edges: [
          [abx, aby],
          [acx, acy],
        ],
      };
  }
  if (!best || best.cos > 0.25) return null;
  const longLeg = Math.max(best.lab, best.lac),
    shortLeg = Math.min(best.lab, best.lac);
  const longEdge = best.lab >= best.lac ? best.edges[0] : best.edges[1];
  const angle = ((Math.atan2(longEdge[1], longEdge[0]) * 180) / Math.PI + 180) % 180;
  // `best.a` is the right-angle corner, so the other two vertices end the
  // hypotenuse; its midpoint is the rectangle centre.
  const cx = (best.b.x + best.c.x) / 2,
    cy = (best.b.y + best.c.y) / 2;
  return { longLeg, shortLeg, angle, cx, cy };
}
const xrects = [];
for (const e of probe.worldEntities) {
  if (e.type !== "LWPOLYLINE" || e.layer.split("$0$").pop() !== "0") continue;
  const vs = e.verts;
  if (vs?.length !== 4) continue;
  const sym = symbolLegs(vs);
  if (!sym) continue;
  if (sym.longLeg < 550 || sym.longLeg > 850 || sym.shortLeg < 120 || sym.shortLeg > 280) continue;
  let diag = 0;
  for (const L of lines) {
    for (let i = 0; i < 4; i++)
      for (let j = 0; j < 4; j++) {
        if (Math.abs(i - j) !== 2) continue;
        if (near(L.a, vs[i]) && near(L.b, vs[j])) diag++;
      }
  }
  if (diag < 2) continue;
  let against = false;
  for (const wl of f.walls)
    for (const s of wl.segments) {
      if (distPointSeg([sym.cx, sym.cy], s[0], s[1]).d < 700) {
        against = true;
        break;
      }
      if (against) break;
    }
  if (!against) continue;
  if (xrects.some((r) => Math.hypot(r.cx - sym.cx, r.cy - sym.cy) < 400)) continue;
  xrects.push(sym);
}
for (const r of xrects) {
  addShelf("no3", [r.cx, r.cy], r.angle, 1, r.longLeg / 1000);
}

// d3) eight micro-curved classical units around the atrium, two per quadrant
const ATRIUM = f.details.atrium;
const CURVE_R_M = 13.8;
const CURVE_R = CURVE_R_M * 1000;
const CURVE_LEN = 4 * 1.05;
const CURVE_SPAN = (CURVE_LEN / CURVE_R_M) * (180 / Math.PI);
for (const q of [45, 135, 225, 315]) {
  for (const off of [-19, 19]) {
    const mid = q + off;
    const rad = (mid * Math.PI) / 180;
    const plan = [
      ATRIUM.center[0] + CURVE_R * Math.cos(rad),
      ATRIUM.center[1] + CURVE_R * Math.sin(rad),
    ];
    addShelf("curved-classic", plan, mid, 4, CURVE_LEN, {
      arc: {
        kind: "arc",
        center: ATRIUM.center.slice(),
        radius_m: CURVE_R_M,
        start_deg: mid - CURVE_SPAN / 2,
        span_deg: CURVE_SPAN,
        // the corridor wall is at r = 13.8 m; the unit backs onto it and its
        // book faces look inward towards the atrium (round-6 correction)
        facing: "inward",
      },
      wall_gap_mm: 8,
    });
  }
}

// d4) ring nooks in the NW / NE corner reading areas
const RING_R = 1.9;
const ringNooks = [
  { center: [14000, 35500], bays: 10 },
  { center: [72400, 35500], bays: 8 },
];
for (const nook of ringNooks) {
  addShelf("ring", nook.center, 0, nook.bays, 2 * Math.PI * RING_R, {
    arc: {
      kind: "ring",
      center: nook.center.slice(),
      radius_m: RING_R,
      start_deg: 0,
      span_deg: 360,
      // spines face the outer walkway, back panel faces the ring centre
      facing: "outward",
    },
  });
}
f.details.ring_nooks = ringNooks.map((n, i) => ({
  shelf_id: "",
  center: n.center,
  radius_m: RING_R,
  table_radius_m: 0.45,
  chairs: 4,
  index: i,
}));

// assign stable IDs (plan order inside the built groups) and refresh calibration
f.shelves = shelves.map((s, i) => ({ shelf_id: `5F-C${String(i + 1).padStart(2, "0")}`, ...s }));
const cp1 = f.calibration.points.find((p) => p.id === "CP-1");
if (cp1 && f.shelves.length) {
  cp1.feature = `shelf:${f.shelves[0].shelf_id}`;
  cp1.plan = f.shelves[0].plan.slice();
}
console.log(
  "shelves rebuilt:",
  f.shelves.length,
  JSON.stringify(
    f.shelves.reduce((acc, s) => {
      acc[s.type] = (acc[s.type] || 0) + 1;
      return acc;
    }, {}),
  ),
);

// reading furniture must not sit inside the new bookcases
for (const nook of f.details.ring_nooks || []) {
  const hit = f.shelves.find(
    (s) =>
      s.type === "ring" && Math.hypot(s.plan[0] - nook.center[0], s.plan[1] - nook.center[1]) < 50,
  );
  if (hit) nook.shelf_id = hit.shelf_id;
}
function insideShelf(p) {
  for (const s of f.shelves) {
    if (s.arc) {
      const d = Math.hypot(p[0] - s.arc.center[0], p[1] - s.arc.center[1]);
      if (s.arc.kind === "ring") {
        if (d < s.arc.radius_m * 1000 + 1600) return true;
        continue;
      }
      const ang =
        ((Math.atan2(p[1] - s.arc.center[1], p[0] - s.arc.center[0]) * 180) / Math.PI + 360) % 360;
      const a0 = ((s.arc.start_deg % 360) + 360) % 360;
      const rel = (ang - a0 + 360) % 360;
      if (rel <= s.arc.span_deg && Math.abs(d - s.arc.radius_m * 1000) < 700) return true;
      continue;
    }
    const a = (s.rotation_deg * Math.PI) / 180;
    const ux = Math.cos(a),
      uy = Math.sin(a);
    const dx = p[0] - s.plan[0],
      dy = p[1] - s.plan[1];
    const along = dx * ux + dy * uy,
      across = -dx * uy + dy * ux;
    if (
      Math.abs(along) < (s.length_m * 1000) / 2 + 250 &&
      Math.abs(across) < (s.depth_m * 1000) / 2 + 250
    )
      return true;
  }
  return false;
}
for (const key of ["tables", "chairs"]) {
  furn[key] = furn[key].filter((it) => !insideShelf(it.plan));
}

f.details.roofs = roofs;
f.details.show_dome = false;
f.details.show_plants = false;
f.details.show_doors = false;
writeFileSync(PATH, `${JSON.stringify(data, null, 2)}\n`);
console.log(
  "refined 5F: walls",
  f.walls.map((w) => `${w.kind}:${w.segments.length}`).join(" "),
  "shelves",
  f.shelves.length,
  "tables",
  furn.tables.length,
  "chairs",
  furn.chairs.length,
  "doors",
  f.doors.length,
);
