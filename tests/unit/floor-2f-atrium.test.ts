// biome-ignore-all lint/suspicious/noExplicitAny: GLB and floor-data documents are dynamic by nature.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { collectNodes, measureFloor, parseGlb } from "../../scripts/floor-assets";

const data = JSON.parse(readFileSync("assets/models/eit-library/cad-v1/floor-data.json", "utf8"));
const floor2 = data.floors.find((f: any) => f.floor_id === "2F");
const hall = floor2.details.atrium_hall;
const outer = hall.outer_ring;
const [ringA, ringB, ringC] = hall.inlay_rings_mm as [number, number, number];
const [corridorA, corridorB] = hall.extra_rings_mm as [number, number];
const glb = () => parseGlb("public/models/eit-library/cad-v1/floor-2f.glb");

const bearing = (shelf: any) => {
  const [px, py] = shelf.plan;
  return ((Math.atan2(px - hall.center[0], hall.center[1] - py) * 180) / Math.PI + 360) % 360;
};
const radiusOf = (shelf: any) =>
  Math.hypot(shelf.plan[0] - hall.center[0], shelf.plan[1] - hall.center[1]) / 1000;

describe("2F atrium study hall", () => {
  test("three equal ring zones, four arcade rings and a wall ring", () => {
    expect(hall.kind).toBe("atrium-hall");
    expect(hall.bays).toBe(20);
    expect(hall.pier_start_bearing_deg).toBe(9);
    expect(hall.radius_mm).toBe(10500);
    expect(hall.floor_radius_mm).toBe(14350);
    expect(hall.inlay_rings_mm).toEqual([3100, 6475, 9850]);
    // the two stone gaps must be equal
    expect(ringB - ringA).toBeCloseTo(ringC - ringB, 3);
    // two extra bands frame the corridor: outside ring 3, inside ring 4
    expect(hall.extra_rings_mm.length).toBe(2);
    expect(corridorA).toBeGreaterThan(hall.radius_mm + hall.wall_thickness_mm);
    expect(corridorB).toBeLessThan(outer.r_inner_mm);
    expect(corridorA).toBeLessThan(corridorB);
    expect(floor2.shelves.length).toBe(32);

    const counts: Record<string, number> = {};
    for (const shelf of floor2.shelves) counts[shelf.type] = (counts[shelf.type] ?? 0) + 1;
    expect(counts).toEqual({ "arc-low": 24, "arc-wall": 8 });

    const byRing = (prefix: string) =>
      floor2.shelves.filter((s: any) => s.shelf_id.startsWith(prefix));
    expect(byRing("2F-R1-").length).toBe(4);
    expect(byRing("2F-R2-").length).toBe(8);
    expect(byRing("2F-R3-").length).toBe(12);
    expect(byRing("2F-W1-").length).toBe(8);
    for (const shelf of byRing("2F-R1-")) {
      expect(shelf.bays).toBe(6);
      expect(shelf.tiers).toBe(3);
    }
    for (const shelf of byRing("2F-R2-")) {
      expect(shelf.bays).toBe(4);
      expect(shelf.tiers).toBe(3);
    }
    for (const shelf of byRing("2F-R3-")) {
      expect(shelf.bays).toBe(2);
      expect(shelf.tiers).toBe(2);
    }
    for (const shelf of byRing("2F-W1-")) {
      expect(shelf.tiers).toBe(6);
      const north = Math.min(bearing(shelf), 360 - bearing(shelf)) < 35;
      expect(shelf.bays).toBe(north ? 2 : 4);
    }
  });

  test("ring assemblies sit in the middle of the two ring zones", () => {
    const assembly = (shelfBack: number) => {
      const shelfFront = shelfBack - 0.45;
      const chairOuter = shelfBack + 0.01 + 0.6 + 0.12 + 0.44;
      return (shelfFront + chairOuter) / 2;
    };
    const ring1Back = radiusOf(floor2.shelves.find((s: any) => s.shelf_id === "2F-R1-01"));
    const ring2Back = radiusOf(floor2.shelves.find((s: any) => s.shelf_id === "2F-R2-01"));
    expect(assembly(ring1Back)).toBeCloseTo((ringA + ringB) / 2000, 2);
    expect(assembly(ring2Back)).toBeCloseTo((ringB + ringC) / 2000, 2);
    // ring 3 has no desks and sits in the arcade niches, under the arches
    const ring3 = floor2.shelves.filter((s: any) => s.shelf_id.startsWith("2F-R3-"));
    for (const shelf of ring3) expect(radiusOf(shelf)).toBeCloseTo(10.85, 2);
    expect(floor2.details.arc_desks.filter((d: any) => d.desk_id.startsWith("2F-D3-")).length).toBe(
      0,
    );

    for (const shelf of floor2.shelves) {
      expect(shelf.arc.kind).toBe("arc");
      expect(shelf.arc.facing).toBe("inward");
      expect(shelf.arc.center[0]).toBe(hall.center[0]);
      expect(shelf.arc.center[1]).toBe(hall.center[1]);
      const expectedSpan = (shelf.length_m / shelf.arc.radius_m) * (180 / Math.PI);
      expect(shelf.arc.span_deg).toBeCloseTo(expectedSpan, 2);
      expect(radiusOf(shelf)).toBeCloseTo(shelf.arc.radius_m, 3);
    }
    for (const shelf of floor2.shelves.filter((s: any) => s.shelf_id.startsWith("2F-R1-"))) {
      const delta = Math.min(
        ...[45, 135, 225, 315].map((d) => Math.abs(((bearing(shelf) - d + 540) % 360) - 180)),
      );
      expect(delta).toBeLessThan(0.01);
    }
  });

  test("ring 3 uses twelve bay centres under the arcade arches", () => {
    const bearings = floor2.shelves
      .filter((s: any) => s.shelf_id.startsWith("2F-R3-"))
      .map((s: any) => Math.round(bearing(s)));
    expect(bearings.sort((a: number, b: number) => a - b)).toEqual([
      36, 54, 72, 126, 144, 162, 216, 234, 252, 288, 306, 324,
    ]);
    // each is an 18-degree arch bay centre (0/18/36/...)
    for (const b of bearings) expect(b % 18).toBe(0);
  });

  test("one curved desk per case: 6 seats on ring 1, 4 seats on ring 2", () => {
    expect(floor2.details.arc_desks.length).toBe(12);
    for (const desk of floor2.details.arc_desks) {
      expect(desk.depth_m).toBeCloseTo(0.6, 3);
      expect(desk.arc.center[0]).toBe(hall.center[0]);
      expect(desk.arc.center[1]).toBe(hall.center[1]);
    }
    const ring1 = floor2.details.arc_desks.filter((d: any) => d.desk_id.startsWith("2F-D1-"));
    const ring2 = floor2.details.arc_desks.filter((d: any) => d.desk_id.startsWith("2F-D2-"));
    expect(ring1.length).toBe(4);
    expect(ring2.length).toBe(8);
    for (const desk of ring1) expect(desk.seats).toBe(6);
    for (const desk of ring2) expect(desk.seats).toBe(4);
    // one desk per case, aligned on the same bearing and 10 mm off its back
    for (const desk of [...ring1, ...ring2]) {
      const shelfId = desk.desk_id.replace("2F-D", "2F-R");
      const shelf = floor2.shelves.find((s: any) => s.shelf_id === shelfId);
      expect(shelf).toBeDefined();
      expect(desk.arc.radius_m - desk.depth_m - radiusOf(shelf)).toBeCloseTo(0.01, 2);
      const diff = Math.abs(((bearing(desk) - bearing(shelf) + 540) % 360) - 180);
      expect(diff).toBeLessThan(0.01);
      // ring-2 desks span their 3.8 m case; ring-1 desks are 0.1 m shorter
      const expectedLength = 3.8;
      if (shelfId.startsWith("2F-R2-")) expect(desk.length_m).toBeCloseTo(expectedLength, 2);
      else expect(shelf.length_m - desk.length_m).toBeCloseTo(0.1, 2);
    }
  });

  test("outer ring is a continuous 5F-style wall with two north cuts", () => {
    expect(outer.r_inner_mm).toBe(13790);
    expect(outer.r_outer_mm).toBe(14200);
    expect(outer.bands.length).toBe(4);
    expect(outer.fills.length).toBe(12);
    expect(outer.cuts.length).toBe(2);
    // bands alternate with the four axial aisles and stop at the two north cuts
    const bandStarts = outer.bands.map((b: any) => b.start);
    expect(bandStarts.sort((a: number, b: number) => a - b)).toEqual([23.7, 103.5, 193.2, 283.2]);
    const shelfBacks = floor2.shelves
      .filter((s: any) => s.shelf_id.startsWith("2F-W1-"))
      .map((s: any) => radiusOf(s));
    for (const r of shelfBacks) expect(r).toBeCloseTo(13.79, 2);
    // infill leaves are thin (140 mm) and butted to the same wall face
    expect(outer.fill_front_mm).toBe(13650);
    expect(outer.shelf_r_back_mm).toBe(13790);
    expect(outer.shelf_r_back_mm - outer.fill_front_mm).toBe(140);
  });

  test("every 2F shelf is split into per-column meshes", () => {
    const nodes = collectNodes(glb());
    for (const shelf of floor2.shelves) {
      const meshNodes = nodes.filter((n) => n.node.name?.startsWith(`${shelf.shelf_id}-C`));
      expect(meshNodes.length).toBe(shelf.bays);
      for (const mesh of meshNodes) expect(mesh.node.mesh).not.toBeUndefined();
    }
  });

  test("the 2F model keeps only the atrium: no rooms, doors or connectors", () => {
    expect(floor2.walls.length).toBe(0);
    expect(floor2.doors.length).toBe(0);
    expect(floor2.entrances.length).toBe(0);
    expect(floor2.connectors.length).toBe(0);
    const nodes = collectNodes(glb());
    expect(nodes.some((n) => n.node.name === "Room_Blocks")).toBe(false);
    expect(nodes.filter((n) => n.node.extras?.kind === "door").length).toBe(0);
    expect(nodes.filter((n) => n.node.extras?.kind === "connector").length).toBe(0);
    expect(nodes.some((n) => n.node.name === "Atrium_Railing")).toBe(false);
  });

  test("the arcade, podium, junk, outer ring and display books reach the GLB", () => {
    const nodes = collectNodes(glb());
    for (const name of [
      "Atrium_Hall_Inlay",
      "Arcade_Piers",
      "Arcade_Arches",
      "Outer_Ring_Wall",
      "Outer_Ring_Fills",
      "Podium_Top",
      "Podium_Upper",
      "Boat_Hull",
      "Boat_Masts",
      "Boat_Sails",
      "Display_Books",
      "Boat_Transom_Text",
    ]) {
      expect(nodes.some((n) => n.node.name === name)).toBe(true);
    }
    expect(nodes.filter((n) => n.node.extras?.desk_id).length).toBe(12);
    expect(nodes.find((n) => n.node.extras?.kind === "atrium_hall")?.node.extras?.floor_id).toBe(
      "2F",
    );
  });

  test("every 2F shelf node carries the catalogue type and a pickable mesh", () => {
    const measurement = measureFloor(glb(), "2F");
    expect(measurement.duplicateShelfIds).toEqual([]);
    expect(measurement.crossFloorShelves).toEqual([]);
    expect(measurement.shelves.size).toBe(32);
    const nodes = collectNodes(glb());
    for (const shelf of floor2.shelves) {
      const node = nodes.find((n) => n.node.extras?.shelf_id === shelf.shelf_id);
      expect(node).toBeDefined();
      expect(node?.node.extras?.type).toBe(shelf.type);
      expect(node?.node.extras?.floor_id).toBe("2F");
      expect(measurement.shelves.get(shelf.shelf_id)?.hasMesh).toBe(true);
    }
  });
});
