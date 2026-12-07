"""Round-9 modifications on the latest floor-5f.blend (user-annotated plan).

Rebuild rings from whole books and natural book-run gaps; delete green groups;
convert pink groups to double-sided no1; cut middle blocks vertically; fill four
curved wall gaps; unify side blocks; mirror the correct classical chamfer case.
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
from mathutils import Matrix, Vector, kdtree
from mathutils.geometry import tessellate_polygon

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument("--source", required=True)
p.add_argument("--original", required=True)
p.add_argument("--data", required=True)
p.add_argument("--out", required=True)
p.add_argument("--glb", required=True)
p.add_argument("--report", required=True)
args = p.parse_args(argv)
SOURCE, ORIGINAL, DATA = map(os.path.abspath, (args.source, args.original, args.data))
OUT, GLB, REPORT = map(os.path.abspath, (args.out, args.glb, args.report))
with open(DATA, encoding="utf-8") as fh:
    floor_data = json.load(fh)
floor = next(f for f in floor_data["floors"] if f["floor_id"] == "5F")
ORIGIN_X, ORIGIN_Y = floor["transform"]["plan_origin"]
ATRIUM = floor["details"]["atrium"]["center"]
SHELF_DATA = {s["shelf_id"]: s for s in floor["shelves"]}
FLOOR_Z, WALL_TOP = 18.0, 20.8


def plan_world(point):
    return ((point[0] - ORIGIN_X) / 1000.0, -(point[1] - ORIGIN_Y) / 1000.0)


def angle_delta(a, b):
    return (a - b + 180.0) % 360.0 - 180.0


def extract_original_ring_books():
    result = {}
    bpy.ops.wm.open_mainfile(filepath=ORIGINAL)
    for sid in ("5F-C101", "5F-C102"):
        obj = bpy.data.objects[sid + "_mesh"]
        mesh = obj.data
        parent = list(range(len(mesh.vertices)))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        groups = {}
        for poly in mesh.polygons:
            material = mesh.materials[poly.material_index]
            if not material or not material.name.startswith("Book_"):
                continue
            ids = list(poly.vertices)
            for v in ids[1:]:
                union(ids[0], v)
            root = find(ids[0])
            groups.setdefault(root, {"faces": [], "material": material.name, "vertices": set()})
            groups[root]["faces"].append(ids)
            groups[root]["vertices"].update(ids)
        books = []
        for group in groups.values():
            ids = sorted(group["vertices"])
            remap = {old: new for new, old in enumerate(ids)}
            vertices = [mesh.vertices[i].co.copy() for i in ids]
            faces = [tuple(remap[i] for i in face) for face in group["faces"]]
            raw_angles = [math.degrees(math.atan2(-v.y, v.x)) for v in vertices]
            reference_angle = raw_angles[0]
            angles = [reference_angle + angle_delta(a, reference_angle) for a in raw_angles]
            z = sum(v.z for v in vertices) / len(vertices)
            books.append({"vertices": vertices, "faces": faces, "material": group["material"],
                          "a0": min(angles), "a1": max(angles), "center": sum(angles) / len(angles),
                          "z": z, "tier": min(range(3), key=lambda i: abs(z - (0.12 + i * 0.28 + 0.10)))})
        result[sid] = books
    return result


ORIGINAL_RING_BOOKS = extract_original_ring_books()
bpy.ops.wm.open_mainfile(filepath=SOURCE)
scene = bpy.context.scene
if bpy.data.objects.get("RING-BUILD-MARKER"):
    raise RuntimeError("round-9 already applied; use the round-8 backup")
marker = bpy.data.objects.new("RING-BUILD-MARKER", None)
scene.collection.objects.link(marker)
marker["kind"] = "round9_marker"

module = types.ModuleType("floor_geometry_library")
module.__file__ = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "assets", "models", "eit-library", "cad-v1", "build_floor.py")
code = open(module.__file__, encoding="utf-8").read()
if code.rstrip().endswith("build()"):
    code = code.rstrip()[: -len("build()")]
sys.argv = [sys.argv[0], "--", "--data", DATA, "--floor", "5F", "--blend", OUT, "--glb", GLB]
exec(compile(code, module.__file__, "exec"), module.__dict__)
mat_names = {
    "charcoal": "ShelfCharcoal", "end_grey": "ShelfEndGrey", "silver": "ShelfSilver",
    "label_white": "ShelfLabelWhite", "maroon": "ShelfNoticeMaroon", "bookend": "ShelfBookendMetal",
    "dark_metal": "DarkMetal", "wood_panel": "WoodPanel", "wood_shelf": "ShelfWood",
    "black_shelf": "ShelfCharcoal", "walnut_dark": "WalnutDark", "brass": "Brass",
    "plaster": "RoomPlaster", "nook_top": "NookTableTop", "nook_base": "NookTableBase",
    "nook_chair": "NookChair", "white_metal": "WhiteMetal", "picture_light": "PictureLight",
}
for key, name in mat_names.items():
    module.MAT[key] = bpy.data.materials[name]
module.MAT["books"] = [bpy.data.materials[n] for n in ("Book_Red", "Book_Blue", "Book_Cream", "Book_Green", "Book_Ochre")]
module.MAT["classic_books"] = [bpy.data.materials[n] for n in ("Book_Red", "Book_Cream", "Book_Ochre")]
PLASTER, WOOD = bpy.data.materials["RoomPlaster"], bpy.data.materials["WoodPanel"]
COLLECTION = scene.collection


def recalc(obj, weld=True):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    if weld:
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-6)
        bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=1e-8)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def mesh_obj(name, vertices, faces, materials, face_mats=None, parent=None, extras=None):
    mesh = bpy.data.meshes.new(name + "_data")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    COLLECTION.objects.link(obj)
    for mat in materials:
        mesh.materials.append(mat)
    if face_mats:
        for poly, index in zip(mesh.polygons, face_mats):
            poly.material_index = index
    if parent:
        obj.parent = parent
    if extras:
        for key, value in extras.items():
            obj[key] = value
    return obj


def prism(name, outline_plan, z0, z1, material, extras=None):
    outline = [plan_world(pt) for pt in outline_plan]
    clean = []
    for pt in outline:
        if not clean or math.dist(pt, clean[-1]) > 1e-7:
            clean.append(pt)
    if math.dist(clean[0], clean[-1]) < 1e-7:
        clean.pop()
    area = sum(clean[i][0] * clean[(i + 1) % len(clean)][1] - clean[(i + 1) % len(clean)][0] * clean[i][1] for i in range(len(clean)))
    if area < 0:
        clean.reverse()
    n = len(clean)
    vertices = [(x, y, z) for z in (z0, z1) for x, y in clean]
    tris = tessellate_polygon([[Vector((x, y, 0)) for x, y in clean]])
    lookup = {(round(v[0], 7), round(v[1], 7)): i for i, v in enumerate(vertices[:n])}
    faces = []
    for tri in tris:
        ids = tuple(v if isinstance(v, int) else lookup[(round(v.x, 7), round(v.y, 7))] for v in tri)
        faces.append(tuple(reversed(ids)))
        faces.append(tuple(i + n for i in ids))
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    obj = mesh_obj(name, vertices, faces, [material], extras=extras)
    recalc(obj)
    return obj


def volume(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    value = bm.calc_volume(signed=False)
    bm.free()
    return value


GREEN = ["5F-C48", "5F-C50", "5F-C52", "5F-C54", "5F-C49", "5F-C51", "5F-C53", "5F-C55", "5F-C57", "5F-C59", "5F-C61", "5F-C63"]
deleted = []
for sid in GREEN:
    parent = bpy.data.objects.get(sid)
    if parent:
        for child in list(parent.children_recursive):
            deleted.append(child.name)
            bpy.data.objects.remove(child, do_unlink=True)
        deleted.append(parent.name)
        bpy.data.objects.remove(parent, do_unlink=True)

CUTS = {
    "BLOCK-MID-NW": [(40000, 28000, 41000, 35000), (22000, 46250, 29000, 47000)],
    "BLOCK-MID-NE": [(45000, 28000, 46225, 35000), (57500, 46250, 64500, 47000)],
    "BLOCK-MID-SW": [(22000, 50500, 29500, 51471), (40025, 63500, 41000, 70500)],
    "BLOCK-MID-SE": [(57500, 50500, 64500, 51584), (45000, 63500, 46225, 70500)],
}
cut_report = {}
for name, rectangles in CUTS.items():
    obj = bpy.data.objects[name]
    before = volume(obj)
    for x0, y0, x1, y1 in rectangles:
        cutter = prism("TEMP_CUTTER", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                       FLOOR_Z - 0.1, WALL_TOP + 0.1, PLASTER)
        mod = obj.modifiers.new("vertical_annotation_cut", "BOOLEAN")
        mod.operation, mod.solver, mod.object = "DIFFERENCE", "EXACT", cutter
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(cutter, do_unlink=True)
        recalc(obj)
    after = volume(obj)
    cut_report[name] = {"before_m3": before, "after_m3": after, "removed_m3": before - after, "cuts_mm": rectangles}
    if before - after <= 0.001:
        raise RuntimeError(f"cut removed no volume from {name}")

ARC_FILLS = {"WALL-ARC-FILL-NW": (218.719, 231.281), "WALL-ARC-FILL-NE": (308.719, 321.281),
             "WALL-ARC-FILL-SW": (128.719, 141.281), "WALL-ARC-FILL-SE": (38.719, 51.281)}
for name, (start, end) in ARC_FILLS.items():
    bm = module.ShelfMesh()
    bm.arc_sector(WOOD, 0.0, 0.0, 13.8, 14.2, math.radians(-end), math.radians(-start), FLOOR_Z, WALL_TOP, 48)
    obj = mesh_obj(name, bm.verts, bm.faces, bm.materials, bm.face_mats, extras={
        "kind": "increment_wall_patch", "floor_id": "5F", "start_plan_deg": start,
        "end_plan_deg": end, "radius_inner_m": 13.8, "radius_outer_m": 14.2,
        "floor_z_m": FLOOR_Z, "top_z_m": WALL_TOP})
    recalc(obj)

reference = bpy.data.objects["BLOCK-SIDE-EN"]
ref_pts = [reference.matrix_world @ Vector(c) for c in reference.bound_box]
ref_dims = tuple(max(p[i] for p in ref_pts) - min(p[i] for p in ref_pts) for i in range(3))
ref_x, ref_y, _ = ref_dims
if abs(ref_x - 5.614) > 0.01 or abs(ref_y - 3.454) > 0.01:
    raise RuntimeError(f"unexpected blue-star reference dimensions: {ref_dims}")
for name in ("BLOCK-SIDE-WN", "BLOCK-SIDE-WS", "BLOCK-SIDE-ES"):
    old = bpy.data.objects[name]
    pts = [old.matrix_world @ Vector(c) for c in old.bound_box]
    cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2.0
    contact_y = max(p.y for p in pts) if name == "BLOCK-SIDE-WN" else min(p.y for p in pts)
    new_min_y = contact_y - ref_y if name == "BLOCK-SIDE-WN" else contact_y
    new_max_y = contact_y if name == "BLOCK-SIDE-WN" else contact_y + ref_y
    x0, x1 = (cx - ref_x / 2) * 1000 + ORIGIN_X, (cx + ref_x / 2) * 1000 + ORIGIN_X
    y0, y1 = ORIGIN_Y - new_min_y * 1000, ORIGIN_Y - new_max_y * 1000
    extras = dict(old.items())
    bpy.data.objects.remove(old, do_unlink=True)
    prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], FLOOR_Z, WALL_TOP, PLASTER, extras)

src, dst = bpy.data.objects["5F-C12"], bpy.data.objects["5F-C13"]
src_parts = [c for c in src.children if c.get("kind") == "shelf_part"]
if len(src_parts) != 3:
    raise RuntimeError(f"C12 should have 3 classical columns, found {len(src_parts)}")
for child in list(dst.children):
    if child.get("kind") == "shelf_part":
        bpy.data.objects.remove(child, do_unlink=True)
mirror3 = Matrix.Diagonal((-1.0, 1.0, 1.0))
dst.location = (-src.location.x, src.location.y, src.location.z)
dst.rotation_euler = (mirror3 @ src.rotation_euler.to_matrix() @ mirror3).to_euler()
dst.scale = src.scale.copy()
for part in sorted(src_parts, key=lambda o: int(o.get("bay_index"))):
    data = part.data.copy()
    for vertex in data.vertices:
        vertex.co.x = -vertex.co.x
    extras = dict(part.items())
    extras["shelf_id"], extras["split_source"] = "5F-C13", "mirrored-from-5F-C12"
    obj = mesh_obj(part.name.replace("C12", "C13"), [], [], list(data.materials), parent=dst, extras=extras)
    obj.data = data
    obj.matrix_basis = part.matrix_basis.copy()
    recalc(obj, weld=False)

classic_empty_deleted = []
for obj in list(bpy.data.objects):
    if obj.get("kind") == "shelf" and obj.get("type") == "classic-long" and not any(c.type == "MESH" for c in obj.children):
        classic_empty_deleted.append(obj.name)
        bpy.data.objects.remove(obj, do_unlink=True)


def material_tree(bm):
    tree = kdtree.KDTree(len(bm.faces))
    for face in bm.faces:
        tree.insert(face.calc_center_median(), face.material_index)
    tree.balance()
    return tree


def cap(bm, tree):
    boundary = [e for e in bm.edges if e.is_boundary]
    if not boundary:
        return
    before = set(bm.faces)
    bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
    for face in bm.faces:
        if face not in before:
            _, index, _ = tree.find(face.calc_center_median())
            face.material_index = index


def cut_plane(bm, point, normal, tree):
    bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), dist=1e-6,
                           plane_co=Vector(point), plane_no=Vector(normal), clear_inner=True, clear_outer=False)
    cap(bm, tree)
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")


def split_no1(whole, record, parent):
    output = []
    for bay in range(3):
        x0, x1 = -1.5 + bay, -0.5 + bay
        for face_name, normal in (("F", (0, 1, 0)), ("B", (0, -1, 0))):
            bm = bmesh.new()
            bm.from_mesh(whole.data)
            tree = material_tree(bm)
            cut_plane(bm, (x0, 0, 0), (1, 0, 0), tree)
            cut_plane(bm, (x1, 0, 0), (-1, 0, 0), tree)
            cut_plane(bm, (0, 0, 0), normal, tree)
            sid = record["shelf_id"].replace("5F-", "")
            obj = mesh_obj(f"SHELF-1-{sid}-{face_name}{bay + 1}", [], [], list(whole.data.materials), parent=parent, extras={
                "kind": "shelf_part", "floor_id": "5F", "shelf_id": record["shelf_id"],
                "shelf_type": "no1", "bay_index": bay + 1, "bay_count": 3, "tiers": 6,
                "face": face_name, "double_sided": True, "bay_width_m": 1.0,
                "split_source": whole.name})
            bm.to_mesh(obj.data)
            bm.free()
            recalc(obj, weld=False)
            output.append(obj)
    return output


PINK = ["5F-C56", "5F-C58", "5F-C60", "5F-C62"]
pink_report = {}
for sid in PINK:
    parent = bpy.data.objects[sid]
    for child in list(parent.children):
        if child.get("kind") == "shelf_part":
            bpy.data.objects.remove(child, do_unlink=True)
    record = dict(SHELF_DATA[sid])
    record.update({"type": "no1", "type_name": "1号书柜", "length_m": 3.0, "depth_m": 0.58,
                   "bays": 3, "tiers": 6, "double_sided": True})
    parent["type"], parent["bays"], parent["tiers"], parent["double_sided"] = "no1", 3, 6, True
    bm = module.ShelfMesh()
    module.build_no1(bm, record, random.Random(sum(ord(c) for c in sid) * 7919))
    whole = mesh_obj(sid + "_whole_no1", bm.verts, bm.faces, bm.materials, bm.face_mats, parent=parent)
    parts = split_no1(whole, record, parent)
    bpy.data.objects.remove(whole, do_unlink=True)
    pink_report[sid] = len(parts)
    if len(parts) != 6:
        raise RuntimeError(f"pink no1 split failed for {sid}")

for obj in list(bpy.data.objects):
    if obj.get("kind") == "shelf_part" and obj.get("shelf_type") == "ring":
        bpy.data.objects.remove(obj, do_unlink=True)


def add_component(bm, component):
    material = bpy.data.materials[component["material"]]
    base = len(bm.verts)
    bm.verts.extend([tuple(v) for v in component["vertices"]])
    bm.faces.extend([tuple(base + i for i in face) for face in component["faces"]])
    bm._mats(material, len(component["faces"]))


def rebuild_ring(sid):
    record = SHELF_DATA[sid]
    parent = bpy.data.objects[sid]
    radius, depth = float(record["arc"]["radius_m"]), float(record["depth_m"])
    r_in, bays = radius - depth, int(record["bays"])
    gap_center = math.degrees(math.atan2(ATRIUM[1] - record["plan"][1], ATRIUM[0] - record["plan"][0]))
    kept = []
    for book in ORIGINAL_RING_BOOKS[sid]:
        deltas = [abs(angle_delta(a, gap_center)) for a in (book["a0"], book["a1"], book["center"])]
        if min(deltas) > 45.0:
            kept.append(book)
    kept.sort(key=lambda b: b["center"])
    start, average = gap_center + 45.0, 270.0 / bays
    for book in kept:
        if book["center"] < start:
            book["a0"] += 360.0
            book["a1"] += 360.0
            book["center"] += 360.0
    kept.sort(key=lambda b: b["center"])
    intervals = sorted((b["a0"], b["a1"]) for b in kept)
    merged = []
    for a0, a1 in intervals:
        if merged and a0 <= merged[-1][1] + 1e-9:
            merged[-1][1] = max(merged[-1][1], a1)
        else:
            merged.append([a0, a1])
    free_gaps = [(left[1], right[0]) for left, right in zip(merged[:-1], merged[1:]) if right[0] > left[1] + 1e-9]
    boundaries = [start]
    for i in range(1, bays):
        ideal = start + average * i
        candidates = []
        for gap_start, gap_end in free_gaps:
            mid = (gap_start + gap_end) / 2.0
            distance = abs(angle_delta(mid, ideal))
            if distance <= average * 0.38:
                gap_width = gap_end - gap_start
                score = distance / average - 0.65 * gap_width / average
                candidates.append((score, mid))
        if not candidates:
            candidates = [(abs(angle_delta((g0 + g1) / 2.0, ideal)) / average - 0.25 * (g1 - g0) / average, (g0 + g1) / 2.0) for g0, g1 in free_gaps]
        if not candidates:
            raise RuntimeError(f"no natural book gap near column {i} of {sid}")
        _, boundary = min(candidates)
        if boundary <= boundaries[-1] + 2.0:
            raise RuntimeError(f"degenerate book-run boundary in {sid}")
        boundaries.append(boundary)
    boundaries.append(start + 270.0)
    column_report = []
    for index in range(bays):
        a0, a1 = boundaries[index], boundaries[index + 1]
        books = [b for b in kept if a0 <= b["center"] < a1]
        if not books:
            raise RuntimeError(f"empty book-run column {sid} {index + 1}")
        for book in books:
            if book["a0"] < a0 - 1e-6 or book["a1"] > a1 + 1e-6:
                raise RuntimeError(f"book crosses natural column boundary in {sid} column {index + 1}")
        bm = module.ShelfMesh()
        local0, local1 = math.radians(-a1), math.radians(-a0)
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
        bm.cylinder(module.MAT["white_metal"], 1.72 * math.cos(mid), 1.72 * math.sin(mid), 0, 0.06, 0.045, 8)
        for book in books:
            add_component(bm, book)
        name = f"SHELF-RING-{sid.replace('5F-', '')}-C{index + 1}"
        obj = mesh_obj(name, bm.verts, bm.faces, bm.materials, bm.face_mats, parent=parent, extras={
            "kind": "shelf_part", "floor_id": "5F", "shelf_id": sid, "shelf_type": "ring",
            "bay_index": index + 1, "bay_count": bays, "tiers": 3, "face": "OUT",
            "segmentation": "actual-book-run-gaps", "arc_start_plan_deg": a0,
            "arc_end_plan_deg": a1, "arc_length_m": radius * math.radians(a1 - a0),
            "gap_center_plan_deg": gap_center, "gap_span_deg": 90.0,
            "book_count": len(books), "radius_m": radius})
        recalc(obj, weld=False)
        column_report.append({"name": name, "start_deg": a0, "end_deg": a1, "width_deg": a1 - a0,
                              "arc_length_m": radius * math.radians(a1 - a0), "books": len(books),
                              "tier_counts": [sum(1 for b in books if b["tier"] == tier) for tier in range(3)]})
    return {"columns": column_report, "gap_center": gap_center, "radius": radius, "depth": depth}


ring_report = {sid: rebuild_ring(sid) for sid in ("5F-C101", "5F-C102")}
scene["round9"] = "annotated ring/book-run rebuild, cuts, infills, side blocks, classics"
scene["round9_green_deleted"] = json.dumps(deleted)
scene["round9_classic_empty_deleted"] = json.dumps(classic_empty_deleted)
scene["round9_pink_no1"] = json.dumps(pink_report)
scene["round9_cut_report"] = json.dumps(cut_report)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT)
os.makedirs(os.path.dirname(GLB), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=GLB, export_format="GLB", export_extras=True, export_apply=True,
                          export_yup=True, export_cameras=False, export_lights=False,
                          export_animations=False, export_materials="EXPORT", export_texcoords=True,
                          export_normals=True, export_tangents=False)
report = {"green_deleted": deleted, "classic_empty_deleted": classic_empty_deleted,
          "pink_no1_parts": pink_report, "cut_report": cut_report, "arc_fills": ARC_FILLS,
          "side_reference_dims_m": ref_dims, "rings": ring_report}
os.makedirs(os.path.dirname(REPORT), exist_ok=True)
with open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=1)
print("ROUND9 BUILD COMPLETE")
print(" deleted", len(deleted), "classical empty", len(classic_empty_deleted), "pink", pink_report)
print(" rings", {k: len(v["columns"]) for k, v in ring_report.items()})
print(" saved", OUT)
print(" exported", GLB)
