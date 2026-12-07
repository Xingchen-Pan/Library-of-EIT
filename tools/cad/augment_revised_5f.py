"""Incremental 5F modelling on the manually revised Blender file.

Run with Blender 4.5:
  blender -b --python tools/cad/augment_revised_5f.py -- \
    --source assets/models/eit-library/cad-v1/floor-5f-revised.blend \
    --data assets/models/eit-library/cad-v1/floor-data.json \
    --out assets/models/eit-library/cad-v1/floor-5f.blend \
    --glb assets/models/eit-library/cad-v1/floor-5f.glb

The revised file is never saved. Existing parent empties and all non-shelf
objects are kept byte-for-byte in the scene. Existing shelf mesh children are
replaced by bay/face pieces (the user explicitly authorised this replacement).
New blocks use RoomPlaster; new walls use the existing WoodPanel material.
"""

import argparse
import math
import os
import random
import sys
import types

import bpy
import bmesh
from mathutils import Vector, kdtree
from mathutils.geometry import tessellate_polygon

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
parser.add_argument("--data", required=True)
parser.add_argument("--out", required=True)
parser.add_argument("--glb", required=True)
args = parser.parse_args(argv)

SOURCE = os.path.abspath(args.source)
DATA = os.path.abspath(args.data)
OUT = os.path.abspath(args.out)
GLB = os.path.abspath(args.glb)

bpy.ops.wm.open_mainfile(filepath=SOURCE)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0
scene.unit_settings.length_unit = "METERS"

if bpy.data.objects.get("BLOCK-MID-NW"):
    raise RuntimeError("incremental objects already exist; start again from floor-5f-revised.blend")

# ---------------------------------------------------------------------------
# Load the established shelf geometry functions without running build_floor().
# ---------------------------------------------------------------------------
module = types.ModuleType("floor_geometry_library")
module.__file__ = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "assets", "models", "eit-library", "cad-v1", "build_floor.py",
)
source_code = open(module.__file__, encoding="utf-8").read()
if source_code.rstrip().endswith("build()"):
    source_code = source_code.rstrip()[: -len("build()")]
sys.argv = [sys.argv[0], "--", "--data", DATA, "--floor", "5F", "--blend", OUT, "--glb", GLB]
exec(compile(source_code, module.__file__, "exec"), module.__dict__)

MAT_NAMES = {
    "charcoal": "ShelfCharcoal",
    "end_grey": "ShelfEndGrey",
    "silver": "ShelfSilver",
    "label_white": "ShelfLabelWhite",
    "maroon": "ShelfNoticeMaroon",
    "bookend": "ShelfBookendMetal",
    "dark_metal": "DarkMetal",
    "wood_panel": "WoodPanel",
    "wood_shelf": "ShelfWood",
    "black_shelf": "ShelfBlack",
    "walnut_dark": "WalnutDark",
    "brass": "Brass",
    "plaster": "RoomPlaster",
    "nook_top": "NookTableTop",
    "nook_base": "NookTableBase",
    "nook_chair": "NookChair",
    "white_metal": "WhiteMetal",
    "picture_light": "PictureLight",
}
for key, name in MAT_NAMES.items():
    material = bpy.data.materials.get(name)
    if material is None and key == "black_shelf":
        # the legacy generic builder is not used here; its unused material was
        # purged on the user's manual save, so alias it to the existing charcoal
        material = bpy.data.materials.get("ShelfCharcoal")
    if material is None:
        raise RuntimeError(f"required existing material is missing: {name}")
    module.MAT[key] = material
book_names = ["Book_Red", "Book_Blue", "Book_Cream", "Book_Green", "Book_Ochre"]
module.MAT["books"] = [bpy.data.materials[name] for name in book_names]
module.MAT["classic_books"] = [
    bpy.data.materials["Book_Red"],
    bpy.data.materials["Book_Cream"],
    bpy.data.materials["Book_Ochre"],
]

import json
with open(DATA, encoding="utf-8") as fh:
    floor_data = json.load(fh)
floor = next(item for item in floor_data["floors"] if item["floor_id"] == "5F")
ORIGIN_X, ORIGIN_Y = floor["transform"]["plan_origin"]
SHELF_DATA = {s["shelf_id"]: s for s in floor["shelves"]}
ATRIUM_CENTER = floor["details"]["atrium"]["center"]

FLOOR_Z = 18.0
WALL_TOP = max(
    max((obj.matrix_world @ Vector(corner)).z for corner in obj.bound_box)
    for obj in bpy.data.objects
    if obj.type == "MESH" and obj.get("kind") == "interior_wall"
)
if abs(FLOOR_Z - 18.0) > 1e-6 or abs(WALL_TOP - 20.8) > 1e-6:
    raise RuntimeError(f"unexpected measured levels: floor={FLOOR_Z}, wall_top={WALL_TOP}")

PLASTER = bpy.data.materials["RoomPlaster"]
WOOD_PANEL = bpy.data.materials["WoodPanel"]
COLLECTION = scene.collection
CREATED = []


def plan_world(point):
    return ((point[0] - ORIGIN_X) / 1000.0, -(point[1] - ORIGIN_Y) / 1000.0)


def mesh_object(name, vertices, faces, materials, face_materials=None, parent=None, extras=None):
    mesh = bpy.data.meshes.new(name + "_mesh_data")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    COLLECTION.objects.link(obj)
    for material in materials:
        mesh.materials.append(material)
    if face_materials is not None:
        for polygon, index in zip(mesh.polygons, face_materials):
            polygon.material_index = index
    if parent is not None:
        obj.parent = parent
    if extras:
        for key, value in extras.items():
            obj[key] = value
    CREATED.append(name)
    return obj


def recalc_closed(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # Arc/polyline joins may repeat a point within float tolerance; weld before
    # recalculating normals so every prism has exactly two faces per edge.
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-5)
    bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def prism(name, outline_plan, material, extras):
    """Closed prism from an arbitrary simple plan polygon, in world metres."""
    outline = [plan_world(point) for point in outline_plan]
    # remove consecutive duplicates
    cleaned = []
    for point in outline:
        if not cleaned or math.dist(point, cleaned[-1]) > 1e-7:
            cleaned.append(point)
    if len(cleaned) > 2 and math.dist(cleaned[0], cleaned[-1]) < 1e-7:
        cleaned.pop()
    outline = cleaned
    area = sum(
        outline[i][0] * outline[(i + 1) % len(outline)][1]
        - outline[(i + 1) % len(outline)][0] * outline[i][1]
        for i in range(len(outline))
    )
    if area < 0:
        outline.reverse()
    n = len(outline)
    vertices = [(x, y, z) for z in (FLOOR_Z, WALL_TOP) for x, y in outline]
    triangles = tessellate_polygon([[Vector((x, y, 0.0)) for x, y in outline]])
    # tessellate_polygon returns vectors into the supplied loop.
    lookup = {(round(v[0], 7), round(v[1], 7)): i for i, v in enumerate(vertices[:n])}
    faces = []
    for tri in triangles:
        indices = tuple(
            v if isinstance(v, int) else lookup[(round(v.x, 7), round(v.y, 7))]
            for v in tri
        )
        faces.append(tuple(reversed(indices)))
        faces.append(tuple(i + n for i in indices))
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    obj = mesh_object(name, vertices, faces, [material], extras=extras)
    recalc_closed(obj)
    return obj


def arc_points(radius, start_deg, end_deg, subdivisions=48):
    return [
        (
            ATRIUM_CENTER[0] + radius * math.cos(math.radians(start_deg + (end_deg - start_deg) * i / subdivisions)),
            ATRIUM_CENTER[1] + radius * math.sin(math.radians(start_deg + (end_deg - start_deg) * i / subdivisions)),
        )
        for i in range(subdivisions + 1)
    ]


# Inner arcs cover exactly two existing Atrium_Ring_Wall spans per block. Their
# radius is the measured wall outer face (14.2 m). The outer lines follow the
# blue sketch and are snapped to the original CAD wall coordinates where present.
MIDDLE_BLOCKS = {
    "BLOCK-MID-NW": {
        "arc": (193.281, 256.719),
        "outer": [(40078, 35682), (40562, 34525), (40525, 28602), (30502, 28565), (22400, 36939), (22400, 46746), (29375, 46272)],
        "shelves": ["5F-C96", "5F-C97"],
    },
    "BLOCK-MID-NE": {
        "arc": (283.281, 346.719),
        "outer": [(57020, 46746), (64000, 46746), (64000, 37505), (55521, 28565), (45725, 28565), (45725, 34525), (46407, 35682)],
        "shelves": ["5F-C98", "5F-C99"],
    },
    "BLOCK-MID-SW": {
        "arc": (103.281, 166.719),
        "outer": [(29375, 52728), (22400, 50971), (22400, 61038), (31379, 70200), (40525, 70200), (45725, 65796), (46393, 63318)],
        "shelves": ["5F-C94", "5F-C95"],
    },
    "BLOCK-MID-SE": {
        "arc": (13.281, 76.719),
        "outer": [(46407, 63318), (45725, 65796), (45725, 70247), (55144, 70247), (64000, 61038), (64000, 51122), (57895, 51084), (57020, 52762)],
        "shelves": ["5F-C93", "5F-C100"],
    },
}

for name, spec in MIDDLE_BLOCKS.items():
    start, end = spec["arc"]
    inner = arc_points(14200.0, start, end, 48)
    # Inner arc goes start -> end; the recorded outer polyline continues from
    # that same end back to the start, making one simple closed outline.
    outline = inner + spec["outer"][1:-1]
    prism(
        name,
        outline,
        PLASTER,
        {
            "kind": "increment_block",
            "block_role": "middle",
            "floor_id": "5F",
            "floor_z_m": FLOOR_Z,
            "top_z_m": WALL_TOP,
            "inner_radius_m": 14.2,
            "arc_start_deg": start,
            "arc_end_deg": end,
            "related_curved_shelves": ",".join(spec["shelves"]),
        },
    )

SIDE_BLOCKS = {
    "BLOCK-SIDE-WN": (10193, 43820, 15619, 47878),
    "BLOCK-SIDE-WS": (10193, 50745, 15732, 54980),
    "BLOCK-SIDE-EN": (70179, 43820, 75793, 47274),
    "BLOCK-SIDE-ES": (70254, 50066, 75868, 54980),
}
for name, (x0, y0, x1, y1) in SIDE_BLOCKS.items():
    prism(
        name,
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
        PLASTER,
        {
            "kind": "increment_block",
            "block_role": "side",
            "floor_id": "5F",
            "floor_z_m": FLOOR_Z,
            "top_z_m": WALL_TOP,
        },
    )

# Four walls use one consistent thickness and the actual wall top measured in
# the revised model. The block contact planes are exactly y=43820 / y=54980.
WALLS = {
    "WALL-RED-WN": {"group": "A", "x0": 10750, "x1": 19100, "y": 43700, "side": "north"},
    "WALL-RED-WS": {"group": "B", "x0": 10750, "x1": 19100, "y": 55100, "side": "south"},
    "WALL-RED-EN": {"group": "C", "x0": 67300, "x1": 75650, "y": 43700, "side": "north"},
    "WALL-RED-ES": {"group": "D", "x0": 67300, "x1": 75650, "y": 55100, "side": "south"},
}
WALL_THICKNESS = 0.24
for name, spec in WALLS.items():
    y0 = spec["y"] - 120
    y1 = spec["y"] + 120
    prism(
        name,
        [(spec["x0"], y0), (spec["x1"], y0), (spec["x1"], y1), (spec["x0"], y1)],
        WOOD_PANEL,
        {
            "kind": "increment_wall",
            "floor_id": "5F",
            "floor_z_m": FLOOR_Z,
            "top_z_m": WALL_TOP,
            "thickness_m": WALL_THICKNESS,
            "shelf_group": spec["group"],
            "book_side": spec["side"],
        },
    )

# ---------------------------------------------------------------------------
# Mesh partitioning helpers. They preserve the existing mesh and its books;
# only planar cuts and cap faces are added. No books are re-generated.
# ---------------------------------------------------------------------------
def material_kdtree(bm):
    bm.faces.ensure_lookup_table()
    tree = kdtree.KDTree(len(bm.faces))
    for face in bm.faces:
        tree.insert(face.calc_center_median(), face.material_index)
    tree.balance()
    return tree


def cap_boundaries(bm, material_tree):
    boundary = [edge for edge in bm.edges if edge.is_boundary]
    if not boundary:
        return
    before = set(bm.faces)
    bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
    for face in bm.faces:
        if face in before:
            continue
        _, index, _ = material_tree.find(face.calc_center_median())
        face.material_index = index


def cut_plane(bm, point, normal, material_tree):
    bmesh.ops.bisect_plane(
        bm,
        geom=list(bm.verts) + list(bm.edges) + list(bm.faces),
        dist=1e-6,
        plane_co=Vector(point),
        plane_no=Vector(normal),
        clear_inner=True,
        clear_outer=False,
    )
    cap_boundaries(bm, material_tree)
    loose = [vert for vert in bm.verts if not vert.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")


def part_from_bmesh(source, name, parent, extras, materials):
    obj = mesh_object(
        name,
        [],
        [],
        list(materials),
        parent=parent,
        extras=extras,
    )
    source.to_mesh(obj.data)
    obj.data.update()
    recalc_closed(obj)
    return obj


def straight_parts(mesh_obj, record, parent, naming):
    length = module.shelf_length(record)
    bays = max(1, int(record["bays"]))
    double = bool(record.get("double_sided"))
    parts = []
    for bay in range(bays):
        x0 = -length / 2.0 + length * bay / bays
        x1 = -length / 2.0 + length * (bay + 1) / bays
        for side_name, y0, y1 in (("F", 0.0, 1e6), ("B", -1e6, 0.0)) if double else (("S", -1e6, 1e6),):
            bm = bmesh.new()
            bm.from_mesh(mesh_obj.data)
            tree = material_kdtree(bm)
            cut_plane(bm, (x0, 0, 0), (1, 0, 0), tree)
            cut_plane(bm, (x1, 0, 0), (-1, 0, 0), tree)
            if double:
                cut_plane(bm, (0, 0, 0), (0, 1 if side_name == "F" else -1, 0), tree)
            if not bm.faces:
                bm.free()
                continue
            extras = {
                "kind": "shelf_part",
                "floor_id": "5F",
                "shelf_id": record["shelf_id"],
                "shelf_type": record["type"],
                "bay_index": bay + 1,
                "bay_count": bays,
                "face": side_name,
                "double_sided": double,
                "split_source": mesh_obj.name,
                "bay_width_m": length / bays,
                "book_side": record.get("wall_side", 1.0),
            }
            obj = part_from_bmesh(bm, naming(record, bay, side_name), parent, extras, mesh_obj.data.materials)
            parts.append(obj)
            bm.free()
    return parts


def angular_parts(mesh_obj, record, parent, naming, gap_center=None):
    arc = record["arc"]
    radius = float(arc["radius_m"])
    bays = max(1, int(record["bays"]))
    is_ring = record["type"] == "ring"
    if is_ring:
        center = (0.0, 0.0)
        # plan angle -> Blender angle is negated
        gap_blender = -math.radians(gap_center)
        start = gap_blender + math.pi / 4.0
        span_total = math.radians(270.0)
    else:
        center = (-radius, 0.0)
        span_total = math.radians(float(arc["span_deg"]))
        start = -span_total / 2.0
    parts = []
    for bay in range(bays):
        a0 = start + span_total * bay / bays
        a1 = start + span_total * (bay + 1) / bays
        bm = bmesh.new()
        bm.from_mesh(mesh_obj.data)
        tree = material_kdtree(bm)
        # CCW angular sector [a0, a1]
        cut_plane(bm, (center[0], center[1], 0), (-math.sin(a0), math.cos(a0), 0), tree)
        cut_plane(bm, (center[0], center[1], 0), (math.sin(a1), -math.cos(a1), 0), tree)
        if not bm.faces:
            bm.free()
            continue
        arc_length = radius * (a1 - a0)
        extras = {
            "kind": "shelf_part",
            "floor_id": "5F",
            "shelf_id": record["shelf_id"],
            "shelf_type": record["type"],
            "bay_index": bay + 1,
            "bay_count": bays,
            "face": "OUT",
            "double_sided": False,
            "split_source": mesh_obj.name,
            "arc_start_local_rad": a0,
            "arc_end_local_rad": a1,
            "arc_length_m": arc_length,
            "gap_center_plan_deg": gap_center if gap_center is not None else -1.0,
            "gap_span_deg": 90.0 if is_ring else 0.0,
        }
        obj = part_from_bmesh(bm, naming(record, bay, "OUT"), parent, extras, mesh_obj.data.materials)
        parts.append(obj)
        bm.free()
    return parts


def base_shelf_id(name):
    return name.split(".")[0]


def default_part_name(record, bay, face):
    sid = record["shelf_id"].replace("5F-", "")
    stype = record["type"]
    if stype == "no1":
        return f"SHELF-1-{sid}-{face}{bay + 1}"
    if stype == "no2":
        return f"SHELF-2-{sid}-{face}{bay + 1}"
    if stype == "no3":
        return f"SHELF-3-{sid}-C{bay + 1}"
    if stype == "curved-classic":
        return f"SHELF-CURVED-{sid}-C{bay + 1}"
    if stype == "ring":
        return f"SHELF-RING-{sid}-C{bay + 1}"
    return f"SHELF-CLASSIC-{sid}-C{bay + 1}"


# Build four whole 8-bay no3 cases, then split their meshes into the required
# 32 named column objects. This preserves the standard 3号 section exactly.
NEW_GROUPS = {}
for wall_name, spec in WALLS.items():
    group = spec["group"]
    cx = (spec["x0"] + spec["x1"]) / 2.0
    if spec["side"] == "north":
        # the wall lies south of the shelf centre in plan, i.e. towards -Y in
        # Blender; the back panel therefore uses wall_side=-1
        cy = spec["y"] - 120 - 225 - 8
        wall_side = -1.0
    else:
        cy = spec["y"] + 120 + 225 + 8
        wall_side = 1.0
    sid = f"5F-NEW3-{group}"
    record = {
        "shelf_id": sid,
        "type": "no3",
        "type_name": "3号书柜",
        "plan": [cx, cy],
        "rotation_deg": 0.0,
        "length_m": 8.0,
        "depth_m": 0.45,
        "bays": 8,
        "tiers": 6,
        "double_sided": False,
        "wall_side": wall_side,
        "wall_gap_mm": 8.0,
        "wall_mount": True,
        "attach": {"kind": "wall", "ref": wall_name},
    }
    SHELF_DATA[sid] = record
    x, y = plan_world(record["plan"])
    parent = bpy.data.objects.new(sid, None)
    COLLECTION.objects.link(parent)
    parent.location = (x, y, FLOOR_Z)
    for key, value in {
        "kind": "shelf",
        "floor_id": "5F",
        "shelf_id": sid,
        "type": "no3",
        "bays": 8,
        "tiers": 6,
        "double_sided": False,
        "wall_gap_mm": 8.0,
        "wall_mount": True,
        "attach_ref": wall_name,
    }.items():
        parent[key] = value
    mesh = module.ShelfMesh()
    module.build_no3(mesh, record, random.Random(3000 + ord(group)))
    whole = mesh_object(
        sid + "_whole",
        mesh.verts,
        mesh.faces,
        mesh.materials,
        mesh.face_mats,
        parent=parent,
        extras={"kind": "temporary_whole_shelf"},
    )
    def new_name(rec, bay, face, group=group):
        return f"SHELF-3-{group}{bay + 1}"
    parts = straight_parts(whole, record, parent, new_name)
    if len(parts) != 8:
        raise RuntimeError(f"new 3号 split failed for {group}: {len(parts)} parts")
    bpy.data.objects.remove(whole, do_unlink=True)
    NEW_GROUPS[group] = {"parent": parent, "record": record, "parts": parts}

# Split every shelf mesh that actually exists in the revised scene. Empty shelf
# placeholders intentionally deleted by the user remain empty; no layout is
# restored or moved.
split_summary = {}
ring_summary = {}
parents = [
    obj
    for obj in list(bpy.data.objects)
    if obj.get("kind") == "shelf" and not str(obj.get("shelf_id", "")).startswith("5F-NEW3-")
]
for parent in parents:
    sid = parent.get("shelf_id") or base_shelf_id(parent.name)
    base = base_shelf_id(sid)
    record = SHELF_DATA.get(base)
    if record is None:
        continue
    meshes = [child for child in parent.children if child.type == "MESH" and not child.name.startswith("Ring_Nook_")]
    if not meshes:
        split_summary[sid] = {"type": record["type"], "parts": 0, "note": "revised placeholder has no mesh; left empty"}
        continue
    if len(meshes) != 1:
        raise RuntimeError(f"unexpected shelf children for {sid}: {[m.name for m in meshes]}")
    mesh_obj = meshes[0]
    # Preserve the record ID for duplicated classic-long parents while keeping
    # the original parent itself unchanged.
    local_record = dict(record)
    local_record["shelf_id"] = sid
    if record["type"] == "ring":
        plan = record["plan"]
        gap_center = math.degrees(math.atan2(ATRIUM_CENTER[1] - plan[1], ATRIUM_CENTER[0] - plan[0]))
        parts = angular_parts(mesh_obj, local_record, parent, default_part_name, gap_center=gap_center)
        ring_summary[sid] = {
            "gap_center_plan_deg": gap_center,
            "gap_span_deg": 90.0,
            "parts": len(parts),
            "radius_m": record["arc"]["radius_m"],
            "arc_lengths_m": [part["arc_length_m"] for part in parts],
        }
    elif record["type"] == "curved-classic":
        parts = angular_parts(mesh_obj, local_record, parent, default_part_name)
    else:
        parts = straight_parts(mesh_obj, local_record, parent, default_part_name)
    expected = int(record["bays"]) * (2 if record.get("double_sided") else 1)
    if len(parts) != expected:
        raise RuntimeError(f"{sid}: split produced {len(parts)} parts, expected {expected}")
    bpy.data.objects.remove(mesh_obj, do_unlink=True)
    split_summary[sid] = {"type": record["type"], "parts": len(parts), "bays": int(record["bays"]), "double_sided": bool(record.get("double_sided"))}

# Export semantic extras and geometry. No materials are created by this script.
scene["increment_round"] = "5F revised incremental 2026-12-07"
scene["increment_wall_top_z_m"] = WALL_TOP
scene["increment_floor_z_m"] = FLOOR_Z
scene["increment_block_count"] = 8
scene["increment_new_no3_columns"] = 32
scene["increment_ring_gap_deg"] = 90.0
scene["increment_split_counts"] = json.dumps(split_summary, ensure_ascii=False)

# Purge only orphaned temporary mesh data; do not remove any scene objects.
for mesh in list(bpy.data.meshes):
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=OUT)
os.makedirs(os.path.dirname(GLB), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=GLB,
    export_format="GLB",
    export_extras=True,
    export_apply=True,
    export_yup=True,
    export_cameras=False,
    export_lights=False,
    export_animations=False,
    export_materials="EXPORT",
    export_texcoords=True,
    export_normals=True,
    export_tangents=False,
)

print("INCREMENT COMPLETE")
print("  floor_z", FLOOR_Z, "wall_top", WALL_TOP)
print("  new objects", len(CREATED))
print("  split parents", len(split_summary), "split parts", sum(v["parts"] for v in split_summary.values()))
print("  new no3", sum(len(v["parts"]) for v in NEW_GROUPS.values()))
print("  rings", ring_summary)
print("  saved", OUT)
print("  exported", GLB)
