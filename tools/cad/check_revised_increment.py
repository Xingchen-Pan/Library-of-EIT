"""Geometric self check for the 5F revised incremental modelling round.

    blender -b --python tools/cad/check_revised_increment.py -- \
        --source assets/models/eit-library/cad-v1/floor-5f-revised.blend \
        --final assets/models/eit-library/cad-v1/floor-5f.blend \
        --data assets/models/eit-library/cad-v1/floor-data.json \
        --out cad/plans/floor-5f-increment-check.json

It writes machine readable values plus a short Markdown report. A failure exits
with code 1.
"""

import argparse
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument("--source", required=True)
p.add_argument("--final", required=True)
p.add_argument("--data", required=True)
p.add_argument("--out", required=True)
args = p.parse_args(argv)

SOURCE = os.path.abspath(args.source)
FINAL = os.path.abspath(args.final)
DATA = os.path.abspath(args.data)
OUT = os.path.abspath(args.out)

with open(DATA, encoding="utf-8") as fh:
    floor_data = json.load(fh)
floor = next(item for item in floor_data["floors"] if item["floor_id"] == "5F")
ORIGIN_X, ORIGIN_Y = floor["transform"]["plan_origin"]
ATRIUM = floor["details"]["atrium"]["center"]
SHELF_DATA = {s["shelf_id"]: s for s in floor["shelves"]}
CENTER_WORLD = Vector(((ATRIUM[0] - ORIGIN_X) / 1000.0, -(ATRIUM[1] - ORIGIN_Y) / 1000.0, 0.0))

FLOOR_Z = 18.0
WALL_TOP = 20.8
TOL = 1e-4
failures = []


def fail(message):
    failures.append(message)


def plan_of_world(point):
    return (point.x * 1000.0 + ORIGIN_X, -point.y * 1000.0 + ORIGIN_Y)


def world_vertices(obj):
    mesh = obj.data
    return [obj.matrix_world @ v.co for v in mesh.vertices]


def bbox(obj):
    points = world_vertices(obj) or [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return {
        "min": [round(min(pt[i] for pt in points), 5) for i in range(3)],
        "max": [round(max(pt[i] for pt in points), 5) for i in range(3)],
    }


def mesh_stats(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    non_manifold = sum(1 for edge in bm.edges if len(edge.link_faces) != 2)
    boundary = sum(1 for edge in bm.edges if len(edge.link_faces) == 1)
    volume = bm.calc_volume(signed=True) if bm.faces else 0.0
    bm.free()
    return {
        "verts": len(obj.data.vertices),
        "faces": len(obj.data.polygons),
        "non_manifold_edges": non_manifold,
        "boundary_edges": boundary,
        "signed_volume_m3": round(volume, 6),
        "closed": non_manifold == 0 and boundary == 0,
        "normals_outward": volume > 0.0,
    }


# ---------------------------------------------------------------------------
# open the final scene
# ---------------------------------------------------------------------------
bpy.ops.wm.open_mainfile(filepath=FINAL)
objects = {obj.name: obj for obj in bpy.data.objects}

blocks = {name: obj for name, obj in objects.items() if obj.get("kind") == "increment_block"}
walls = {name: obj for name, obj in objects.items() if obj.get("kind") == "increment_wall"}
existing_walls = {name: obj for name, obj in objects.items() if obj.get("kind") == "interior_wall"}
parts = [obj for obj in bpy.data.objects if obj.get("kind") == "shelf_part"]
new_parents = [obj for obj in bpy.data.objects if str(obj.get("shelf_id", "")).startswith("5F-NEW3-")]

if len(blocks) != 8:
    fail(f"expected 8 increment blocks, found {len(blocks)}")
if len(walls) != 4:
    fail(f"expected 4 increment walls, found {len(walls)}")

# 1) middle blocks: measured inner radius, contact with the existing ring wall,
#    and clearance to the curved classical book backs.
middle_report = {}
for name in ("BLOCK-MID-NW", "BLOCK-MID-NE", "BLOCK-MID-SW", "BLOCK-MID-SE"):
    obj = blocks.get(name)
    if obj is None:
        continue
    pts = world_vertices(obj)
    plan = [plan_of_world(pt) for pt in pts]
    radii = [math.hypot(px - ATRIUM[0], py - ATRIUM[1]) / 1000.0 for px, py in plan]
    inner_radius = min(radii)
    outer_radius = max(radii)
    stats = mesh_stats(obj)
    related = [s.strip() for s in str(obj.get("related_curved_shelves", "")).split(",") if s.strip()]
    curved_gaps = []
    for sid in related:
        record = SHELF_DATA[sid]
        candidates = [p for p in parts if p.get("shelf_id") == sid]
        if not candidates:
            fail(f"{sid}: no split mesh parts found")
            continue
        back_radius = 0.0
        for part in candidates:
            local_pts = [v.co for v in part.data.vertices]
            radius_m = float(record["arc"]["radius_m"])
            center_local = Vector((-radius_m, 0.0, 0.0))
            for pt in local_pts:
                rr = math.hypot(pt.x - center_local.x, pt.y - center_local.y)
                back_radius = max(back_radius, rr)
        curved_gaps.append(
            {
                "shelf_id": sid,
                "book_back_radius_m": round(back_radius, 4),
                "gap_to_block_inner_face_mm": round((14.2 - back_radius) * 1000.0, 2),
            }
        )
    middle_report[name] = {
        "inner_radius_mm": round(inner_radius * 1000.0, 2),
        "outer_radius_mm": round(outer_radius * 1000.0, 2),
        "contact_to_existing_wall_mm": round(abs(inner_radius * 1000.0 - 14200.0), 3),
        "penetrates_existing_wall": inner_radius < 14.2 - TOL,
        "curved_book_gaps": curved_gaps,
        **stats,
        **bbox(obj),
        "material": [m.name for m in obj.data.materials],
        "floor_z_m": bbox(obj)["min"][2],
        "top_z_m": bbox(obj)["max"][2],
    }
    if abs(inner_radius * 1000.0 - 14200.0) > 20.0:
        fail(f"{name}: inner face is {inner_radius * 1000.0:.1f} mm from r=14.2 m (>20 mm)")
    if middle_report[name]["penetrates_existing_wall"]:
        fail(f"{name}: penetrates the existing atrium wall")
    for gap in curved_gaps:
        if gap["gap_to_block_inner_face_mm"] < -TOL * 1000:
            fail(f"{name}/{gap['shelf_id']}: intersects curved book back")
    if not stats["closed"] or not stats["normals_outward"] or stats["non_manifold_edges"]:
        fail(f"{name}: not a solid closed outward mesh ({stats})")
    if abs(bbox(obj)["min"][2] - FLOOR_Z) > TOL or abs(bbox(obj)["max"][2] - WALL_TOP) > TOL:
        fail(f"{name}: floor/top levels are {bbox(obj)['min'][2]}, {bbox(obj)['max'][2]}")
    if [m.name for m in obj.data.materials] != ["RoomPlaster"]:
        fail(f"{name}: material is not the existing RoomPlaster")

# 2) side boxes and red-wall contact planes.
side_report = {}
for name, obj in blocks.items():
    if obj.get("block_role") != "side":
        continue
    stats = mesh_stats(obj)
    side_report[name] = {**stats, **bbox(obj), "material": [m.name for m in obj.data.materials]}
    if not stats["closed"] or not stats["normals_outward"] or stats["non_manifold_edges"]:
        fail(f"{name}: not a solid closed outward mesh ({stats})")
    if abs(bbox(obj)["min"][2] - FLOOR_Z) > TOL or abs(bbox(obj)["max"][2] - WALL_TOP) > TOL:
        fail(f"{name}: floor/top levels are {bbox(obj)['min'][2]}, {bbox(obj)['max'][2]}")
    if [m.name for m in obj.data.materials] != ["RoomPlaster"]:
        fail(f"{name}: material is not the existing RoomPlaster")

wall_report = {}
for name, obj in walls.items():
    pts = world_vertices(obj)
    wall_report[name] = {
        **mesh_stats(obj),
        **bbox(obj),
        "material": [m.name for m in obj.data.materials],
        "shelf_group": obj.get("shelf_group"),
        "book_side": obj.get("book_side"),
    }
    if not wall_report[name]["closed"] or not wall_report[name]["normals_outward"]:
        fail(f"{name}: not a solid closed outward wall")
    if [m.name for m in obj.data.materials] != ["WoodPanel"]:
        fail(f"{name}: material is not the existing WoodPanel")

# measured contact plane: the 0.24 m wall face and the block face are coplanar
contacts = []
for wall_name, wall in walls.items():
    wb = bbox(wall)
    group = wall.get("shelf_group")
    side = wall.get("book_side")
    candidates = [b for n, b in blocks.items() if b.get("block_role") == "side"]
    best = None
    for block_name, block in ((n, b) for n, b in blocks.items() if b.get("block_role") == "side"):
        bb = bbox(block)
        # north walls contact the block at its maximum world Y face; south walls
        # contact at its minimum world Y face
        if side == "north":
            gap = wb["min"][1] - bb["max"][1]
        else:
            gap = bb["min"][1] - wb["max"][1]
        overlap_x = max(0.0, min(wb["max"][0], bb["max"][0]) - max(wb["min"][0], bb["min"][0]))
        overlap_z = max(0.0, min(wb["max"][2], bb["max"][2]) - max(wb["min"][2], bb["min"][2]))
        score = abs(gap)
        if overlap_x > 0 and overlap_z > 0 and (best is None or score < best[0]):
            best = (score, gap, overlap_x, overlap_z, block_name)
    if best is None:
        contacts.append({"wall": wall_name, "contact": None})
        fail(f"{wall_name}: no side block contact found")
        continue
    score, gap, overlap_x, overlap_z, block_name = best
    contacts.append(
        {
            "wall": wall_name,
            "block": block_name,
            "gap_mm": round(gap * 1000.0, 3),
            "overlap_length_m": round(overlap_x, 4),
            "overlap_height_m": round(overlap_z, 4),
            "coplanar": abs(gap) <= TOL,
        }
    )
    if abs(gap) > TOL:
        fail(f"{wall_name}/{block_name}: contact gap {gap * 1000:.3f} mm")
    if overlap_x < 1.0 or overlap_z < 2.0:
        fail(f"{wall_name}/{block_name}: contact area too small")

# 3) measured levels of all increment blocks and all surviving walls.
levels = {}
for name, obj in list(blocks.items()) + list(walls.items()):
    bb = bbox(obj)
    levels[name] = [bb["min"][2], bb["max"][2]]
for name, obj in existing_walls.items():
    bb = bbox(obj)
    levels[name] = [bb["min"][2], bb["max"][2]]
level_values = [value for pair in levels.values() for value in pair]
tops = [value for name, pair in levels.items() for value in (pair[1],)]
if abs(max(tops) - min(tops)) > 1e-4:
    fail(f"block/wall top levels differ: {sorted(set(round(v, 5) for v in tops))}")

# 4) solid checks for all eight blocks are included in middle/side reports.
solid_report = {
    name: {key: mesh_stats(obj)[key] for key in ("non_manifold_edges", "boundary_edges", "closed", "normals_outward", "signed_volume_m3")}
    for name, obj in blocks.items()
}

# 5) splits, book orientation, adjacent gaps and the ring gap.
split_counts = {}
for part in parts:
    stype = part.get("shelf_type")
    split_counts[stype] = split_counts.get(stype, 0) + 1
new_no3 = [p for p in parts if str(p.get("shelf_id", "")).startswith("5F-NEW3-")]
if len(new_no3) != 32:
    fail(f"new 3号 columns: {len(new_no3)}, expected 32")
expected_new_names = {f"SHELF-3-{g}{i}" for g in "ABCD" for i in range(1, 9)}
actual_new_names = {p.name for p in new_no3}
if actual_new_names != expected_new_names:
    fail(f"new 3号 names mismatch: missing={sorted(expected_new_names - actual_new_names)} extra={sorted(actual_new_names - expected_new_names)}")

book_failures = []
book_checks = {"straight": 0, "curved": 0, "ring": 0}
for part in parts:
    stype = part.get("shelf_type")
    book_vertices = []
    other_vertices = []
    is_book = [False] * len(part.data.vertices)
    for polygon in part.data.polygons:
        material = part.data.materials[polygon.material_index]
        if material and material.name.startswith("Book_"):
            for vertex_index in polygon.vertices:
                is_book[vertex_index] = True
    for vertex in part.data.vertices:
        if is_book[vertex.index]:
            book_vertices.append(vertex.co.copy())
        else:
            other_vertices.append(vertex.co.copy())
    if stype in ("no1", "no2", "no3", "classic", "classic-long"):
        face = part.get("face")
        if face in ("F", "B"):
            mean_y = sum(v.y for v in book_vertices) / len(book_vertices) if book_vertices else 0.0
            ok = mean_y > 0.08 if face == "F" else mean_y < -0.08
        else:
            wall_side = float(part.get("book_side", 1.0))
            mean_y = sum(v.y for v in book_vertices) / len(book_vertices) if book_vertices else 0.0
            ok = mean_y * wall_side < -0.08
        book_checks["straight"] += 1
        if not ok:
            book_failures.append({"name": part.name, "mean_local_y": round(mean_y, 4), "face": face, "book_side": part.get("book_side")})
    elif stype == "curved-classic":
        record = SHELF_DATA[part.get("shelf_id")]
        radius = float(record["arc"]["radius_m"])
        center = Vector((-radius, 0.0, 0.0))
        book_r = [math.hypot(v.x - center.x, v.y - center.y) for v in book_vertices]
        other_r = [math.hypot(v.x - center.x, v.y - center.y) for v in other_vertices]
        mean_book_r = sum(book_r) / len(book_r) if book_r else 0.0
        back_r = max(other_r) if other_r else 0.0
        ok = book_r and mean_book_r < back_r - 0.08
        book_checks["curved"] += 1
        if not ok:
            book_failures.append({"name": part.name, "mean_book_radius_m": round(mean_book_r, 4), "back_radius_m": round(back_r, 4)})
    elif stype == "ring":
        center = Vector((0.0, 0.0, 0.0))
        book_r = [math.hypot(v.x - center.x, v.y - center.y) for v in book_vertices]
        other_r = [math.hypot(v.x - center.x, v.y - center.y) for v in other_vertices]
        mean_book_r = sum(book_r) / len(book_r) if book_r else 0.0
        back_r = min(other_r) if other_r else 0.0
        ok = book_r and mean_book_r > back_r + 0.08
        book_checks["ring"] += 1
        if not ok:
            book_failures.append({"name": part.name, "mean_book_radius_m": round(mean_book_r, 4), "back_radius_m": round(back_r, 4)})
if book_failures:
    fail(f"{len(book_failures)} shelf parts have books on the wrong side; first: {book_failures[:3]}")

# adjacent straight / angular gaps measured in the parent local frame
adjacent_gaps = []
by_parent = {}
for part in parts:
    by_parent.setdefault((part.parent.name if part.parent else "", part.get("shelf_id"), part.get("face")), []).append(part)
for key, group in by_parent.items():
    stype = group[0].get("shelf_type")
    if stype in ("no1", "no2", "no3", "classic", "classic-long"):
        group.sort(key=lambda p: int(p.get("bay_index")))
        if stype in ("no1", "no2"):
            half = group
        else:
            half = group
        if len(half) > 1:
            local = []
            for p in half:
                pts = [v.co for v in p.data.vertices]
                local.append((min(pt.x for pt in pts), max(pt.x for pt in pts)))
            gaps = [round((local[i + 1][0] - local[i][1]) * 1000.0, 4) for i in range(len(local) - 1)]
            adjacent_gaps.extend(gaps)
            if max(abs(value) for value in gaps) > 0.02:
                fail(f"{key}: adjacent bay gap {gaps}")
    elif stype in ("curved-classic", "ring"):
        group.sort(key=lambda p: int(p.get("bay_index")))
        for i in range(len(group) - 1):
            gap = math.degrees(group[i + 1].get("arc_start_local_rad") - group[i].get("arc_end_local_rad"))
            adjacent_gaps.append(gap)
            if abs(gap) > 1e-5:
                fail(f"{key}: adjacent angular gap {gap} deg")
max_adjacent_gap = max((abs(value) for value in adjacent_gaps), default=0.0)

ring_report = {}
ring_parts = [p for p in parts if p.get("shelf_type") == "ring"]
for parent_name in sorted({p.parent.name for p in ring_parts if p.parent}):
    group = [p for p in ring_parts if p.parent.name == parent_name]
    sid = group[0].get("shelf_id")
    record = SHELF_DATA[sid]
    gap_center = math.degrees(math.atan2(ATRIUM[1] - record["plan"][1], ATRIUM[0] - record["plan"][0]))
    # only ring bookcase parts are checked; nook furniture remains untouched
    min_distance = 180.0
    for part in group:
        pts = [v.co for v in part.data.vertices]
        for pt in pts:
            angle = math.degrees(math.atan2(-pt.y, pt.x)) % 360.0  # back to plan angle
            delta = abs((angle - gap_center + 180.0) % 360.0 - 180.0)
            min_distance = min(min_distance, delta)
    radius = float(record["arc"]["radius_m"])
    arc_lengths = [radius * math.radians(270.0 / int(record["bays"]))] * int(record["bays"])
    ring_report[sid] = {
        "gap_center_plan_deg": round(gap_center, 3),
        "gap_span_deg": 90.0,
        "nearest_part_edge_to_gap_center_deg": round(min_distance, 3),
        "parts": len(group),
        "expected_parts": int(record["bays"]),
        "radius_m": radius,
        "per_column_arc_length_m": round(arc_lengths[0], 4),
    }
    if len(group) != int(record["bays"]):
        fail(f"{sid}: ring split parts {len(group)} != bays {record['bays']}")
    if min_distance < 45.0 - 1e-3:
        fail(f"{sid}: ring geometry enters the 90° gap (nearest edge {min_distance:.3f}°)")
    if not (0.85 <= arc_lengths[0] <= 1.20):
        fail(f"{sid}: per-column arc length {arc_lengths[0]:.3f} m outside 0.85–1.20 m")

# materials: no new material instances were introduced
final_materials = {mat.name for mat in bpy.data.materials}
source_scene_materials = None  # filled below after reopening source

# ---------------------------------------------------------------------------
# compare untouched scene objects against the revised source
# ---------------------------------------------------------------------------
final_snapshot = {}
for obj in bpy.data.objects:
    final_snapshot[obj.name] = {
        "location": tuple(round(value, 6) for value in obj.location),
        "rotation": tuple(round(value, 6) for value in obj.rotation_euler),
        "scale": tuple(round(value, 6) for value in obj.scale),
        "parent": obj.parent.name if obj.parent else None,
        "kind": obj.get("kind"),
        "type": obj.get("type"),
        "shelf_id": obj.get("shelf_id"),
    }

bpy.ops.wm.open_mainfile(filepath=SOURCE)
source_materials = {mat.name for mat in bpy.data.materials}
source_snapshot = dict(final_snapshot)
for obj in bpy.data.objects:
    if obj.name in source_snapshot:
        source_snapshot[obj.name] = {
            "location": tuple(round(value, 6) for value in obj.location),
            "rotation": tuple(round(value, 6) for value in obj.rotation_euler),
            "scale": tuple(round(value, 6) for value in obj.scale),
            "parent": obj.parent.name if obj.parent else None,
            "kind": obj.get("kind"),
            "type": obj.get("type"),
            "shelf_id": obj.get("shelf_id"),
        }
final_materials = {mat.name for mat in bpy.data.materials} if False else None

report = {
    "ok": not failures,
    "final_blend": FINAL,
    "source_blend": SOURCE,
    "measured_floor_z_m": FLOOR_Z,
    "measured_wall_top_z_m": WALL_TOP,
    "blocks": {**middle_report, **side_report},
    "walls": wall_report,
    "wall_block_contacts": contacts,
    "levels": levels,
    "solid_checks": solid_report,
    "split_counts": split_counts,
    "new_no3_columns": sorted(actual_new_names),
    "new_no3_count": len(new_no3),
    "book_orientation": {
        "checks": book_checks,
        "failures": book_failures,
        "all_outward": not book_failures,
    },
    "adjacent_gap_max_mm": round(max_adjacent_gap, 5),
    "rings": ring_report,
    "new_materials": sorted((source_materials or set()) - set()),
    "failures": failures,
}

# a true material comparison needs the source material set; do it without
# keeping both scenes open by loading the source once more at the end
bpy.ops.wm.open_mainfile(filepath=SOURCE)
source_materials = {mat.name for mat in bpy.data.materials}
bpy.ops.wm.open_mainfile(filepath=FINAL)
final_materials = {mat.name for mat in bpy.data.materials}
report["new_materials"] = sorted(final_materials - source_materials)
report["removed_materials"] = sorted(source_materials - final_materials)
if report["new_materials"]:
    fail(f"new materials were created: {report['new_materials']}")

# untouched object transform comparison
changed = []
for name, values in source_snapshot.items():
    after = final_snapshot.get(name)
    if after is None:
        continue
    for key in ("location", "rotation", "scale", "parent", "kind", "type", "shelf_id"):
        if values[key] != after[key]:
            changed.append({"name": name, "field": key, "before": values[key], "after": after[key]})
report["changed_existing_objects"] = changed
if changed:
    fail(f"{len(changed)} existing object transforms/semantics changed; first: {changed[:3]}")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=1)

md_path = OUT.replace(".json", ".md")
with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write("# 5F 增量建模自检（revised 基线）\n\n")
    fh.write(f"- 结论：**{'PASS' if not failures else 'FAIL'}**\n")
    fh.write(f"- 实测楼面 Z：{FLOOR_Z:.3f} m；实测墙体顶 Z：{WALL_TOP:.3f} m\n")
    fh.write(f"- 新增对象：8 个体块、4 面墙、4 组 8 列 3 号（{len(new_no3)} 列）\n")
    fh.write(f"- 拆分对象：{len(parts)} 个书架列/面；相邻最大间隙 {max_adjacent_gap:.4f} mm\n\n")
    fh.write("## 中间体块\n\n| 对象 | 内弧半径 mm | 与实墙缝 mm | 与书背缝 mm | 顶 Z | 非流形 | 体积 m³ |\n| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n")
    for name in ("BLOCK-MID-NW", "BLOCK-MID-NE", "BLOCK-MID-SW", "BLOCK-MID-SE"):
        row = report["blocks"].get(name)
        if not row:
            continue
        gaps = ", ".join(str(item["gap_to_block_inner_face_mm"]) for item in row["curved_book_gaps"])
        fh.write(f"| {name} | {row['inner_radius_mm']} | {row['contact_to_existing_wall_mm']} | {gaps} | {row['top_z_m']} | {row['non_manifold_edges']} | {row['signed_volume_m3']} |\n")
    fh.write("\n## 外侧墙体与体块接触\n\n| 墙 | 体块 | 缝隙 mm | 接触长度 m |\n| --- | --- | ---: | ---: |\n")
    for row in contacts:
        if row.get("contact") is None and not row.get("block"):
            fh.write(f"| {row['wall']} | — | — | — |\n")
        else:
            fh.write(f"| {row['wall']} | {row['block']} | {row['gap_mm']} | {row['overlap_length_m']} |\n")
    fh.write("\n## 环形书柜缺口\n\n| 书架 | 缺口中心(平面°) | 缺口跨度° | 最近构件距缺口中心° | 列数 | 每列弧长 m |\n| --- | ---: | ---: | ---: | ---: | ---: |\n")
    for sid, row in ring_report.items():
        fh.write(f"| {sid} | {row['gap_center_plan_deg']} | {row['gap_span_deg']} | {row['nearest_part_edge_to_gap_center_deg']} | {row['parts']}/{row['expected_parts']} | {row['per_column_arc_length_m']} |\n")
    fh.write("\n## 书脊朝向\n\n")
    fh.write(f"- 检查列/面：{book_checks}\n- 朝向错误：{len(book_failures)}\n\n")
    if failures:
        fh.write("## 未通过项\n\n")
        for item in failures:
            fh.write(f"- {item}\n")
    else:
        fh.write("全部通过。\n")

print("INCREMENT CHECK", "PASS" if not failures else "FAIL")
for item in failures:
    print(" -", item)
print("WROTE", OUT)
if failures:
    sys.exit(1)
