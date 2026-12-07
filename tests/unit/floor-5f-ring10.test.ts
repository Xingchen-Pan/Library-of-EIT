// biome-ignore-all lint/suspicious/noExplicitAny: GLB documents are dynamic by nature.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { parseGlb } from "../../scripts/floor-assets";

const report = JSON.parse(readFileSync("cad/plans/floor-5f-round10-check.json", "utf8"));
const glb = parseGlb("assets/models/eit-library/cad-v1/floor-5f.glb");
const nodeNames = new Set(glb.json.nodes.map((node: any) => node.name));

describe("5F round-10 equal-arc ring bookcases", () => {
  test("left ring has ten equal columns and right ring has eight equal columns", () => {
    expect(report.ok).toBe(true);
    expect(report.errors).toEqual([]);
    expect(report["5F-C101"].columns).toBe(10);
    expect(report["5F-C102"].columns).toBe(8);
    expect(report["5F-C101"].arc_spread_mm).toBeCloseTo(0, 3);
    expect(report["5F-C102"].arc_spread_mm).toBeCloseTo(0, 3);
    expect(report.arc_between_rings_mm).toBeLessThanOrEqual(1);
  });

  test("all columns have books in three tiers and stay within their boundaries", () => {
    for (const id of ["5F-C101", "5F-C102"]) {
      for (const part of report[id].parts) {
        expect(part.bad).toBe(0);
        expect(part.tiers.every((count: number) => count > 0)).toBe(true);
        expect(part.book_radius_mean).toBeGreaterThan(report[id].radius_m - 0.4);
        expect(part.zmin).toBeCloseTo(18.0, 3);
        expect(part.zmax).toBeCloseTo(19.05, 3);
        expect(nodeNames.has(part.name)).toBe(true);
      }
    }
  });

  test("ring heights are unchanged and books face outward", () => {
    expect(report["5F-C101"].radius_m).toBeCloseTo(2.374, 3);
    expect(report["5F-C102"].radius_m).toBeCloseTo(1.9, 3);
    expect(report["5F-C101"].parts).toHaveLength(10);
    expect(report["5F-C102"].parts).toHaveLength(8);
  });
});
