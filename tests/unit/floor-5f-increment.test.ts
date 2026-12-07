// biome-ignore-all lint/suspicious/noExplicitAny: GLB documents are dynamic by nature.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { parseGlb } from "../../scripts/floor-assets";

const report = JSON.parse(readFileSync("cad/plans/floor-5f-round9-check.json", "utf8"));
const glb = parseGlb("assets/models/eit-library/cad-v1/floor-5f.glb");
const nodeNames = new Set(glb.json.nodes.map((node: any) => node.name));

describe("5F round-9 natural book-run ring rebuild", () => {
  test("self check passes and rings are 10 / 8 columns by three rows", () => {
    expect(report.ok).toBe(true);
    expect(report.failures).toEqual([]);
    expect(report.rings["5F-C101"].columns).toBe(10);
    expect(report.rings["5F-C102"].columns).toBe(8);
    for (const [_id, ring] of Object.entries(report.rings) as any) {
      expect(ring.rows).toBe(3);
      expect(ring.details).toHaveLength(ring.columns);
      expect(ring.arc_length_max_m).toBeGreaterThan(ring.arc_length_min_m);
      for (const column of ring.details) {
        expect(column.bad_components).toBe(0);
        expect(column.tier_counts).toHaveLength(3);
        for (const count of column.tier_counts) expect(count).toBeGreaterThan(0);
        expect(nodeNames.has(column.name)).toBe(true);
      }
    }
  });

  test("middle prisms keep vertical full-height cuts and closed outward meshes", () => {
    for (const cut of Object.values(report.cuts) as any) {
      expect(cut.non_manifold_edges).toBe(0);
      expect(cut.boundary_edges).toBe(0);
      expect(cut.closed).toBe(true);
      expect(cut.normals_outward).toBe(true);
      expect(cut.top_z_m).toBeCloseTo(20.8, 3);
      expect(cut.removed_m3).toBeGreaterThan(0);
      expect(cut.planes).toHaveLength(2);
      for (const plane of cut.planes) expect(plane.full_height).toBe(true);
    }
  });

  test("four curved infills preserve radius, material and zero-mm joints", () => {
    expect(Object.keys(report.arc_fills)).toHaveLength(4);
    for (const [name, arc] of Object.entries(report.arc_fills) as any) {
      expect(arc.radius_min_m).toBeCloseTo(13.8, 3);
      expect(arc.radius_max_m).toBeCloseTo(14.2, 3);
      expect(arc.joint_gap_mm).toBe(0);
      expect(arc.non_manifold_edges).toBe(0);
      expect(nodeNames.has(name)).toBe(true);
    }
  });
});

describe("5F round-9 side blocks and reading-room corrections", () => {
  test("all side blocks match the blue-star dimensions and touch their walls", () => {
    expect(Object.keys(report.side_blocks)).toHaveLength(4);
    for (const [name, block] of Object.entries(report.side_blocks) as any) {
      expect(block.dims_m[0]).toBeCloseTo(5.614, 3);
      expect(block.dims_m[1]).toBeCloseTo(3.454, 3);
      expect(block.dims_m[2]).toBeCloseTo(2.8, 3);
      expect(block.non_manifold_edges).toBe(0);
      expect(block.closed).toBe(true);
      expect(nodeNames.has(name)).toBe(true);
    }
    for (const contact of Object.values(report.wall_contacts) as any) {
      expect(contact.gap_mm).toBeCloseTo(0, 3);
    }
  });

  test("classical chamfer cases have three columns and sit by the wall", () => {
    for (const id of ["5F-C12", "5F-C13"]) {
      expect(report.classics[id].columns).toBe(3);
      expect(report.classics[id].min_wall_gap_mm).toBeLessThanOrEqual(20);
      expect(nodeNames.has(`SHELF-CLASSIC-${id.replace("5F-", "")}-C3`)).toBe(true);
    }
    expect(report.classics.black_cross_empty_placeholders).toEqual([]);
  });

  test("pink groups are four double-sided no1 cases, six parts each", () => {
    for (const id of ["5F-C56", "5F-C58", "5F-C60", "5F-C62"]) {
      const pink = report.pink_no1[id];
      expect(pink.type).toBe("no1");
      expect(pink.tiers).toBe(6);
      expect(pink.parts).toBe(6);
      expect(pink.face_counts).toEqual({ F: 3, B: 3 });
      expect(pink.bad_book_faces).toBe(0);
      const short = id.replace("5F-", "");
      for (const face of ["F", "B"]) {
        for (let bay = 1; bay <= 3; bay++)
          expect(nodeNames.has(`SHELF-1-${short}-${face}${bay}`)).toBe(true);
      }
    }
    expect(report.green_parent_remnants).toEqual([]);
    expect(report.new_no3_columns).toBe(32);
  });
});
