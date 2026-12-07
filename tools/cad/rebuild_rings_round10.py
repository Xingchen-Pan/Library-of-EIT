"""Round-10 ring rebuild: equal arc length per column across both rings.

Left ring: 10 columns, radius enlarged so every column arc is ~1.119 m.
Right ring: 8 columns, existing 1.900 m radius.  Height stays 1.05 m, tiers 3,
depth 0.35 m, materials reused.  Books are regenerated inside each equal column
with an angular pad, so no book crosses a column boundary and spines face out.
"""
import argparse
import json
import math
import os
import random
import sys
import types

import bpy
import bmesh

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument("--source", required=True)
p.add_argument("--data", required=True)
p.add_argument("--out", required=True)
p.add_argument("--glb", required=True)
p.add_argument("--report", required=True)
a = p.parse_args(argv)
SOURCE, DATA, OUT, GLB, REPORT = map(os.path.abspath, (a.source, a.data, a.out, a.glb, a.report))

with open(DATA, encoding="utf-8") as fh:
    floor_data = json.load(fh)
floor = next(f for f in floor_data["floors"] if f["floor_id"] == "5F")
ORIGIN_X, ORIGIN_Y = floor["transform"]["plan_origin"]
ATRIUM = floor["details"]["atrium"]["center"]
SHELF_DATA = {s["shelf_id"]: s for s in floor["shelves"]}
FLOOR_Z = 18.0

bpy.ops.wm.open_mainfile(filepath=SOURCE)
scene = bpy.context.scene
if bpy.data.objects.get("RING-ROUND10-MARKER"):
    raise RuntimeError("round-10 ring rebuild already applied")

module = types.ModuleType("floor_geometry_library")
module.__file__ = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "assets", "models", "eit-library", "cad-v1", "build_floor.py")
code = open(module.__file__, encoding="utf-8").read()
if code.rstrip().endswith("build()"):
    code = code.rstrip()[: -len("build()")]
sys.argv = [sys.argv[0], "--", "--data", DATA, "--floor", "5F", "--blend", OUT, "--glb", GLB]
exec(compile(code, module.__file__, "exec"), module.__dict__)
mat_names = {
    "charcoal": "ShelfCharcoal", "white_metal": "WhiteMetal", "books": "Book_Red",
}
for key, name in (("charcoal", "ShelfCharcoal"), ("white_metal", "WhiteMetal")):
    module.MAT[key] = bpy.data.materials[name]
module.MAT["books"] = [bpy.data.materials[n] for n in ("Book_Red", "Book_Blue", "Book_Cream", "Book_Green", "Book_Ochre")]


def plan_world(point):
    return ((point[0] - ORIGIN_X) / 1000.0, -(point[1] - ORIGIN_Y) / 1000.0)


def mesh_obj(name, vertices, faces, materials, face_mats, parent, extras):
    mesh = bpy.data.meshes.new(name + "_data")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    for material in materials:
        mesh.materials.append(material)
    for polygon, material_index in zip(mesh.polygons, face_mats):
        polygon.material_index = material_index
    obj.parent = parent
    for key, value in extras.items():
        obj[key] = value
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return obj


def make_ring(sid, radius, columns):
    record = SHELF_DATA[sid]
    parent = bpy.data.objects[sid]
    gap_center = math.degrees(math.atan2(ATRIUM[1] - record["plan"][1], ATRIUM[0] - record["plan"][0]))
    start = gap_center + 45.0
    span = 270.0 / columns
    depth = float(record["depth_m"])
    r_in = radius - depth
    # remove the old unequal split meshes, keep parent and nook furniture
    for child in list(parent.children):
        if child.get("kind") == "shelf_part":
            bpy.data.objects.remove(child, do_unlink=True)
    result = []
    for index in range(columns):
        plan_start = start + span * index
        plan_end = plan_start + span
        local0 = math.radians(-plan_end)
        local1 = math.radians(-plan_start)
        bm = module.ShelfMesh()
        charcoal = module.MAT["charcoal"]
        bm.arc_sector(charcoal, 0, 0, r_in, radius, local0, local1, 0.06, 0.10, 24)
        bm.arc_sector(charcoal, 0, 0, r_in, r_in + 0.02, local0, local1, 0.06, 1.00, 24)
        for tier in range(3):
            z = 0.12 + tier * 0.28
            bm.arc_sector(charcoal, 0, 0, r_in + 0.01, radius, local0, local1, z - 0.02, z, 24)
        for angle in (local0, local1):
            bm.arc_box(charcoal, 0, 0, angle, r_in + 0.01, radius - 0.02, -0.012, 0.012, 0.06, 1.00)
        bm.arc_sector(charcoal, 0, 0, r_in - 0.02, radius + 0.06, local0, local1, 0.99, 1.05, 24)
        mid = (local0 + local1) / 2.0
        bm.cylinder(module.MAT["white_metal"], (radius - 0.18) * math.cos(mid), (radius - 0.18) * math.sin(mid), 0.0, 0.06, 0.045, 8)
        pad = 0.05 / max(0.5, radius - 0.1)
        rng = random.Random(sum(ord(c) for c in sid) * 7919 + index * 131)
        for tier in range(3):
            z = 0.12 + tier * 0.28
            module.add_book_row_arc(bm, rng, module.MAT["books"], 0.0, 0.0,
                                    local0 + pad, local1 - pad, radius - 0.02, -1.0, z, 0.22,
                                    fill=(0.96, 1.0))
        obj = mesh_obj(
            f"SHELF-RING-{sid.replace('5F-', '')}-C{index + 1}", bm.verts, bm.faces,
            bm.materials, bm.face_mats, parent, {
                "kind": "shelf_part", "floor_id": "5F", "shelf_id": sid, "shelf_type": "ring",
                "bay_index": index + 1, "bay_count": columns, "tiers": 3, "face": "OUT",
                "segmentation": "equal-arc-length", "radius_m": radius, "depth_m": depth,
                "arc_start_plan_deg": plan_start, "arc_end_plan_deg": plan_end,
                "arc_length_m": radius * math.radians(span), "gap_center_plan_deg": gap_center,
                "gap_span_deg": 90.0,
            })
        result.append(obj)
        print(f"{obj.name}: radius={radius:.4f}, span={span:.4f}°, arc={radius*math.radians(span):.5f} m")
    parent["bays"] = columns
    parent["length_m"] = 2.0 * math.pi * radius
    parent["tiers"] = 3
    parent["depth_m"] = depth
    parent["ring_radius_m"] = radius
    parent["ring_gap_style"] = "equal-arc-length"
    return {
        "shelf_id": sid, "columns": columns, "radius_m": radius, "depth_m": depth,
        "span_deg": span, "arc_length_m": radius * math.radians(span),
        "gap_center_plan_deg": gap_center, "gap_span_deg": 90.0,
        "parts": len(result),
    }


# 1.1189 m = 27° at 2.374 m = 33.75° at 1.900 m; both rings use ~1.119 m columns.
LEFT_RADIUS = 2.374
RIGHT_RADIUS = 1.900
reports = [make_ring("5F-C101", LEFT_RADIUS, 10), make_ring("5F-C102", RIGHT_RADIUS, 8)]
marker = bpy.data.objects.new("RING-ROUND10-MARKER", None)
scene.collection.objects.link(marker)
marker["kind"] = "round10_marker"
scene["round10"] = json.dumps(reports, ensure_ascii=False)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT)
os.makedirs(os.path.dirname(GLB), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=GLB, export_format="GLB", export_extras=True, export_apply=True,
                          export_yup=True, export_cameras=False, export_lights=False,
                          export_animations=False, export_materials="EXPORT", export_texcoords=True,
                          export_normals=True, export_tangents=False)
os.makedirs(os.path.dirname(REPORT), exist_ok=True)
with open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(reports, fh, ensure_ascii=False, indent=1)
print("ROUND10 RING REBUILD COMPLETE")
