export const floors = ["2F", "3F"] as const;
export type Floor = (typeof floors)[number];
export interface Shelf {
  id: string;
  floor: Floor;
  section: string;
  x: number;
  z: number;
}

// Sample floor dimensions in local units. Positive z points down on the floor plan.
export const sampleFloorSize = { width: 20, depth: 12 } as const;

export const shelves: Shelf[] = [
  { id: "2F-A01", floor: "2F", section: "建筑与空间", x: -4.8, z: -2.8 },
  { id: "2F-A02", floor: "2F", section: "艺术与设计", x: 4.8, z: -2.8 },
  { id: "2F-A03", floor: "2F", section: "人文与社会", x: -4.8, z: 2.3 },
  { id: "2F-A04", floor: "2F", section: "历史与地理", x: 4.8, z: 2.3 },
  { id: "3F-B01", floor: "3F", section: "数学与物理", x: -4.8, z: -2.8 },
  { id: "3F-B02", floor: "3F", section: "计算机科学", x: 4.8, z: -2.8 },
  { id: "3F-B03", floor: "3F", section: "工程技术", x: -4.8, z: 2.3 },
  { id: "3F-B04", floor: "3F", section: "环境科学", x: 4.8, z: 2.3 },
];

export function shelvesOn(floor: Floor): Shelf[] {
  return shelves.filter((shelf) => shelf.floor === floor);
}

export function findShelf(id: string) {
  return shelves.find((shelf) => shelf.id === id);
}
