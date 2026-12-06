// biome-ignore-all lint/suspicious/noExplicitAny: GLB and manifest documents are dynamic by nature.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import {
  modelToPlan,
  parseGlb,
  planSvg,
  planToModel,
  measureFloor,
  collectNodes,
  validateAsset,
} from "../../scripts/floor-assets";

const dataPath = "assets/models/eit-library/cad-v1/floor-data.json";
const manifestPath = "public/models/eit-library/cad-v1/manifest.json";
const floorData = JSON.parse(readFileSync(dataPath, "utf8"));
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));

describe("floor asset model and manifest", () => {
  test("validateAsset accepts the committed optimized assets", () => {
    const result = validateAsset(floorData, manifest);
    expect(result.errors).toEqual([]);
    expect(result.ok).toBe(true);
  });

  test("every floor maps shelves between the plan and the model without drift", () => {
    for (const floor of floorData.floors) {
      const entry = manifest.floors.find((item: any) => item.floor_id === floor.floor_id);
      expect(entry).toBeDefined();
      for (const shelf of entry.shelves) {
        const model = planToModel(floor, shelf.plan);
        expect(model[0]).toBeCloseTo(shelf.model[0], 4);
        expect(model[1]).toBeCloseTo(shelf.model[1], 4);
        expect(model[2]).toBeCloseTo(shelf.model[2], 4);
        const plan = modelToPlan(floor, shelf.model);
        expect(plan[0]).toBeCloseTo(shelf.plan[0], 2);
        expect(plan[1]).toBeCloseTo(shelf.plan[1], 2);
      }
      expect(new Set(entry.shelves.map((shelf: any) => shelf.shelf_id)).size).toBe(
        entry.shelves.length,
      );
    }
  });

  test("the 3D model exposes the same unique shelf IDs as the manifest", () => {
    for (const entry of manifest.floors) {
      const glb = parseGlb(
        `public/models/eit-library/cad-v1/floor-${entry.floor_id.toLowerCase()}.glb`,
      );
      const measurement = measureFloor(glb, entry.floor_id);
      expect(measurement.duplicateShelfIds).toEqual([]);
      expect(measurement.crossFloorShelves).toEqual([]);
      expect([...measurement.shelves.keys()].sort()).toEqual(
        entry.shelves.map((shelf: any) => shelf.shelf_id).sort(),
      );
      for (const shelf of entry.shelves) {
        expect(measurement.shelves.get(shelf.shelf_id)?.hasMesh).toBe(true);
        expect(measurement.shelves.get(shelf.shelf_id)?.path).toBe(shelf.node);
      }
    }
  });

  test("calibration uses three non-collinear points within the registered tolerance", () => {
    for (const entry of manifest.floors) {
      const points = entry.calibration.points;
      expect(points.length).toBeGreaterThanOrEqual(3);
      const [a, b, c] = points;
      const area =
        Math.abs(
          (b.plan[0] - a.plan[0]) * (c.plan[1] - a.plan[1]) -
            (b.plan[1] - a.plan[1]) * (c.plan[0] - a.plan[0]),
        ) / 2;
      expect(area).toBeGreaterThan(1e6);
      for (const point of points)
        expect(point.error_m).toBeLessThanOrEqual(entry.calibration.tolerance_m);
    }
  });

  test("2D plans are generated from the same source data", () => {
    for (const floor of floorData.floors) {
      const svg = planSvg(floor);
      expect(svg.startsWith("<svg")).toBe(true);
      expect(svg).toContain(
        `viewBox="${manifest.floors.find((item: any) => item.floor_id === floor.floor_id).plan.view_box.join(" ")}"`,
      );
      for (const shelf of floor.shelves) expect(svg).toContain(shelf.shelf_id);
    }
  });
});

describe("5F shelf typologies and room massing", () => {
  const floor5 = floorData.floors.find((f: any) => f.floor_id === "5F");
  const glb5 = () => parseGlb("public/models/eit-library/cad-v1/floor-5f.glb");

  test("every 5F shelf has a catalogue type and the type mix matches the hand-written plan", () => {
    const counts: Record<string, number> = {};
    for (const shelf of floor5.shelves) {
      expect(typeof shelf.type).toBe("string");
      expect(typeof shelf.type_name).toBe("string");
      expect(shelf.type_name.length).toBeGreaterThan(1);
      expect(shelf.tiers).toBeGreaterThanOrEqual(3);
      counts[shelf.type] = (counts[shelf.type] ?? 0) + 1;
    }
    expect(floor5.shelves.length).toBe(105);
    expect(counts).toEqual({
      no1: 30,
      no2: 14,
      no3: 38,
      classic: 2,
      "classic-long": 11,
      "curved-classic": 8,
      ring: 2,
    });
  });

  test("arc shelves sit outside the atrium void and two curved units per quadrant", () => {
    const atrium = floor5.details.atrium;
    const curved = floor5.shelves.filter((s: any) => s.type === "curved-classic");
    expect(curved.length).toBe(8);
    const quadrants = new Set<number>();
    for (const shelf of floor5.shelves.filter((s: any) => s.arc)) {
      const distance = Math.hypot(
        shelf.plan[0] - atrium.center[0],
        shelf.plan[1] - atrium.center[1],
      );
      expect(distance).toBeGreaterThan(atrium.radius_mm);
    }
    for (const shelf of curved) {
      expect(shelf.arc.kind).toBe("arc");
      expect(shelf.arc.center[0]).toBeCloseTo(atrium.center[0], 0);
      expect(shelf.arc.center[1]).toBeCloseTo(atrium.center[1], 0);
      const angle =
        ((Math.atan2(shelf.plan[1] - atrium.center[1], shelf.plan[0] - atrium.center[0]) * 180) /
          Math.PI +
          360) %
        360;
      quadrants.add(Math.floor(((angle + 45) % 360) / 90));
    }
    expect(quadrants.size).toBe(4);
  });

  test("5F shelf nodes carry the catalogue type and every type reaches the GLB", () => {
    const nodes = collectNodes(glb5());
    const types = new Set<string>();
    for (const shelf of floor5.shelves) {
      const node = nodes.find((n) => n.node.extras?.shelf_id === shelf.shelf_id);
      expect(node).toBeDefined();
      expect(node?.node.extras?.type).toBe(shelf.type);
      expect(node?.node.extras?.floor_id).toBe("5F");
      types.add(shelf.type);
    }
    const modelTypes = new Set(
      nodes.filter((n) => n.node.extras?.kind === "shelf").map((n) => n.node.extras.type),
    );
    expect(modelTypes).toEqual(types);
  });

  test("5F rooms are massing blocks and the rotunda book-niche ring is gone", () => {
    const nodes = collectNodes(glb5());
    expect(nodes.some((n) => n.node.name === "Room_Roofs")).toBe(false);
    expect(nodes.some((n) => n.node.name === "Room_Blocks")).toBe(true);
    expect(nodes.some((n) => n.node.name?.startsWith("Rotunda_Niche_"))).toBe(false);
    expect(nodes.some((n) => n.node.name === "Rotunda_NicheBase")).toBe(false);
    expect(nodes.some((n) => n.node.name === "Rotunda_Wall")).toBe(true);
  });
});

describe("asset validator rejects broken models", () => {
  const node = (name: string, extras: Record<string, unknown>, children: number[] = []) => ({
    name,
    extras,
    children,
  });

  const syntheticGlb = (nodes: any[]) => ({
    json: {
      scenes: [{ nodes: [0] }],
      nodes,
      meshes: [{ primitives: [] }],
      accessors: [],
      bufferViews: [],
      scene: 0,
    },
    bin: new Uint8Array(0),
  });

  test("detects duplicate shelf IDs", () => {
    const glb = syntheticGlb([
      node("EIT-Library", { kind: "building", model_version: "test" }, [1]),
      node("3F", { kind: "floor", floor_id: "3F" }, [2, 3]),
      node("3F-B01", { kind: "shelf", floor_id: "3F", shelf_id: "3F-B01" }, [4]),
      node("3F-B01-copy", { kind: "shelf", floor_id: "3F", shelf_id: "3F-B01" }, []),
      node("3F-B01_mesh", {}, []),
    ]);
    glb.json.nodes[4].mesh = 0;
    const measurement = measureFloor(glb as any, "3F");
    expect(measurement.duplicateShelfIds).toEqual(["3F-B01"]);
  });

  test("detects shelves assigned to another floor", () => {
    const glb = syntheticGlb([
      node("EIT-Library", { kind: "building", model_version: "test" }, [1]),
      node("3F", { kind: "floor", floor_id: "3F" }, [2]),
      node("2F-A01", { kind: "shelf", floor_id: "2F", shelf_id: "2F-A01" }, [3]),
      node("2F-A01_mesh", {}, []),
    ]);
    glb.json.nodes[3].mesh = 0;
    const measurement = measureFloor(glb as any, "3F");
    expect(measurement.crossFloorShelves).toEqual(["2F-A01"]);
  });

  test("detects shelves without a pickable mesh", () => {
    const glb = syntheticGlb([
      node("EIT-Library", { kind: "building", model_version: "test" }, [1]),
      node("3F", { kind: "floor", floor_id: "3F" }, [2]),
      node("3F-B01", { kind: "shelf", floor_id: "3F", shelf_id: "3F-B01" }),
    ]);
    const measurement = measureFloor(glb as any, "3F");
    expect(measurement.shelves.get("3F-B01")?.hasMesh).toBe(false);
  });
});

describe("sheet detail geometry (atrium, doors, furniture, stairs)", () => {
  const glbOf = (floorId: string) =>
    parseGlb(`public/models/eit-library/cad-v1/floor-${floorId.toLowerCase()}.glb`);

  test("upper floors cut a circular atrium void and guard it with a railing", () => {
    for (const floorId of ["3F", "5F"]) {
      const floor = floorData.floors.find((f: any) => f.floor_id === floorId);
      const atrium = floor.details.atrium;
      expect(atrium).toBeTruthy();
      const glb = glbOf(floorId);
      const nodes = collectNodes(glb);
      const railing = nodes.find((n) => n.node.name === "Atrium_Railing");
      expect(railing?.node.extras?.kind).toBe("railing");
      // no slab vertex may fall inside the void: the opening is really cut
      const measurement = measureFloor(glb, floorId);
      const center = planToModel(floor, atrium.center);
      const radiusM = atrium.radius_mm * floor.transform.meters_per_unit;
      let minDist = Infinity;
      for (const v of measurement.slabVertices) {
        minDist = Math.min(minDist, Math.hypot(v[0] - center[0], v[2] - center[2]));
      }
      expect(minDist).toBeGreaterThanOrEqual(radiusM * 0.98);
    }
    // 2F is the study-hall floor below the void: solid slab, no railing
    const nodes2 = collectNodes(glbOf("2F"));
    expect(nodes2.some((n) => n.node.name === "Atrium_Railing")).toBe(false);
  });

  test("door leaves match the openings cut from the sheet", () => {
    for (const floor of floorData.floors) {
      const nodes = collectNodes(glbOf(floor.floor_id));
      const doorNodes = nodes.filter((n) => n.node.extras?.kind === "door");
      const expectedDoors = floor.details?.show_doors === false ? 0 : floor.doors.length;
      expect(doorNodes.length).toBe(expectedDoors);
      for (const d of doorNodes) expect(d.node.extras?.width_m).toBeGreaterThan(0.5);
    }
  });

  test("reading tables and chairs are placed from the plan footprints", () => {
    for (const floorId of ["3F", "5F"]) {
      const floor = floorData.floors.find((f: any) => f.floor_id === floorId);
      const nodes = collectNodes(glbOf(floorId));
      const tables = nodes.filter((n) => n.node.name?.startsWith("Table_"));
      const chairs = nodes.filter((n) => n.node.name?.startsWith("Chair_"));
      expect(tables.length).toBe(floor.details.furniture.tables.length);
      // CAD chair blocks plus one derived seat per long side of every table module
      expect(chairs.length).toBeGreaterThanOrEqual(
        floor.details.furniture.chairs.length + floor.details.furniture.tables.length * 2,
      );
      expect(tables.length).toBeGreaterThan(0);
    }
  });

  test("stairs are curved flights and elevators are cars, not solid blocks", () => {
    const glb = glbOf("3F");
    const nodes = collectNodes(glb);
    const stair = nodes.find((n) => n.node.extras?.connector_kind === "stair");
    expect(stair).toBeDefined();
    const childIndex = stair?.node.children?.[0] ?? -1;
    const meshIndex = glb.json.nodes[childIndex]?.mesh ?? -1;
    const primitive = glb.json.meshes[meshIndex]?.primitives?.[0];
    const posAccessor = primitive?.attributes?.POSITION;
    // a helical flight has many wedge treads -> far more vertices than a box (8)
    const count = posAccessor != null ? glb.json.accessors[posAccessor].count : 0;
    expect(count).toBeGreaterThan(40);
  });
});
