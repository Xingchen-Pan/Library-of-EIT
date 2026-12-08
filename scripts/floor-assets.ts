// biome-ignore-all lint/suspicious/noExplicitAny: JSON/GLB documents are dynamic by nature.
/**
 * Floor asset pipeline: 2D plan SVG, versioned floor manifest, GLB validation.
 *
 * Commands (run from the repository root):
 *   bun scripts/floor-assets.ts plan       # write the three plan SVGs
 *   bun scripts/floor-assets.ts manifest   # measure the GLBs and write manifest.json
 *   bun scripts/floor-assets.ts verify     # validate the committed assets
 */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const DATA_PATH = "assets/models/eit-library/cad-v1/floor-data.json";
const PUBLIC_DIR = "public/models/eit-library/cad-v1";
const FLOOR_IDS = ["2F", "3F", "5F"];

type Vec3 = [number, number, number];

interface FloorData {
  asset: {
    model_version: string;
    building_id: string;
    created: string;
    source: { kind: string; units: string; note: string };
  };
  floors: Array<{
    floor_id: string;
    name: string;
    elevation_m: number;
    source: { dwg: string; plan_bbox_mm: number[]; raw_entities: number };
    plan: { width_mm: number; height_mm: number };
    transform: {
      plan_origin: [number, number];
      meters_per_unit: number;
      rotation_deg: number;
      axes: Record<string, string>;
      north: string;
    };
    slab: { outline: Array<[number, number]>; thickness_m: number };
    walls: Array<{
      kind: string;
      thickness_m: number;
      height_m: number;
      segments: Array<[[number, number], [number, number]]>;
    }>;
    shelves: Array<{
      shelf_id: string;
      section: string;
      plan: [number, number];
      rotation_deg: number;
      length_m: number;
      depth_m: number;
      bays: number;
      type?: ShelfType;
      type_name?: string;
      tiers?: number;
      double_sided?: boolean;
      arc?: ShelfArc;
    }>;
    entrances: Array<{
      entrance_id: string;
      kind: string;
      plan: [number, number];
      width_m: number;
      rotation_deg: number;
    }>;
    connectors: Array<{
      connector_id: string;
      kind: string;
      label: string;
      plan: [number, number];
    }>;
    areas: Array<{ name: string; plan: [number, number]; area_m2?: number }>;
    calibration: {
      tolerance_m: number;
      points: Array<{ id: string; feature: string; plan: [number, number] }>;
    };
  }>;
}
interface Glb {
  json: any;
  bin: Uint8Array;
}
export type ShelfType =
  | "no1"
  | "no2"
  | "no3"
  | "classic"
  | "classic-long"
  | "curved-classic"
  | "ring";
export interface ShelfArc {
  kind: "arc" | "ring";
  center: [number, number];
  radius_m: number;
  start_deg: number;
  span_deg: number;
  facing: "inward" | "outward";
}
interface NodeInfo {
  index: number;
  node: any;
  path: string;
  world: number[];
  floorId: string | null;
}

const round = (value: number, digits = 4) => Number(value.toFixed(digits));

function loadData(): FloorData {
  return JSON.parse(readFileSync(DATA_PATH, "utf8")) as FloorData;
}

function floorOf(data: FloorData, floorId: string) {
  const floor = data.floors.find((item) => item.floor_id === floorId);
  if (!floor) throw new Error(`unknown floor ${floorId}`);
  return floor;
}

export function planToModel(floor: FloorData["floors"][number], plan: [number, number]): Vec3 {
  const { plan_origin: origin, meters_per_unit: scale } = floor.transform;
  return [
    round((plan[0] - origin[0]) * scale),
    round(floor.elevation_m),
    round((plan[1] - origin[1]) * scale),
  ];
}

export function modelToPlan(floor: FloorData["floors"][number], model: Vec3): [number, number] {
  const { plan_origin: origin, meters_per_unit: scale } = floor.transform;
  return [round(model[0] / scale + origin[0], 2), round(model[2] / scale + origin[1], 2)];
}

// ---------------------------------------------------------------------------
// GLB and glTF helpers
// ---------------------------------------------------------------------------
export function parseGlb(file: string): Glb {
  const buffer = readFileSync(file);
  if (buffer.readUInt32LE(0) !== 0x46546c67) throw new Error(`${file}: not a GLB file`);
  const version = buffer.readUInt32LE(4);
  if (version !== 2) throw new Error(`${file}: unsupported GLB version ${version}`);
  const total = buffer.readUInt32LE(8);
  let offset = 12;
  let json: any = null;
  let bin = new Uint8Array(0);
  while (offset < total) {
    const length = buffer.readUInt32LE(offset);
    const type = buffer.readUInt32LE(offset + 4);
    const body = buffer.subarray(offset + 8, offset + 8 + length);
    if (type === 0x4e4f534a) json = JSON.parse(body.toString("utf8"));
    else if (type === 0x004e4942) bin = body;
    offset += 8 + length;
  }
  if (!json) throw new Error(`${file}: missing JSON chunk`);
  return { json, bin };
}

const identity = (): number[] => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];

function multiply(a: number[], b: number[]): number[] {
  const out = new Array<number>(16).fill(0);
  for (let column = 0; column < 4; column++) {
    for (let row = 0; row < 4; row++) {
      let sum = 0;
      for (let k = 0; k < 4; k++) sum += (a[k * 4 + row] ?? 0) * (b[column * 4 + k] ?? 0);
      out[column * 4 + row] = sum;
    }
  }
  return out;
}

function fromTrs(node: any): number[] {
  if (Array.isArray(node.matrix) && node.matrix.length === 16) return node.matrix;
  const [tx, ty, tz] = node.translation ?? [0, 0, 0];
  const [qx, qy, qz, qw] = node.rotation ?? [0, 0, 0, 1];
  const [sx, sy, sz] = node.scale ?? [1, 1, 1];
  const x2 = qx + qx;
  const y2 = qy + qy;
  const z2 = qz + qz;
  const xx = qx * x2;
  const xy = qx * y2;
  const xz = qx * z2;
  const yy = qy * y2;
  const yz = qy * z2;
  const zz = qz * z2;
  const wx = qw * x2;
  const wy = qw * y2;
  const wz = qw * z2;
  return [
    (1 - (yy + zz)) * sx,
    (xy + wz) * sx,
    (xz - wy) * sx,
    0,
    (xy - wz) * sy,
    (1 - (xx + zz)) * sy,
    (yz + wx) * sy,
    0,
    (xz + wy) * sz,
    (yz - wx) * sz,
    (1 - (xx + yy)) * sz,
    0,
    tx,
    ty,
    tz,
    1,
  ];
}

export function applyMatrix(matrix: number[], point: Vec3): Vec3 {
  const [x, y, z] = point;
  return [
    (matrix[0] ?? 0) * x + (matrix[4] ?? 0) * y + (matrix[8] ?? 0) * z + (matrix[12] ?? 0),
    (matrix[1] ?? 0) * x + (matrix[5] ?? 0) * y + (matrix[9] ?? 0) * z + (matrix[13] ?? 0),
    (matrix[2] ?? 0) * x + (matrix[6] ?? 0) * y + (matrix[10] ?? 0) * z + (matrix[14] ?? 0),
  ];
}

export function collectNodes(glb: Glb): NodeInfo[] {
  const json = glb.json;
  const nodes: any[] = json.nodes ?? [];
  const scene = (json.scenes ?? [])[json.scene ?? 0] ?? { nodes: [] };
  const result: NodeInfo[] = [];
  const visit = (
    index: number,
    parentMatrix: number[],
    parentPath: string,
    parentFloor: string | null,
  ) => {
    const node = nodes[index];
    if (!node) return;
    const world = multiply(parentMatrix, fromTrs(node));
    const path = parentPath
      ? `${parentPath}/${node.name ?? `node-${index}`}`
      : (node.name ?? `node-${index}`);
    const floorId = node.extras?.kind === "floor" ? node.extras.floor_id : parentFloor;
    result.push({ index, node, path, world, floorId: floorId ?? parentFloor });
    for (const child of node.children ?? []) visit(child, world, path, floorId ?? parentFloor);
  };
  for (const root of scene.nodes ?? []) visit(root, identity(), "", null);
  return result;
}

export function readPositions(glb: Glb, meshIndex: number): Vec3[][] {
  const json = glb.json;
  const mesh = json.meshes?.[meshIndex];
  if (!mesh) return [];
  const accessors: any[] = json.accessors ?? [];
  const views: any[] = json.bufferViews ?? [];
  const out: Vec3[][] = [];
  for (const primitive of mesh.primitives ?? []) {
    const accessorIndex = primitive.attributes?.POSITION;
    if (accessorIndex == null) continue;
    const accessor = accessors[accessorIndex];
    const view = views[accessor.bufferView];
    if (!view) continue;
    const componentType = accessor.componentType;
    if (componentType !== 5126)
      throw new Error(`POSITION accessor ${accessorIndex}: unsupported componentType`);
    const count = accessor.count;
    const byteOffset = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0);
    const stride = view.byteStride ?? 12;
    const data = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const offset = byteOffset + i * stride;
      data[i * 3] = new DataView(glb.bin.buffer, glb.bin.byteOffset + offset, 12).getFloat32(
        0,
        true,
      );
      data[i * 3 + 1] = new DataView(glb.bin.buffer, glb.bin.byteOffset + offset + 4, 4).getFloat32(
        0,
        true,
      );
      data[i * 3 + 2] = new DataView(glb.bin.buffer, glb.bin.byteOffset + offset + 8, 4).getFloat32(
        0,
        true,
      );
    }
    const points: Vec3[] = [];
    for (let i = 0; i < count; i++)
      points.push([data[i * 3] ?? 0, data[i * 3 + 1] ?? 0, data[i * 3 + 2] ?? 0]);
    out.push(points);
  }
  return out;
}

function meshIndicesOfNode(node: any): number[] {
  const result: number[] = [];
  if (node.mesh != null) result.push(node.mesh);
  return result;
}

function meshDescendantNodes(nodes: NodeInfo[], parent: NodeInfo): NodeInfo[] {
  const result: NodeInfo[] = [];
  const visit = (index: number) => {
    const node = nodes.find((item) => item.index === index)?.node;
    if (!node) return;
    for (const childIndex of node.children ?? []) {
      const child = nodes.find((item) => item.index === childIndex);
      if (!child) continue;
      if (child.node.mesh != null) result.push(child);
      visit(childIndex);
    }
  };
  visit(parent.index);
  return result;
}

// ---------------------------------------------------------------------------
// Measurement of a published floor asset
// ---------------------------------------------------------------------------
export interface FloorMeasurement {
  floorId: string;
  rootModelVersion: string | null;
  floorNodePath: string | null;
  shelves: Map<string, { path: string; position: Vec3; hasMesh: boolean }>;
  entrances: Map<string, { path: string; position: Vec3; hasMesh: boolean }>;
  connectors: Map<string, { path: string; position: Vec3; hasMesh: boolean }>;
  slabVertices: Vec3[];
  duplicateShelfIds: string[];
  duplicateConnectorIds: string[];
  duplicateEntranceIds: string[];
  crossFloorShelves: string[];
  crossFloorConnectors: string[];
  crossFloorEntrances: string[];
}

export function measureFloor(glb: Glb, floorId: string): FloorMeasurement {
  const nodes = collectNodes(glb);
  const root = nodes.find((item) => item.node.extras?.kind === "building") ?? nodes[0];
  const floorNode =
    nodes.find(
      (item) => item.node.extras?.kind === "floor" && item.node.extras?.floor_id === floorId,
    ) ?? null;
  const measurement: FloorMeasurement = {
    floorId,
    rootModelVersion: root?.node.extras?.model_version ?? null,
    floorNodePath: floorNode?.path ?? null,
    shelves: new Map(),
    entrances: new Map(),
    connectors: new Map(),
    slabVertices: [],
    duplicateShelfIds: [],
    duplicateConnectorIds: [],
    duplicateEntranceIds: [],
    crossFloorShelves: [],
    crossFloorConnectors: [],
    crossFloorEntrances: [],
  };
  const seen = {
    shelf: new Set<string>(),
    connector: new Set<string>(),
    entrance: new Set<string>(),
  };
  for (const item of nodes) {
    const extras = item.node.extras ?? {};
    if (extras.shelf_id) {
      if (seen.shelf.has(extras.shelf_id)) measurement.duplicateShelfIds.push(extras.shelf_id);
      seen.shelf.add(extras.shelf_id);
      const hasMesh = meshDescendantNodes(nodes, item).length > 0;
      measurement.shelves.set(extras.shelf_id, {
        path: item.path,
        position: [item.world[12] ?? 0, item.world[13] ?? 0, item.world[14] ?? 0],
        hasMesh,
      });
      if (extras.floor_id !== item.floorId || item.floorId !== floorId)
        measurement.crossFloorShelves.push(extras.shelf_id);
    }
    if (extras.connector_id) {
      if (seen.connector.has(extras.connector_id))
        measurement.duplicateConnectorIds.push(extras.connector_id);
      seen.connector.add(extras.connector_id);
      const hasMesh = meshDescendantNodes(nodes, item).length > 0;
      measurement.connectors.set(extras.connector_id, {
        path: item.path,
        position: [item.world[12] ?? 0, item.world[13] ?? 0, item.world[14] ?? 0],
        hasMesh,
      });
      if (extras.floor_id !== item.floorId || item.floorId !== floorId)
        measurement.crossFloorConnectors.push(extras.connector_id);
    }
    if (extras.entrance_id) {
      if (seen.entrance.has(extras.entrance_id))
        measurement.duplicateEntranceIds.push(extras.entrance_id);
      seen.entrance.add(extras.entrance_id);
      const hasMesh = meshDescendantNodes(nodes, item).length > 0;
      measurement.entrances.set(extras.entrance_id, {
        path: item.path,
        position: [item.world[12] ?? 0, item.world[13] ?? 0, item.world[14] ?? 0],
        hasMesh,
      });
      if (extras.floor_id !== item.floorId || item.floorId !== floorId)
        measurement.crossFloorEntrances.push(extras.entrance_id);
    }
    if (extras.kind === "slab" || item.node.name === "Slab") {
      for (const meshIndex of meshIndicesOfNode(item.node)) {
        for (const primitive of readPositions(glb, meshIndex)) {
          for (const point of primitive)
            measurement.slabVertices.push(applyMatrix(item.world, point));
        }
      }
    }
  }
  return measurement;
}

function closestVertex(vertices: Vec3[], target: Vec3): Vec3 | null {
  let best: Vec3 | null = null;
  let bestDistance = Infinity;
  for (const vertex of vertices) {
    const distance = Math.hypot(
      vertex[0] - target[0],
      vertex[1] - target[1],
      vertex[2] - target[2],
    );
    if (distance < bestDistance) {
      bestDistance = distance;
      best = vertex;
    }
  }
  return best;
}

function triangleAreaM2(points: Array<[number, number]>): number {
  if (points.length < 3) return 0;
  const [a, b, c] = points;
  if (!a || !b || !c) return 0;
  return Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2 / 1e6;
}

function measurePoint(
  floor: FloorData["floors"][number],
  point: { id: string; feature: string; plan: [number, number] },
  measurement: FloorMeasurement,
): {
  id: string;
  feature: string;
  plan: [number, number];
  expected_model: Vec3;
  measured_model: Vec3;
  error_m: number;
} {
  const expected = planToModel(floor, point.plan);
  const [kind, id = ""] = point.feature.split(":");
  let measured: Vec3 | null = null;
  if (kind === "shelf") measured = measurement.shelves.get(id)?.position ?? null;
  else if (kind === "connector") measured = measurement.connectors.get(id)?.position ?? null;
  else if (kind === "entrance") measured = measurement.entrances.get(id)?.position ?? null;
  else if (kind === "slab") measured = closestVertex(measurement.slabVertices, expected);
  if (!measured) throw new Error(`calibration point ${point.id}: cannot measure ${point.feature}`);
  const error = Math.hypot(
    measured[0] - expected[0],
    measured[1] - expected[1],
    measured[2] - expected[2],
  );
  return {
    id: point.id,
    feature: point.feature,
    plan: point.plan,
    expected_model: expected.map((value) => round(value)) as Vec3,
    measured_model: measured.map((value) => round(value)) as Vec3,
    error_m: round(error),
  };
}

// ---------------------------------------------------------------------------
// SVG plan
// ---------------------------------------------------------------------------
const WALL_STYLE: Record<string, { color: string; opacity: number }> = {
  structural: { color: "#444444", opacity: 1 },
  partition: { color: "#666666", opacity: 1 },
  glass: { color: "#7aa6b8", opacity: 0.9 },
  facade: { color: "#8a9aa0", opacity: 0.9 },
};

export function planSvg(floor: FloorData["floors"][number]): string {
  const outline = floor.slab.outline;
  const xs = outline.map((point) => point[0]);
  const ys = outline.map((point) => point[1]);
  const margin = 2500;
  const minX = Math.min(...xs) - margin;
  const minY = Math.min(...ys) - margin;
  const width = Math.max(...xs) - Math.min(...xs) + margin * 2;
  const height = Math.max(...ys) - Math.min(...ys) + margin * 2;
  const titleSize = height * 0.018;
  const labelSize = height * 0.011;
  const lines: string[] = [];
  lines.push(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${round(minX, 0)} ${round(minY, 0)} ${round(width, 0)} ${round(height, 0)}" width="1400" height="${round((1400 * height) / width, 0)}" role="img" aria-label="${floor.name}平面图">`,
  );
  lines.push(
    `<rect x="${round(minX, 0)}" y="${round(minY, 0)}" width="${round(width, 0)}" height="${round(height, 0)}" fill="#fbfaf6"/>`,
  );
  lines.push(
    `<polygon points="${outline.map((point) => `${round(point[0], 0)},${round(point[1], 0)}`).join(" ")}" fill="#ffffff" stroke="#9a9a9a" stroke-width="${round(height * 0.002, 0)}"/>`,
  );

  const atrium = (floor as any).details?.atrium;
  if (atrium) {
    lines.push(
      `<circle cx="${round(atrium.center[0], 0)}" cy="${round(atrium.center[1], 0)}" r="${round(atrium.radius_mm, 0)}" fill="#eef3f6" stroke="#7aa6b8" stroke-width="${round(height * 0.0025, 0)}" stroke-dasharray="${round(height * 0.012, 0)} ${round(height * 0.008, 0)}"/>`,
    );
    lines.push(
      `<text x="${round(atrium.center[0], 0)}" y="${round(atrium.center[1], 0)}" font-size="${round(labelSize * 1.1, 0)}" text-anchor="middle" fill="#5b7f90">中庭上空</text>`,
    );
  }

  const hall = (floor as any).details?.atrium_hall;
  if (hall) {
    const hx = hall.center[0];
    const hy = hall.center[1];
    const hr = hall.radius_mm;
    const ht = hall.wall_thickness_mm;
    const stroke = round(height * 0.0012, 0);
    lines.push(
      `<circle cx="${hx}" cy="${hy}" r="${round(hr + ht / 2, 0)}" fill="none" stroke="#9c9c9c" stroke-width="${round(ht, 0)}"/>`,
    );
    for (let k = 0; k < hall.bays; k++) {
      const bearing = hall.pier_start_bearing_deg + (360 / hall.bays) * k;
      const a = ((bearing - 90) * Math.PI) / 180;
      const px = hx + (hr + ht / 2) * Math.cos(a);
      const py = hy + (hr + ht / 2) * Math.sin(a);
      lines.push(
        `<circle cx="${round(px, 0)}" cy="${round(py, 0)}" r="${round(hall.pier_width_mm / 2, 0)}" fill="#b5b5b5" stroke="none"/>`,
      );
    }
    const inlayRings: number[] = hall.inlay_rings_mm ?? [3100, 6475, 9850];
    const extraRings: number[] = hall.extra_rings_mm ?? [];
    for (const rr of [...inlayRings, ...extraRings]) {
      lines.push(
        `<circle cx="${hx}" cy="${hy}" r="${rr}" fill="none" stroke="#8c7f70" stroke-width="${round(height * 0.0008, 0)}"/>`,
      );
    }
    lines.push(
      `<circle cx="${hx}" cy="${hy}" r="${hall.platform.lower_radius_mm}" fill="#d8bb92" stroke="#8a5a2b" stroke-width="${stroke}"/>`,
    );
    lines.push(
      `<circle cx="${hx}" cy="${hy}" r="${hall.platform.upper_radius_mm}" fill="#c9a878" stroke="#7b4a2d" stroke-width="${stroke}"/>`,
    );
    const boat = hall.boat;
    lines.push(
      `<ellipse cx="${hx}" cy="${hy}" rx="${round(boat.loa_mm / 2, 0)}" ry="${round(boat.beam_mm / 2, 0)}" transform="rotate(${round(boat.bearing_deg - 90, 2)} ${hx} ${hy})" fill="#3a2a20" stroke="#1f1712" stroke-width="${stroke}"/>`,
    );
    for (let k = 0; k < hall.open_books.count; k++) {
      const b = hall.open_books.bearing_start_deg + (360 / hall.open_books.count) * k;
      const a = ((b - 90) * Math.PI) / 180;
      const px = hx + hall.open_books.radius_mm * Math.cos(a);
      const py = hy + hall.open_books.radius_mm * Math.sin(a);
      lines.push(
        `<rect x="${round(px - 310, 0)}" y="${round(py - 220, 0)}" width="620" height="440" fill="#f4eee0" stroke="#8a7f6a" stroke-width="${stroke}" transform="rotate(${round(-b, 2)} ${round(px, 0)} ${round(py, 0)})"/>`,
      );
    }
    for (const desk of (floor as any).details?.arc_desks ?? []) {
      const arc = desk.arc;
      const r = arc.radius_m * 1000;
      const d = desk.depth_m * 1000;
      const steps = Math.max(6, Math.round(Math.abs(arc.span_deg) / 4));
      const pts: string[] = [];
      for (let i = 0; i <= steps; i++) {
        const a = ((arc.start_deg + (arc.span_deg * i) / steps) * Math.PI) / 180;
        pts.push(
          `${round(arc.center[0] + r * Math.cos(a), 0)},${round(arc.center[1] + r * Math.sin(a), 0)}`,
        );
      }
      for (let i = steps; i >= 0; i--) {
        const a = ((arc.start_deg + (arc.span_deg * i) / steps) * Math.PI) / 180;
        pts.push(
          `${round(arc.center[0] + (r - d) * Math.cos(a), 0)},${round(arc.center[1] + (r - d) * Math.sin(a), 0)}`,
        );
      }
      lines.push(
        `<polygon points="${pts.join(" ")}" fill="#e6d3b8" stroke="#a07850" stroke-width="${stroke}"/>`,
      );
      for (let k = 0; k < desk.seats; k++) {
        const a = ((arc.start_deg + (arc.span_deg * (k + 0.5)) / desk.seats) * Math.PI) / 180;
        const px = arc.center[0] + (r + 300) * Math.cos(a);
        const py = arc.center[1] + (r + 300) * Math.sin(a);
        lines.push(
          `<circle cx="${round(px, 0)}" cy="${round(py, 0)}" r="230" fill="#8d6a4c" stroke="none"/>`,
        );
      }
    }
  }

  for (const wall of floor.walls) {
    const style = WALL_STYLE[wall.kind] ?? { color: "#444444", opacity: 1 };
    const strokeWidth = Math.max(30, wall.thickness_m * 1000);
    const path = wall.segments
      .map(
        ([a, b]) => `M ${round(a[0], 0)} ${round(a[1], 0)} L ${round(b[0], 0)} ${round(b[1], 0)}`,
      )
      .join(" ");
    lines.push(
      `<path d="${path}" stroke="${style.color}" stroke-opacity="${style.opacity}" stroke-width="${round(strokeWidth, 0)}" stroke-linecap="square" fill="none"/>`,
    );
  }

  const shelfColors: Record<string, [string, string]> = {
    no1: ["#cfdff2", "#36608f"],
    no2: ["#d4edde", "#2f7d55"],
    no3: ["#f2dfc0", "#8a5a2b"],
    classic: ["#e8d2bc", "#7b4a2d"],
    "classic-long": ["#f2e0c4", "#9a6a3a"],
    "curved-classic": ["#ead8c6", "#a05a3a"],
    "arc-low": ["#f0dcc2", "#a8703c"],
    "arc-wall": ["#e2c9ab", "#8a5626"],
    ring: ["#e2d8f0", "#6a4b8a"],
  };
  const typeCounts = new Map<string, { name: string; count: number }>();
  for (const shelf of floor.shelves) {
    const type = shelf.type ?? "generic";
    if (!typeCounts.has(type)) typeCounts.set(type, { name: shelf.type_name ?? "书架", count: 0 });
    const bucket = typeCounts.get(type);
    if (bucket) bucket.count += 1;
    const [fill, stroke] = shelfColors[type] ?? ["#c58a4a", "#8a5a2b"];
    const length = shelf.length_m * 1000;
    const depth = shelf.depth_m * 1000;
    const cx = shelf.plan[0];
    const cy = shelf.plan[1];
    const arc = shelf.arc;
    if (arc && arc.kind === "arc") {
      const r = arc.radius_m * 1000;
      const steps = Math.max(8, Math.round(Math.abs(arc.span_deg) / 3));
      const pts: string[] = [];
      for (let i = 0; i <= steps; i++) {
        const a = ((arc.start_deg + (arc.span_deg * i) / steps) * Math.PI) / 180;
        pts.push(
          `${round(arc.center[0] + r * Math.cos(a), 0)},${round(arc.center[1] + r * Math.sin(a), 0)}`,
        );
      }
      for (let i = steps; i >= 0; i--) {
        const a = ((arc.start_deg + (arc.span_deg * i) / steps) * Math.PI) / 180;
        pts.push(
          `${round(arc.center[0] + (r - depth) * Math.cos(a), 0)},${round(arc.center[1] + (r - depth) * Math.sin(a), 0)}`,
        );
      }
      lines.push(
        `<polygon points="${pts.join(" ")}" fill="${fill}" stroke="${stroke}" stroke-width="${round(height * 0.0012, 0)}"/>`,
      );
    } else if (arc && arc.kind === "ring") {
      const r = arc.radius_m * 1000;
      const path = [
        `M ${round(cx + r + depth / 2, 0)} ${round(cy, 0)}`,
        `A ${round(r + depth / 2, 0)} ${round(r + depth / 2, 0)} 0 1 0 ${round(cx - r - depth / 2, 0)} ${round(cy, 0)}`,
        `A ${round(r + depth / 2, 0)} ${round(r + depth / 2, 0)} 0 1 0 ${round(cx + r + depth / 2, 0)} ${round(cy, 0)}`,
        `M ${round(cx + r - depth / 2, 0)} ${round(cy, 0)}`,
        `A ${round(r - depth / 2, 0)} ${round(r - depth / 2, 0)} 0 1 1 ${round(cx - r + depth / 2, 0)} ${round(cy, 0)}`,
        `A ${round(r - depth / 2, 0)} ${round(r - depth / 2, 0)} 0 1 1 ${round(cx + r - depth / 2, 0)} ${round(cy, 0)}`,
        "Z",
      ].join(" ");
      lines.push(
        `<path d="${path}" fill="${fill}" stroke="${stroke}" stroke-width="${round(height * 0.0012, 0)}" fill-rule="evenodd"/>`,
      );
    } else {
      const ang = (shelf.rotation_deg * Math.PI) / 180;
      const ux = Math.cos(ang);
      const uy = Math.sin(ang);
      const nx = -uy;
      const ny = ux;
      const corners: Array<[number, number]> = [
        [cx + (ux * length) / 2 + (nx * depth) / 2, cy + (uy * length) / 2 + (ny * depth) / 2],
        [cx + (ux * length) / 2 - (nx * depth) / 2, cy + (uy * length) / 2 - (ny * depth) / 2],
        [cx - (ux * length) / 2 - (nx * depth) / 2, cy - (uy * length) / 2 - (ny * depth) / 2],
        [cx - (ux * length) / 2 + (nx * depth) / 2, cy - (uy * length) / 2 + (ny * depth) / 2],
      ];
      lines.push(
        `<polygon points="${corners.map(([px, py]) => `${round(px, 0)},${round(py, 0)}`).join(" ")}" fill="${fill}" stroke="${stroke}" stroke-width="${round(height * 0.0012, 0)}"/>`,
      );
    }
    lines.push(
      `<text x="${round(cx, 0)}" y="${round(cy - labelSize * 0.35, 0)}" font-size="${round(labelSize * 0.85, 0)}" text-anchor="middle" fill="#4a3220" stroke="none">${shelf.shelf_id}</text>`,
    );
  }
  if (typeCounts.size > 1) {
    const legendX = minX + width * 0.44;
    const legendY = minY + titleSize * 2.1 - labelSize * 1.05;
    const icon = labelSize * 1.1;
    lines.push(
      `<text x="${round(legendX, 0)}" y="${round(legendY + labelSize, 0)}" font-size="${round(labelSize, 0)}" font-weight="bold" fill="#111111">书架类型</text>`,
    );
    let cursor = legendX + width * 0.06;
    for (const [type, info] of typeCounts.entries()) {
      const [fill, stroke] = shelfColors[type] ?? ["#c58a4a", "#8a5a2b"];
      lines.push(
        `<rect x="${round(cursor, 0)}" y="${round(legendY + labelSize * 0.5, 0)}" width="${round(icon, 0)}" height="${round(icon * 0.85, 0)}" fill="${fill}" stroke="${stroke}" stroke-width="${round(height * 0.0009, 0)}"/>`,
      );
      const text = `${info.name}×${info.count}`;
      lines.push(
        `<text x="${round(cursor + icon * 1.35, 0)}" y="${round(legendY + labelSize * 1.05, 0)}" font-size="${round(labelSize * 0.9, 0)}" fill="#222222">${text}</text>`,
      );
      cursor += icon * 1.35 + text.length * labelSize * 0.95 + labelSize * 0.9;
    }
  }

  lines.push(`<g fill="#2f7d55" stroke="#1d5c3c" stroke-width="${round(height * 0.0015, 0)}">`);
  for (const entrance of floor.entrances) {
    const w = entrance.width_m * 1000;
    lines.push(
      `<rect x="${round(entrance.plan[0] - w / 2, 0)}" y="${round(entrance.plan[1] - 150, 0)}" width="${round(w, 0)}" height="300"/>`,
    );
    lines.push(
      `<text x="${round(entrance.plan[0], 0)}" y="${round(entrance.plan[1] + labelSize * 1.4, 0)}" font-size="${round(labelSize, 0)}" text-anchor="middle" fill="#1d5c3c" stroke="none">${entrance.entrance_id}</text>`,
    );
  }
  lines.push("</g>");

  lines.push(`<g fill="#365b7a" stroke="#243f57" stroke-width="${round(height * 0.0012, 0)}">`);
  for (const connector of floor.connectors) {
    const isStair = connector.kind === "stair";
    const r = isStair ? height * 0.008 : height * 0.006;
    lines.push(
      `<circle cx="${round(connector.plan[0], 0)}" cy="${round(connector.plan[1], 0)}" r="${round(r, 0)}"/>`,
    );
    lines.push(
      `<text x="${round(connector.plan[0], 0)}" y="${round(connector.plan[1] + r * 2.2, 0)}" font-size="${round(labelSize * 0.9, 0)}" text-anchor="middle" fill="#243f57" stroke="none">${connector.connector_id.replace(`${floor.floor_id}-`, "")}</text>`,
    );
  }
  lines.push("</g>");

  lines.push(`<g fill="#222222" font-size="${round(labelSize, 0)}" text-anchor="middle">`);
  for (const area of floor.areas) {
    const areaLabel = area.area_m2 ? `${area.name} ${area.area_m2}㎡` : area.name;
    lines.push(
      `<text x="${round(area.plan[0], 0)}" y="${round(area.plan[1], 0)}">${areaLabel}</text>`,
    );
  }
  lines.push("</g>");

  lines.push(
    `<text x="${round(minX + width * 0.03, 0)}" y="${round(minY + titleSize * 1.4, 0)}" font-size="${round(titleSize, 0)}" font-weight="bold" fill="#111111">${floor.floor_id} ${floor.name}平面图</text>`,
  );
  lines.push(
    `<text x="${round(minX + width * 0.03, 0)}" y="${round(minY + titleSize * 2.1, 0)}" font-size="${round(labelSize * 0.9, 0)}" fill="#555555">模型版本 ${"eit-cad-v1"} · 单位 mm · 上北下南</text>`,
  );

  const northX = minX + width * 0.94;
  const northY = minY + height * 0.08;
  const arrow = height * 0.035;
  lines.push(
    `<g stroke="#111111" stroke-width="${round(height * 0.0025, 0)}" fill="none"><path d="M ${round(northX, 0)} ${round(northY + arrow, 0)} L ${round(northX, 0)} ${round(northY - arrow, 0)} M ${round(northX, 0)} ${round(northY - arrow, 0)} L ${round(northX - arrow * 0.4, 0)} ${round(northY - arrow * 0.4, 0)} M ${round(northX, 0)} ${round(northY - arrow, 0)} L ${round(northX + arrow * 0.4, 0)} ${round(northY - arrow * 0.4, 0)}"/></g>`,
  );
  lines.push(
    `<text x="${round(northX, 0)}" y="${round(northY - arrow * 1.5, 0)}" font-size="${round(labelSize, 0)}" text-anchor="middle" fill="#111111">N</text>`,
  );

  const scaleX = minX + width * 0.03;
  const scaleY = minY + height * 0.95;
  const tenMeters = 10000;
  lines.push(
    `<g stroke="#111111" stroke-width="${round(height * 0.002, 0)}"><path d="M ${round(scaleX, 0)} ${round(scaleY, 0)} L ${round(scaleX + tenMeters, 0)} ${round(scaleY, 0)} M ${round(scaleX, 0)} ${round(scaleY - height * 0.008, 0)} L ${round(scaleX, 0)} ${round(scaleY + height * 0.008, 0)} M ${round(scaleX + tenMeters, 0)} ${round(scaleY - height * 0.008, 0)} L ${round(scaleX + tenMeters, 0)} ${round(scaleY + height * 0.008, 0)}"/></g>`,
  );
  lines.push(
    `<text x="${round(scaleX + tenMeters / 2, 0)}" y="${round(scaleY + labelSize * 1.6, 0)}" font-size="${round(labelSize, 0)}" text-anchor="middle" fill="#111111">10 m</text>`,
  );
  lines.push("</svg>");
  return `${lines.join("\n")}\n`;
}

// ---------------------------------------------------------------------------
// Manifest
// ---------------------------------------------------------------------------
export function manifestFor(data: FloorData): any {
  const floors = FLOOR_IDS.map((floorId) => {
    const floor = floorOf(data, floorId);
    const glbPath = `${PUBLIC_DIR}/floor-${floorId.toLowerCase()}.glb`;
    if (!existsSync(glbPath)) throw new Error(`missing ${glbPath}`);
    const glb = parseGlb(glbPath);
    const measurement = measureFloor(glb, floorId);
    const floorNode = measurement.floorNodePath;
    const outline = floor.slab.outline;
    const xs = outline.map((point) => point[0]);
    const ys = outline.map((point) => point[1]);
    const minX = Math.min(...xs) - 2500;
    const minY = Math.min(...ys) - 2500;
    const width = Math.max(...xs) - Math.min(...xs) + 5000;
    const height = Math.max(...ys) - Math.min(...ys) + 5000;
    const calibrationPoints = floor.calibration.points.map((point) =>
      measurePoint(floor, point, measurement),
    );
    const planPoints = calibrationPoints.map((point) => point.plan);
    const area = triangleAreaM2(planPoints);
    return {
      floor_id: floorId,
      name: floor.name,
      elevation_m: floor.elevation_m,
      glb_url: `./floor-${floorId.toLowerCase()}.glb`,
      plan: {
        image_url: `./floor-${floorId.toLowerCase()}.plan.svg`,
        view_box: [round(minX, 0), round(minY, 0), round(width, 0), round(height, 0)],
        units: "mm",
        north: "up",
      },
      transform: {
        plan_origin: floor.transform.plan_origin,
        meters_per_unit: floor.transform.meters_per_unit,
        rotation_deg: floor.transform.rotation_deg,
        axes: floor.transform.axes,
      },
      shelves: floor.shelves.map((shelf) => ({
        shelf_id: shelf.shelf_id,
        section: shelf.section,
        type: shelf.type,
        type_name: shelf.type_name,
        tiers: shelf.tiers,
        double_sided: shelf.double_sided,
        arc: shelf.arc,
        node:
          measurement.shelves.get(shelf.shelf_id)?.path ?? `${floorId}/Shelves/${shelf.shelf_id}`,
        plan: shelf.plan,
        model: planToModel(floor, shelf.plan),
        length_m: shelf.length_m,
        depth_m: shelf.depth_m,
        bays: shelf.bays,
        rotation_deg: shelf.rotation_deg,
      })),
      entrances: floor.entrances.map((entrance) => ({
        entrance_id: entrance.entrance_id,
        kind: entrance.kind,
        node: measurement.entrances.get(entrance.entrance_id)?.path ?? null,
        plan: entrance.plan,
        model: planToModel(floor, entrance.plan),
        width_m: entrance.width_m,
      })),
      connectors: floor.connectors.map((connector) => ({
        connector_id: connector.connector_id,
        kind: connector.kind,
        label: connector.label,
        node: measurement.connectors.get(connector.connector_id)?.path ?? null,
        plan: connector.plan,
        model: planToModel(floor, connector.plan),
      })),
      areas: floor.areas,
      calibration: {
        tolerance_m: floor.calibration.tolerance_m,
        method:
          "从优化后 GLB 的可拾取节点与楼板网格回算三维位置，与二维底图变换比较；实馆现场复核待外部条件。",
        control_area_m2: round(area),
        points: calibrationPoints,
      },
      source: {
        dwg: floor.source.dwg,
        plan_bbox_mm: floor.source.plan_bbox_mm,
        raw_entities: floor.source.raw_entities,
      },
      floor_node: floorNode,
    };
  });
  return {
    building_id: data.asset.building_id,
    model_version: data.asset.model_version,
    units: "m",
    up_axis: "Y",
    plan_units: "mm",
    generated_from: DATA_PATH,
    created: data.asset.created,
    source: data.asset.source,
    floors,
  };
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------
export interface ValidationResult {
  ok: boolean;
  errors: string[];
  warnings: string[];
  report: any[];
}

export function validateAsset(data: FloorData, manifest: any): ValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];
  const report: any[] = [];
  if (manifest.model_version !== data.asset.model_version)
    errors.push(
      `manifest model_version mismatch: ${manifest.model_version} != ${data.asset.model_version}`,
    );
  for (const floorId of FLOOR_IDS) {
    const floor = floorOf(data, floorId);
    const entry = (manifest.floors ?? []).find((item: any) => item.floor_id === floorId);
    if (!entry) {
      errors.push(`${floorId}: missing manifest floor`);
      continue;
    }
    const glbPath = `${PUBLIC_DIR}/floor-${floorId.toLowerCase()}.glb`;
    const svgPath = `${PUBLIC_DIR}/floor-${floorId.toLowerCase()}.plan.svg`;
    if (!existsSync(glbPath)) {
      errors.push(`${floorId}: missing GLB ${glbPath}`);
      continue;
    }
    if (!existsSync(svgPath)) errors.push(`${floorId}: missing plan SVG ${svgPath}`);
    if (entry.elevation_m !== floor.elevation_m) errors.push(`${floorId}: elevation mismatch`);
    if (entry.plan.units !== "mm") errors.push(`${floorId}: plan units must be mm`);
    const glb = parseGlb(glbPath);
    const measurement = measureFloor(glb, floorId);
    if (measurement.floorNodePath == null) errors.push(`${floorId}: GLB has no floor node`);
    if (measurement.rootModelVersion !== manifest.model_version)
      errors.push(
        `${floorId}: GLB model_version ${measurement.rootModelVersion} != ${manifest.model_version}`,
      );
    if (measurement.duplicateShelfIds.length)
      errors.push(`${floorId}: duplicate shelf IDs ${measurement.duplicateShelfIds.join(", ")}`);
    if (measurement.duplicateConnectorIds.length)
      errors.push(
        `${floorId}: duplicate connector IDs ${measurement.duplicateConnectorIds.join(", ")}`,
      );
    if (measurement.duplicateEntranceIds.length)
      errors.push(
        `${floorId}: duplicate entrance IDs ${measurement.duplicateEntranceIds.join(", ")}`,
      );
    if (measurement.crossFloorShelves.length)
      errors.push(`${floorId}: shelves on wrong floor ${measurement.crossFloorShelves.join(", ")}`);
    if (measurement.crossFloorConnectors.length)
      errors.push(
        `${floorId}: connectors on wrong floor ${measurement.crossFloorConnectors.join(", ")}`,
      );
    if (measurement.crossFloorEntrances.length)
      errors.push(
        `${floorId}: entrances on wrong floor ${measurement.crossFloorEntrances.join(", ")}`,
      );

    const declaredShelves: any[] = entry.shelves ?? [];
    if (new Set(declaredShelves.map((shelf) => shelf.shelf_id)).size !== declaredShelves.length)
      errors.push(`${floorId}: manifest contains duplicate shelf IDs`);
    if (declaredShelves.length !== measurement.shelves.size)
      errors.push(
        `${floorId}: shelf count ${measurement.shelves.size} != manifest ${declaredShelves.length}`,
      );
    const tolerance = entry.calibration?.tolerance_m ?? 0.05;
    for (const shelf of declaredShelves) {
      const measured = measurement.shelves.get(shelf.shelf_id);
      if (!measured) {
        errors.push(`${floorId}: shelf ${shelf.shelf_id} missing from GLB`);
        continue;
      }
      if (!measured.hasMesh) errors.push(`${floorId}: shelf ${shelf.shelf_id} has no mesh`);
      if (measured.path !== shelf.node)
        warnings.push(
          `${floorId}: shelf ${shelf.shelf_id} node path ${measured.path} != manifest ${shelf.node}`,
        );
      const distance = Math.hypot(
        measured.position[0] - shelf.model[0],
        measured.position[1] - shelf.model[1],
        measured.position[2] - shelf.model[2],
      );
      if (distance > tolerance)
        errors.push(
          `${floorId}: shelf ${shelf.shelf_id} position error ${round(distance)} > ${tolerance}`,
        );
      const plan = modelToPlan(floor, measured.position);
      const planError = Math.hypot(plan[0] - shelf.plan[0], plan[1] - shelf.plan[1]);
      if (planError > tolerance / floor.transform.meters_per_unit)
        errors.push(
          `${floorId}: shelf ${shelf.shelf_id} plan round-trip error ${round(planError)} mm`,
        );
    }
    for (const entrance of entry.entrances ?? []) {
      const measured = measurement.entrances.get(entrance.entrance_id);
      if (!measured) errors.push(`${floorId}: entrance ${entrance.entrance_id} missing from GLB`);
      else if (!measured.hasMesh)
        errors.push(`${floorId}: entrance ${entrance.entrance_id} has no mesh`);
    }
    for (const connector of entry.connectors ?? []) {
      const measured = measurement.connectors.get(connector.connector_id);
      if (!measured)
        errors.push(`${floorId}: connector ${connector.connector_id} missing from GLB`);
      else if (!measured.hasMesh)
        errors.push(`${floorId}: connector ${connector.connector_id} has no mesh`);
    }

    const points: any[] = entry.calibration?.points ?? [];
    if (points.length < 3) errors.push(`${floorId}: calibration needs at least 3 points`);
    const measuredPoints = points.map((point) => {
      try {
        return measurePoint(
          floor,
          { id: point.id, feature: point.feature, plan: point.plan },
          measurement,
        );
      } catch (error) {
        errors.push(`${floorId}: ${(error as Error).message}`);
        return null;
      }
    });
    const validPoints = measuredPoints.filter(
      (point): point is NonNullable<typeof point> => point != null,
    );
    if (validPoints.length >= 3 && triangleAreaM2(validPoints.map((point) => point.plan)) < 0.5)
      errors.push(`${floorId}: calibration points are collinear`);
    for (const point of validPoints) {
      if (point.error_m > tolerance)
        errors.push(`${floorId}: calibration ${point.id} error ${point.error_m} > ${tolerance}`);
    }
    report.push({
      floor_id: floorId,
      node_path: measurement.floorNodePath,
      shelves: measurement.shelves.size,
      entrances: measurement.entrances.size,
      connectors: measurement.connectors.size,
      calibration: validPoints.map((point) => ({ id: point.id, error_m: point.error_m })),
    });
  }
  return { ok: errors.length === 0, errors, warnings, report };
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------
function writePlans(data: FloorData) {
  for (const floorId of FLOOR_IDS) {
    const floor = floorOf(data, floorId);
    writeFileSync(`${PUBLIC_DIR}/floor-${floorId.toLowerCase()}.plan.svg`, planSvg(floor));
    console.log(`wrote ${PUBLIC_DIR}/floor-${floorId.toLowerCase()}.plan.svg`);
  }
}

function writeManifest(data: FloorData) {
  const manifest = manifestFor(data);
  writeFileSync(`${PUBLIC_DIR}/manifest.json`, `${JSON.stringify(manifest, null, 2)}\n`);
  console.log(`wrote ${PUBLIC_DIR}/manifest.json`);
}

function command() {
  const mode = process.argv[2] ?? "verify";
  const data = loadData();
  if (mode === "plan") {
    writePlans(data);
    return;
  }
  if (mode === "manifest") {
    writeManifest(data);
    return;
  }
  if (mode === "generate") {
    writePlans(data);
    writeManifest(data);
    return;
  }
  if (mode !== "verify") throw new Error(`unknown command ${mode}`);
  if (!existsSync(`${PUBLIC_DIR}/manifest.json`))
    throw new Error("manifest.json is missing; run `manifest` first");
  const manifest = JSON.parse(readFileSync(`${PUBLIC_DIR}/manifest.json`, "utf8"));
  const result = validateAsset(data, manifest);
  for (const item of result.report) {
    const calibration = item.calibration
      .map((point: any) => `${point.id}=${point.error_m}m`)
      .join(" ");
    console.log(
      `${item.floor_id}: shelves=${item.shelves} entrances=${item.entrances} connectors=${item.connectors} ${calibration}`,
    );
  }
  for (const warning of result.warnings) console.warn(`warning: ${warning}`);
  if (!result.ok) {
    for (const error of result.errors) console.error(`error: ${error}`);
    process.exitCode = 1;
    return;
  }
  console.log("floor assets OK");
}

const isMainModule =
  (import.meta as any).main === true ||
  (typeof process.argv[1] === "string" && import.meta.url === pathToFileURL(process.argv[1]).href);
if (isMainModule) command();
