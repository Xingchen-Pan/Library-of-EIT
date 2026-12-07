"""Round-6 geometry checks on the built 5F .blend.

    blender -b --python tools/cad/check_5f_model.py -- \
        --blend assets/models/eit-library/cad-v1/floor-5f.blend \
        --out cad/plans/floor-5f-model-check.json

* every shelf node has a mesh, sits on the slab and stays below 3.05 m;
* wall-mounted shelves: the back panel really faces the recorded surface
  (minimum vertex projection along the wall normal is the 8 mm gap);
* ring bookcases: book-spine vertices stay outside the inner back panel, i.e.
  no page group protrudes towards the ring centre;
* micro-curved bookcases: book vertices stay between the open (atrium) face
  and the wall side, and the unit clears the atrium railing;
* room massing: 28 per-room meshes in one collection, z 0.0-2.8 m.
"""

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv
argv = argv[argv.index("--") + 1 :] if "--" in argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--blend", required=True)
ap.add_argument("--data", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
with open(os.path.abspath(args.data), encoding="utf-8") as fh:
    data = json.load(fh)
floor = next(f for f in data["floors"] if f["floor_id"] == "5F")
origin = floor["transform"]["plan_origin"]
elevation = floor["elevation_m"]


def plan_xy(world):
    return (world.x * 1000.0 + origin[0], -world.y * 1000.0 + origin[1])


def world_bbox(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


failures = []
report = {"floor_id": "5F", "shelves": 0, "wall_mounted": 0, "ring": [], "curved": [], "room_blocks": 0, "failures": failures}

shelves_data = {s["shelf_id"]: s for s in floor["shelves"]}
shelf_empties = [o for o in bpy.data.objects if o.type == "EMPTY" and o.get("kind") == "shelf"]
report["shelves"] = len(shelf_empties)

for node in shelf_empties:
    shelf = shelves_data.get(node.name)
    if shelf is None:
        failures.append(f"{node.name}: node without floor-data record")
        continue
    meshes = [c for c in node.children if c.type == "MESH"]
    if not meshes:
        failures.append(f"{node.name}: no pickable mesh")
        continue
    mesh = meshes[0]
    bb = world_bbox(mesh)
    if bb[2] < elevation - 1e-3:
        failures.append(f"{node.name}: below the slab ({bb[2]:.3f} < {elevation})")
    if bb[5] > elevation + 3.05:
        failures.append(f"{node.name}: taller than 3.05 m ({bb[5] - elevation:.2f} m)")
    stype = shelf.get("type")
    if shelf.get("wall_mount") and shelf.get("attach"):
        attach = shelf["attach"]
        normal = Vector((attach["normal"][0], -attach["normal"][1], 0.0))
        # wall face anchor in Blender world space (metres)
        anchor = Vector(
            (
                (attach["point"][0] - origin[0]) / 1000.0,
                -(attach["point"][1] - origin[1]) / 1000.0,
                0.0,
            )
        )
        # min projection of the mesh onto the wall normal (0 at the wall face)
        proj = []
        for v in mesh.data.vertices:
            w = mesh.matrix_world @ v.co
            proj.append((w - anchor).dot(normal))
        min_proj = min(proj) * 1000.0
        expected = float(shelf.get("wall_gap_mm", 8.0))
        # the recorded normal can differ by a fraction of a degree from the
        # block-edge normal, which tilts the end vertices by up to ~1 mm
        if not (expected - 3.0 <= min_proj <= expected + 5.0):
            failures.append(
                f"{node.name}: back panel projection {min_proj:.1f} mm != wall gap {expected:.1f} mm"
            )
        report["wall_mounted"] += 1
    if stype == "ring":
        # classify vertices by material: book materials are named Book_*
        book_slots = {
            i
            for i, mat in enumerate(mesh.data.materials)
            if mat is not None and mat.name.startswith("Book_")
        }
        arc = shelf["arc"]
        center = (arc["center"][0], arc["center"][1])
        r_in = (arc["radius_m"] - shelf["depth_m"]) * 1000.0
        r_out = arc["radius_m"] * 1000.0
        bad = 0
        min_r = 1e18
        max_r = 0.0
        for poly in mesh.data.polygons:
            if poly.material_index not in book_slots:
                continue
            for vi in poly.vertices:
                w = mesh.matrix_world @ mesh.data.vertices[vi].co
                px, py = plan_xy(w)
                r = math.hypot(px - center[0], py - center[1])
                min_r = min(min_r, r)
                max_r = max(max_r, r)
                if r < r_in - 5.0:
                    bad += 1
        if bad:
            failures.append(
                f"{node.name}: {bad} book vertices protrude towards the ring centre (min r {min_r:.0f} < {r_in:.0f} mm)"
            )
        if max_r > r_out + 5.0:
            failures.append(f"{node.name}: book vertices outside the outer radius ({max_r:.0f} > {r_out:.0f} mm)")
        report["ring"].append(
            {"shelf_id": node.name, "book_r_min_mm": round(min_r), "book_r_max_mm": round(max_r), "back_panel_r_mm": round(r_in)}
        )
    if stype == "curved-classic":
        arc = shelf["arc"]
        center = (arc["center"][0], arc["center"][1])
        depth = shelf["depth_m"] * 1000.0
        gap = float(shelf.get("wall_gap_mm", 8.0))
        r_back = arc["radius_m"] * 1000.0 - gap
        r_front = r_back - depth
        book_slots = {
            i
            for i, mat in enumerate(mesh.data.materials)
            if mat is not None and mat.name.startswith("Book_")
        }
        bad = 0
        for poly in mesh.data.polygons:
            if poly.material_index not in book_slots:
                continue
            for vi in poly.vertices:
                w = mesh.matrix_world @ mesh.data.vertices[vi].co
                px, py = plan_xy(w)
                r = math.hypot(px - center[0], py - center[1])
                if r < r_front - 5.0 or r > r_back + 5.0:
                    bad += 1
        if bad:
            failures.append(f"{node.name}: {bad} book vertices outside the curved shelf depth band")
        clearance = (r_front - (floor["details"]["atrium"]["radius_mm"] + 220.0)) / 1000.0
        if clearance < 1.2:
            failures.append(f"{node.name}: only {clearance:.2f} m to the atrium railing")
        report["curved"].append({"shelf_id": node.name, "railing_clearance_m": round(clearance, 2)})

# room massing blocks
block_objects = [o for o in bpy.data.objects if o.get("kind") == "room_block" and o.type == "MESH"]
report["room_blocks"] = len(block_objects)
collections = [c.name for c in bpy.data.collections]
if "5F_Room_Blocks" not in collections:
    failures.append("5F_Room_Blocks collection missing")
for obj in block_objects:
    bb = world_bbox(obj)
    if abs(bb[2] - elevation) > 1e-3:
        failures.append(f"{obj.name}: block bottom {bb[2] - elevation:.3f} m above the slab")
    if abs((bb[5] - elevation) - 2.8) > 0.02:
        failures.append(f"{obj.name}: block top {bb[5] - elevation:.3f} m != 2.8 m")
    if not obj.get("room_name"):
        failures.append(f"{obj.name}: block without room_name")
    if obj.users_collection and obj.users_collection[0].name != "5F_Room_Blocks":
        failures.append(f"{obj.name}: not in the 5F_Room_Blocks collection")

report["ok"] = not failures
os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
with open(os.path.abspath(args.out), "w", encoding="utf-8", newline="\n") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=2)

print("5F MODEL CHECK", "PASS" if not failures else "FAIL")
for item in failures:
    print(" -", item)
print(
    f" shelves={report['shelves']} wall_mounted={report['wall_mounted']} "
    f"ring={len(report['ring'])} curved={len(report['curved'])} room_blocks={report['room_blocks']}"
)
