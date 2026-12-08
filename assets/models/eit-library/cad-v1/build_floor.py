"""Build one library floor model in Blender and export it as GLB.

Usage (headless):
  blender -b --python build_floor.py -- --data floor-data.json --floor 5F \
      --blend floor-5f.blend --glb floor-5f.source.glb

The script reads the derived CAD geometry (millimetres, plan X/Y with Y pointing
south) and builds a single-floor glTF scene:

  EIT-Library (empty, building extras)
    5F (empty, floor extras, placed at elevation)
      Slab / FloorFinish / Walls_* / Facade / Entrances / Connectors
      Atrium_Railing / Atrium_Inlay / Ceiling / Signs / Plants
      Shelves
        5F-C01 (empty, shelf extras)
          5F-C01_mesh
      Doors / Furniture

Style is derived from on-site photos of the library: classical rotunda with
brass + dark wood + cream marble, coffered white ceiling and arched book niches;
reading zones with black metal shelving, herringbone wood floor and warm lamps.
Meshes stay semantic: shelf IDs, floors and pickable bounds are preserved.

glTF is Y-up; Blender is Z-up.  Blender X = plan X, Blender Y = -plan Y,
Blender Z = height.  The floor node sits at Y = elevation in the exported GLB.
"""

import argparse
import json
import math
import os
import random
import sys

import bpy

FONT_PATH = r"C:\Windows\Fonts\msyhbd.ttc"


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--floor", required=True)
    parser.add_argument("--blend", required=True)
    parser.add_argument("--glb", required=True)
    return parser.parse_args(argv)


ARGS = parse_args()
with open(ARGS.data, "r", encoding="utf-8") as fh:
    DATA = json.load(fh)
FLOOR = next(f for f in DATA["floors"] if f["floor_id"] == ARGS.floor)
ORIGIN_X, ORIGIN_Y = FLOOR["transform"]["plan_origin"]
ELEVATION = FLOOR["elevation_m"]
SCALE = FLOOR["transform"]["meters_per_unit"]
BUILDING_ID = DATA["asset"]["building_id"]
MODEL_VERSION = DATA["asset"]["model_version"]
FLOOR_ID = FLOOR["floor_id"]
ATRIUM = FLOOR.get("details", {}).get("atrium")
SHOW_DOME = FLOOR.get("details", {}).get("show_dome", True)
SHOW_PLANTS = FLOOR.get("details", {}).get("show_plants", True)
SHOW_DOORS = FLOOR.get("details", {}).get("show_doors", True)
ROOFS = FLOOR.get("details", {}).get("roofs", [])
ROOM_BLOCKS = FLOOR.get("details", {}).get("room_blocks", [])
INTERIOR_WALLS = FLOOR.get("details", {}).get("interior_walls", [])
ROOM_BLOCK_COLLECTION = FLOOR.get("details", {}).get("room_block_collection", "Room_Blocks")


def to_blender(plan):
    """Plan (mm, Y south) -> Blender (m, Y north)."""
    return ((plan[0] - ORIGIN_X) * SCALE, -(plan[1] - ORIGIN_Y) * SCALE)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0


def make_material(name, color, roughness=0.7, metallic=0.0, emission=None, strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next((node for node in mat.node_tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if emission is not None:
            bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
            bsdf.inputs["Emission Strength"].default_value = strength
    mat.diffuse_color = (*color, 1.0)
    return mat


def make_texture_material(name, image):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = next((node for node in nodes if node.type == "BSDF_PRINCIPLED"), None)
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Linear"
    tex.extension = "REPEAT"
    if bsdf is not None:
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.55
    return mat


def herringbone_image(size=384):
    """Generate a warm basket-weave parquet texture in memory."""
    img = bpy.data.images.new("ParquetWood", size, size, alpha=False)
    base = (0.56, 0.40, 0.25)
    pixels = [0.0] * (size * size * 4)
    tones = {}

    def tone(seed):
        if seed not in tones:
            rng = random.Random(seed)
            tones[seed] = 1.0 + rng.uniform(-0.15, 0.15)
        return tones[seed]

    block = size // 4
    plank = block // 4
    for y in range(size):
        for x in range(size):
            bx, by = x // block, y // block
            basket = (bx + by) % 2
            if basket == 0:  # horizontal planks
                row = y // plank
                joint = ((x // block) * 3 + row) % 4
                seed = bx * 991 + by * 37 + row * 7 + joint * 131
                f = tone(seed)
                shade = 0.92 + 0.08 * ((x // 7 + row) % 2)
            else:  # vertical planks
                col = x // plank
                joint = ((y // block) * 3 + col) % 4
                seed = bx * 613 + by * 89 + col * 11 + joint * 197
                f = tone(seed) * 0.9
                shade = 0.92 + 0.08 * ((y // 7 + col) % 2)
            grain = 1.0 + 0.03 * math.sin((x * 0.9 + y * 1.7 + seed) * 0.13)
            f *= grain * shade
            idx = (y * size + x) * 4
            pixels[idx + 0] = min(1.0, base[0] * f)
            pixels[idx + 1] = min(1.0, base[1] * f)
            pixels[idx + 2] = min(1.0, base[2] * f)
            pixels[idx + 3] = 1.0
    img.pixels = pixels
    img.file_format = "PNG"
    img.pack()
    return img


def add_quad(verts, faces, a, b, c, d):
    base = len(verts)
    verts.extend([a, b, c, d])
    faces.append((base, base + 1, base + 2, base + 3))


def add_box(verts, faces, x0, y0, x1, y1, z0, z1):
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    base = len(verts)
    verts.extend(v)
    faces.extend([
        (base + 0, base + 3, base + 2, base + 1),
        (base + 4, base + 5, base + 6, base + 7),
        (base + 0, base + 1, base + 5, base + 4),
        (base + 1, base + 2, base + 6, base + 5),
        (base + 2, base + 3, base + 7, base + 6),
        (base + 3, base + 0, base + 4, base + 7),
    ])


def add_box_m(verts, faces, mats, mat_index, x0, y0, x1, y1, z0, z1):
    base_faces = len(faces)
    add_box(verts, faces, x0, y0, x1, y1, z0, z1)
    mats.extend([mat_index] * (len(faces) - base_faces))


def add_cylinder(verts, faces, cx, cy, z0, z1, radius, segments=20):
    base = len(verts)
    for z in (z0, z1):
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((cx + radius * math.cos(a), cy + radius * math.sin(a), z))
    faces.append(tuple(base + i for i in range(segments - 1, -1, -1)))
    faces.append(tuple(base + segments + i for i in range(segments)))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((base + i, base + j, base + segments + j, base + segments + i))


def add_ring(verts, faces, cx, cy, r_in, r_out, z0, z1, segments=64):
    base = len(verts)
    for z in (z0, z1):
        for r in (r_in, r_out):
            for i in range(segments):
                a = 2 * math.pi * i / segments
                verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    # vertex index: level*2*seg + side*seg + i
    def idx(level, side, i):
        return base + level * 2 * segments + side * segments + i

    for i in range(segments):
        j = (i + 1) % segments
        faces.append((idx(1, 0, i), idx(1, 1, i), idx(1, 1, j), idx(1, 0, j)))  # top
        faces.append((idx(0, 0, i), idx(0, 0, j), idx(0, 1, j), idx(0, 1, i)))  # bottom
        faces.append((idx(0, 0, i), idx(1, 0, i), idx(1, 0, j), idx(0, 0, j)))  # inner
        faces.append((idx(0, 1, i), idx(0, 1, j), idx(1, 1, j), idx(1, 1, i)))  # outer


def add_arc_sector(verts, faces, cx, cy, r_in, r_out, a0, a1, z0, z1, segments=12):
    """closed annular sector prism between angles a0..a1 (radians)."""
    r_in, r_out = min(r_in, r_out), max(r_in, r_out)
    z0, z1 = min(z0, z1), max(z0, z1)
    segments = max(1, int(segments))
    n = segments + 1
    base = len(verts)
    for z in (z0, z1):
        for r in (r_in, r_out):
            for i in range(n):
                a = a0 + (a1 - a0) * i / segments
                verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))

    def idx(level, side, i):
        return base + level * 2 * n + side * n + i

    for i in range(segments):
        j = i + 1
        faces.append((idx(1, 0, i), idx(1, 1, i), idx(1, 1, j), idx(1, 0, j)))
        faces.append((idx(0, 0, i), idx(0, 0, j), idx(0, 1, j), idx(0, 1, i)))
        faces.append((idx(0, 0, i), idx(1, 0, i), idx(1, 0, j), idx(0, 0, j)))
        faces.append((idx(0, 1, i), idx(0, 1, j), idx(1, 1, j), idx(1, 1, i)))
    faces.append((idx(0, 0, 0), idx(0, 1, 0), idx(1, 1, 0), idx(1, 0, 0)))
    faces.append((idx(0, 1, segments), idx(0, 0, segments), idx(1, 0, segments), idx(1, 1, segments)))


def add_wall_box(verts, faces, p0, p1, thickness_m, height_m, z0=0.0):
    ax, ay = p0
    bx, by = p1
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length < 1e-4:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    half_t = thickness_m / 2.0
    ax -= ux * half_t
    ay -= uy * half_t
    bx += ux * half_t
    by += uy * half_t
    corners = [
        (ax + nx * half_t, ay + ny * half_t),
        (bx + nx * half_t, by + ny * half_t),
        (bx - nx * half_t, by - ny * half_t),
        (ax - nx * half_t, ay - ny * half_t),
    ]
    z1 = z0 + height_m
    base = len(verts)
    for x, y in corners:
        verts.append((x, y, z0))
    for x, y in corners:
        verts.append((x, y, z1))
    faces.extend([
        (base + 0, base + 3, base + 2, base + 1),
        (base + 4, base + 5, base + 6, base + 7),
        (base + 0, base + 1, base + 5, base + 4),
        (base + 1, base + 2, base + 6, base + 5),
        (base + 2, base + 3, base + 7, base + 6),
        (base + 3, base + 0, base + 4, base + 7),
    ])


def add_mesh_object(name, verts, faces, material, collection, extras=None, face_mats=None, materials=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.validate()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if materials is not None:
        for mat in materials:
            mesh.materials.append(mat)
        if face_mats is not None:
            for poly, mat_index in zip(mesh.polygons, face_mats):
                poly.material_index = mat_index
    elif material is not None:
        mesh.materials.append(material)
    if extras:
        for key, value in extras.items():
            obj[key] = value
    return obj


def add_empty(name, collection, location=(0.0, 0.0, 0.0), rotation_z=0.0, extras=None):
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.4
    collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (0.0, 0.0, rotation_z)
    if extras:
        for key, value in extras.items():
            obj[key] = value
    return obj


def parent_to(child, parent):
    child.parent = parent
    child.matrix_parent_inverse.identity()


def add_text_mesh(name, body, material, collection, location, rotation=(math.pi / 2, 0.0, 0.0), size=0.35, extrude=0.02):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body = body
    try:
        curve.font = bpy.data.fonts.load(FONT_PATH)
    except Exception:
        pass
    curve.size = size
    curve.extrude = extrude
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    obj = bpy.data.objects.new(name, curve)
    collection.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.view_layer.objects.active
    if obj.data.materials:
        obj.data.materials[0] = material
    else:
        obj.data.materials.append(material)
    obj.location = location
    obj.rotation_euler = rotation
    return obj


def add_tube(verts, faces, p0, p1, radius, segments=8):
    """Thin round tube between two 3D points (dome ribs, handrails)."""
    vx, vy, vz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    length = math.hypot(vx, vy, vz)
    if length < 1e-6:
        return
    ux, uy, uz = vx / length, vy / length, vz / length
    ref = (0.0, 0.0, 1.0) if abs(uz) < 0.9 else (1.0, 0.0, 0.0)
    ax = uy * ref[2] - uz * ref[1]
    ay = uz * ref[0] - ux * ref[2]
    az = ux * ref[1] - uy * ref[0]
    al = math.hypot(ax, ay, az) or 1.0
    ax, ay, az = ax / al, ay / al, az / al
    bx = uy * az - uz * ay
    by = uz * ax - ux * az
    bz = ux * ay - uy * ax
    base = len(verts)
    for p in (p0, p1):
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((
                p[0] + radius * (ax * math.cos(a) + bx * math.sin(a)),
                p[1] + radius * (ay * math.cos(a) + by * math.sin(a)),
                p[2] + radius * (az * math.cos(a) + bz * math.sin(a)),
            ))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((base + i, base + j, base + segments + j, base + segments + i))


def add_cylinder_m(verts, faces, mats, mat_index, cx, cy, z0, z1, radius, segments=10):
    base_faces = len(faces)
    add_cylinder(verts, faces, cx, cy, z0, z1, radius, segments)
    mats.extend([mat_index] * (len(faces) - base_faces))


def add_bar_xz(verts, faces, x0, z0, x1, z1, thickness, y0, y1):
    """A thin bar in the local X-Z plane, extruded along Y (for arch segments)."""
    dx, dz = x1 - x0, z1 - z0
    length = math.hypot(dx, dz)
    if length < 1e-6:
        return
    px, pz = -dz / length * thickness / 2, dx / length * thickness / 2
    corners = [
        (x0 + px, z0 + pz), (x1 + px, z1 + pz),
        (x1 - px, z1 - pz), (x0 - px, z0 - pz),
    ]
    base = len(verts)
    for y in (y0, y1):
        for x, z in corners:
            verts.append((x, y, z))
    faces.extend([
        (base + 0, base + 1, base + 2, base + 3),
        (base + 4, base + 7, base + 6, base + 5),
        (base + 0, base + 4, base + 5, base + 1),
        (base + 1, base + 5, base + 6, base + 2),
        (base + 2, base + 6, base + 7, base + 3),
        (base + 3, base + 7, base + 4, base + 0),
    ])


def add_cylinder_wall(verts, faces, cx, cy, radius, z0, z1, segments=72):
    base = len(verts)
    for z in (z0, z1):
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((cx + radius * math.cos(a), cy + radius * math.sin(a), z))
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((base + i, base + j, base + segments + j, base + segments + i))


def add_railing_ring(collection, parent, center, radius, z, name, brass, wood, post_count=36, seg=72):
    """Brass posts + dark wood handrail + brass mid rail around a circular void."""
    posts_v, posts_f = [], []
    hand_v, hand_f = [], []
    mid_v, mid_f = [], []
    for i in range(post_count):
        a = 2 * math.pi * i / post_count
        px = center[0] + (radius + 0.10) * math.cos(a)
        py = center[1] + (radius + 0.10) * math.sin(a)
        add_box(posts_v, posts_f, px - 0.028, py - 0.028, px + 0.028, py + 0.028, z, z + 1.10)
    for i in range(seg):
        a0 = 2 * math.pi * i / seg
        a1 = 2 * math.pi * (i + 1) / seg
        for verts_out, faces_out, rr, z0, z1, thick in (
            (hand_v, hand_f, radius + 0.10, z + 1.08, z + 1.16, 0.08),
            (mid_v, mid_f, radius + 0.10, z + 1.02, z + 1.06, 0.05),
            (mid_v, mid_f, radius + 0.10, z + 0.52, z + 0.56, 0.05),
        ):
            p0 = (center[0] + rr * math.cos(a0), center[1] + rr * math.sin(a0))
            p1 = (center[0] + rr * math.cos(a1), center[1] + rr * math.sin(a1))
            add_wall_box(verts_out, faces_out, p0, p1, thick, z1 - z0, z0)
    objects = [
        add_mesh_object(f"{name}_Brass", posts_v, posts_f, brass, collection, {"kind": "railing", "floor_id": FLOOR_ID}),
        add_mesh_object(f"{name}_Handrail", hand_v, hand_f, wood, collection, {"kind": "railing", "floor_id": FLOOR_ID}),
        add_mesh_object(f"{name}_Mid", mid_v, mid_f, brass, collection, {"kind": "railing", "floor_id": FLOOR_ID}),
    ]
    for obj in objects:
        parent_to(obj, parent)
    return objects


# ---------------------------------------------------------------------------
# 5F shelf typologies.  Each builder fills a ShelfMesh in the shelf node's local
# frame: +X = shelf length, +Y = shelf depth, +Z = up (the node itself is placed
# at the plan point with rotation_z = -rotation_deg, as before).
# ---------------------------------------------------------------------------

MAT = {}
WALL_SEGMENTS = []
RING_NOOKS = {}


class ShelfMesh:
    """Accumulates one shelf's geometry plus its per-face material indices."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.face_mats = []
        self.materials = []
        self._index = {}

    def mat(self, material):
        key = material.name
        idx = self._index.get(key)
        if idx is None:
            idx = len(self.materials)
            self._index[key] = idx
            self.materials.append(material)
        return idx

    def _mats(self, material, count):
        self.face_mats.extend([self.mat(material)] * count)

    def box(self, material, x0, y0, x1, y1, z0, z1):
        add_box_m(
            self.verts, self.faces, self.face_mats, self.mat(material),
            min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), min(z0, z1), max(z0, z1),
        )

    def cylinder(self, material, cx, cy, z0, z1, radius, segments=10):
        start = len(self.faces)
        add_cylinder(self.verts, self.faces, cx, cy, z0, z1, radius, segments)
        self._mats(material, len(self.faces) - start)

    def ring(self, material, r_in, r_out, z0, z1, segments=48):
        start = len(self.faces)
        add_ring(self.verts, self.faces, 0.0, 0.0, r_in, r_out, z0, z1, segments)
        self._mats(material, len(self.faces) - start)

    def bar_xz(self, material, x0, z0, x1, z1, thickness, y0, y1):
        start = len(self.faces)
        add_bar_xz(self.verts, self.faces, x0, z0, x1, z1, thickness, min(y0, y1), max(y0, y1))
        self._mats(material, len(self.faces) - start)

    def arc_sector(self, material, cx, cy, r0, r1, a0, a1, z0, z1, segments=8):
        r0, r1 = min(r0, r1), max(r0, r1)
        z0, z1 = min(z0, z1), max(z0, z1)
        segments = max(1, int(segments))
        base = len(self.verts)
        n = segments + 1
        for z in (z0, z1):
            for r in (r0, r1):
                for i in range(n):
                    a = a0 + (a1 - a0) * i / segments
                    self.verts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))

        def idx(level, side, i):
            return base + level * 2 * n + side * n + i

        for i in range(segments):
            j = i + 1
            self.faces.append((idx(1, 0, i), idx(1, 1, i), idx(1, 1, j), idx(1, 0, j)))
            self.faces.append((idx(0, 0, i), idx(0, 0, j), idx(0, 1, j), idx(0, 1, i)))
            self.faces.append((idx(0, 0, i), idx(1, 0, i), idx(1, 0, j), idx(0, 0, j)))
            self.faces.append((idx(0, 1, i), idx(0, 1, j), idx(1, 1, j), idx(1, 1, i)))
        self.faces.append((idx(0, 0, 0), idx(0, 1, 0), idx(1, 1, 0), idx(1, 0, 0)))
        self.faces.append((idx(0, 1, segments), idx(0, 0, segments), idx(1, 0, segments), idx(1, 1, segments)))
        self._mats(material, 4 * segments + 2)

    def arc_box(self, material, cx, cy, fi, r0, r1, t0, t1, z0, z1):
        r0, r1 = min(r0, r1), max(r0, r1)
        t0, t1 = min(t0, t1), max(t0, t1)
        z0, z1 = min(z0, z1), max(z0, z1)
        ca, sa = math.cos(fi), math.sin(fi)
        base = len(self.verts)
        for z in (z0, z1):
            for r, t in ((r0, t0), (r1, t0), (r1, t1), (r0, t1)):
                self.verts.append((cx + r * ca - t * sa, cy + r * sa + t * ca, z))
        self.faces.extend([
            (base + 0, base + 3, base + 2, base + 1),
            (base + 4, base + 5, base + 6, base + 7),
            (base + 0, base + 1, base + 5, base + 4),
            (base + 1, base + 2, base + 6, base + 5),
            (base + 2, base + 3, base + 7, base + 6),
            (base + 3, base + 0, base + 4, base + 7),
        ])
        self._mats(material, 6)

    def tube(self, material, p0, p1, radius, segments=8):
        start = len(self.faces)
        add_tube(self.verts, self.faces, p0, p1, radius, segments)
        self._mats(material, len(self.faces) - start)

    def quad(self, material, p0, p1, p2, p3):
        base = len(self.verts)
        self.verts.extend([p0, p1, p2, p3])
        self.faces.append((base, base + 1, base + 2, base + 3))
        self._mats(material, 1)

    def tri(self, material, p0, p1, p2):
        base = len(self.verts)
        self.verts.extend([p0, p1, p2])
        self.faces.append((base, base + 1, base + 2))
        self._mats(material, 1)

    def rot_box(self, material, cx, cy, angle, x0, y0, x1, y1, z0, z1):
        x0, x1 = min(x0, x1), max(x0, x1)
        y0, y1 = min(y0, y1), max(y0, y1)
        z0, z1 = min(z0, z1), max(z0, z1)
        ca, sa = math.cos(angle), math.sin(angle)
        base = len(self.verts)
        for z in (z0, z1):
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                self.verts.append((cx + x * ca - y * sa, cy + x * sa + y * ca, z))
        self.faces.extend([
            (base + 0, base + 3, base + 2, base + 1),
            (base + 4, base + 5, base + 6, base + 7),
            (base + 0, base + 1, base + 5, base + 4),
            (base + 1, base + 2, base + 6, base + 5),
            (base + 2, base + 3, base + 7, base + 6),
            (base + 3, base + 0, base + 4, base + 7),
        ])
        self._mats(material, 6)


def shelf_length(shelf):
    """Shelf record length in metres.

    `floor-data.json` now stores lengths in metres for every typology.  Older
    revisions stored the long classical runs and single-bay wall symbols in
    millimetres, so keep a defensive mm fallback for records above 100.  A few
    degenerate CAD X symbols collapse to a minimum one-bay unit.
    """
    stype = shelf.get("type")
    length = float(shelf["length_m"])
    if stype in ("classic-long", "no3"):
        if length > 100.0:
            length = length / 1000.0
        return length if length >= 0.3 else 0.45
    return length


def _nearest_wall_mm(point, segments):
    px, py = point
    best = 1.0e18
    for a, b in segments:
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 <= 1e-9 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
        d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        if d < best:
            best = d
    return best


def shelf_wall_side(shelf):
    """Which local +Y side the single-sided case backs onto (+1 / -1)."""
    if shelf.get("double_sided"):
        return 0.0
    stype = shelf.get("type")
    if stype in ("curved-classic", "ring"):
        return 0.0
    # round-6 data records the wall side explicitly (computed in
    # tools/cad/refine_5f_interior.py from the CAD door/wall layout)
    if shelf.get("wall_side"):
        return float(shelf["wall_side"])
    if stype == "classic-long":
        # north long wall of the classical reading room: books open south
        return 1.0
    if stype == "classic":
        # the two diagonal chamfer cases face the room interior
        return -1.0 if shelf["plan"][0] < ORIGIN_X else 1.0
    theta = math.radians(shelf["rotation_deg"])
    nx, ny = math.sin(theta), -math.cos(theta)
    reach = float(shelf["depth_m"]) * 500.0 + 300.0
    px, py = shelf["plan"]
    d_plus = _nearest_wall_mm((px + nx * reach, py + ny * reach), WALL_SEGMENTS)
    d_minus = _nearest_wall_mm((px - nx * reach, py - ny * reach), WALL_SEGMENTS)
    if min(d_plus, d_minus) <= 1000.0:
        return 1.0 if d_plus <= d_minus else -1.0
    return 1.0


def add_book_row_straight(bm, rng, pool, x0, x1, face_y, inward, z_base, max_h, fill=(0.74, 0.98)):
    """Fill a straight shelf board with deterministic book spines; returns run end."""
    span = x1 - x0
    if span <= 0.03:
        return x0
    x_end = x0 + span * rng.uniform(*fill)
    cursor = x0
    while cursor < x_end - 0.025:
        width = rng.uniform(0.024, 0.052)
        if cursor + width > x_end:
            break
        if rng.random() < 0.20:
            cursor += rng.uniform(0.02, 0.06)
            continue
        height = min(rng.uniform(0.16, 0.27), max_h)
        if height < 0.11:
            height = 0.11
        depth = rng.uniform(0.13, 0.185)
        y_other = face_y + inward * depth
        bm.box(rng.choice(pool), cursor, face_y, cursor + width, y_other, z_base, z_base + height)
        cursor += width + rng.uniform(0.005, 0.014)
    return cursor


def add_book_row_arc(bm, rng, pool, cx, cy, a0, a1, r_face, inward_radial, z_base, max_h, fill=(0.74, 0.98)):
    """Fill a curved shelf board with books standing radially (faces +X-side)."""
    span = a1 - a0
    if span <= 0.01:
        return
    r_mid = max(0.5, abs(r_face + inward_radial * 0.08))
    angle_end = a0 + span * rng.uniform(*fill)
    fi = a0 + 0.02 / r_mid
    while fi < angle_end:
        width = rng.uniform(0.024, 0.052)
        da = width / r_mid
        if fi + da > angle_end:
            break
        if rng.random() < 0.20:
            fi += da + 0.003 / r_mid
            continue
        height = min(rng.uniform(0.16, 0.27), max_h)
        if height < 0.11:
            height = 0.11
        depth = rng.uniform(0.13, 0.185)
        bm.arc_box(
            rng.choice(pool), cx, cy, fi + da * 0.5,
            r_face, r_face + inward_radial * depth,
            -width * 0.5, width * 0.5, z_base, z_base + height,
        )
        fi += da + rng.uniform(0.003, 0.008) / r_mid


def add_bookend(bm, material, x, face_y, inward, z, height=0.17, width=0.12, notch=False):
    """Light metal L-shaped bookend (optionally with a notch cut-out suggestion)."""
    y0 = min(face_y, face_y + inward * 0.16)
    y1 = max(face_y, face_y + inward * 0.16)
    if notch:
        bm.box(material, x, y0, x + 0.016, y1, z, z + height * 0.34)
        bm.box(material, x, y0, x + 0.016, y1, z + height * 0.56, z + height)
    else:
        bm.box(material, x, y0, x + 0.016, y1, z, z + height)
    bm.box(material, x, y0, x + width, y1, z, z + 0.012)


def build_no1(bm, shelf, rng):
    """1号书柜: double-sided 2.30 m island, charcoal steel, grey end panels."""
    length = shelf_length(shelf)
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = 2.30
    charcoal, end, dark = MAT["charcoal"], MAT["end_grey"], MAT["dark_metal"]
    bw = length / bays
    # solid light-grey gables rising just above the carcass
    bm.box(end, -length / 2, -depth / 2, -length / 2 + 0.04, depth / 2, 0.0, height + 0.02)
    bm.box(end, length / 2 - 0.04, -depth / 2, length / 2, depth / 2, 0.0, height + 0.02)
    bm.box(MAT["label_white"], -length / 2 - 0.016, -0.11, -length / 2 - 0.002, 0.11, height - 0.36, height - 0.06)
    # recessed dark plinth
    bm.box(dark, -length / 2 + 0.05, -depth / 2 + 0.06, length / 2 - 0.05, depth / 2 - 0.06, 0.0, 0.10)
    # central spine (back-to-back carcass) and bay dividers
    bm.box(charcoal, -length / 2 + 0.04, -0.012, length / 2 - 0.04, 0.012, 0.10, height)
    for k in range(1, bays):
        x = -length / 2 + k * bw
        bm.box(charcoal, x - 0.012, -depth / 2, x + 0.012, depth / 2, 0.10, height)
    step = (height - 0.05 - 0.12) / tiers
    be_rows = {(rng.randrange(bays), rng.randrange(tiers), rng.choice((1.0, -1.0))) for _ in range(2)}
    for i in range(tiers):
        z = 0.12 + i * step
        for side in (1.0, -1.0):
            bm.box(charcoal, -length / 2 + 0.04, side * 0.012, length / 2 - 0.04, side * (depth / 2 - 0.004), z - 0.02, z)
        max_h = min(0.27, step - 0.045)
        for k in range(bays):
            x0 = -length / 2 + k * bw + 0.03
            x1 = -length / 2 + (k + 1) * bw - 0.03
            for side in (1.0, -1.0):
                x_end = add_book_row_straight(
                    bm, rng, MAT["books"], x0, x1, side * (depth / 2 - 0.018), -side, z, max_h,
                )
                if (k, i, side) in be_rows:
                    add_bookend(
                        bm, MAT["bookend"], min(x_end, x1 - 0.14),
                        side * (depth / 2 - 0.02), -side, z, 0.17,
                    )
    bm.box(charcoal, -length / 2 + 0.02, -depth / 2 - 0.006, length / 2 - 0.02, depth / 2 + 0.006, height, height + 0.02)


def build_no2(bm, shelf, rng):
    """2号书柜: double-sided 1.25 m low island, charcoal body + silver top rail."""
    length = shelf_length(shelf)
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = 1.25
    charcoal, end, dark = MAT["charcoal"], MAT["end_grey"], MAT["dark_metal"]
    bw = length / bays
    bm.box(end, -length / 2, -depth / 2, -length / 2 + 0.04, depth / 2, 0.0, height)
    bm.box(end, length / 2 - 0.04, -depth / 2, length / 2, depth / 2, 0.0, height)
    bm.box(MAT["label_white"], -length / 2 - 0.014, -0.11, -length / 2 - 0.001, 0.11, height - 0.42, height - 0.28)
    bm.box(MAT["maroon"], -length / 2 - 0.014, -0.07, -length / 2 - 0.001, 0.07, height - 0.52, height - 0.45)
    bm.box(dark, -length / 2 + 0.05, -depth / 2 + 0.06, length / 2 - 0.05, depth / 2 - 0.06, 0.0, 0.08)
    bm.box(charcoal, -length / 2 + 0.04, -0.012, length / 2 - 0.04, 0.012, 0.08, height)
    for k in range(1, bays):
        x = -length / 2 + k * bw
        bm.box(charcoal, x - 0.012, -depth / 2, x + 0.012, depth / 2, 0.08, height)
    step = (height - 0.04 - 0.10) / tiers
    be_rows = {(rng.randrange(bays), rng.randrange(tiers), rng.choice((1.0, -1.0))) for _ in range(2)}
    for i in range(tiers):
        z = 0.10 + i * step
        for side in (1.0, -1.0):
            bm.box(charcoal, -length / 2 + 0.04, side * 0.012, length / 2 - 0.04, side * (depth / 2 - 0.004), z - 0.02, z)
        max_h = min(0.27, step - 0.04)
        for k in range(bays):
            x0 = -length / 2 + k * bw + 0.03
            x1 = -length / 2 + (k + 1) * bw - 0.03
            for side in (1.0, -1.0):
                x_end = add_book_row_straight(
                    bm, rng, MAT["books"], x0, x1, side * (depth / 2 - 0.018), -side, z, max_h,
                )
                if (k, i, side) in be_rows:
                    add_bookend(
                        bm, MAT["bookend"], min(x_end, x1 - 0.13),
                        side * (depth / 2 - 0.02), -side, z, 0.15, 0.10, notch=True,
                    )
    bm.box(MAT["silver"], -length / 2 - 0.008, -depth / 2 - 0.02, length / 2 + 0.008, depth / 2 + 0.02, height, height + 0.035)


def build_no3(bm, shelf, rng):
    """3号书柜: single-sided 2.35 m wall / run unit with back panel at the wall."""
    length = shelf_length(shelf)
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = 2.35
    wall = shelf_wall_side(shelf) or 1.0
    f = -wall  # open-face direction
    charcoal, dark = MAT["charcoal"], MAT["dark_metal"]
    bw = length / bays
    bm.box(charcoal, -length / 2, wall * (depth / 2 - 0.02), length / 2, wall * depth / 2, 0.0, height)
    bm.box(charcoal, -length / 2, -depth / 2, -length / 2 + 0.02, depth / 2, 0.0, height + 0.02)
    bm.box(charcoal, length / 2 - 0.02, -depth / 2, length / 2, depth / 2, 0.0, height + 0.02)
    bm.box(dark, -length / 2 + 0.04, -depth / 2 + 0.03, length / 2 - 0.04, depth / 2 - 0.03, 0.0, 0.10)
    for k in range(1, bays):
        x = -length / 2 + k * bw
        bm.box(charcoal, x - 0.012, -depth / 2, x + 0.012, depth / 2, 0.10, height)
    step = (height - 0.05 - 0.12) / tiers
    for i in range(tiers):
        z = 0.12 + i * step
        bm.box(charcoal, -length / 2 + 0.02, -depth / 2, length / 2 - 0.02, depth / 2, z - 0.02, z)
        bm.box(charcoal, -length / 2 + 0.02, f * (depth / 2 - 0.02), length / 2 - 0.02, f * depth / 2, z, z + 0.03)
        max_h = min(0.27, step - 0.045)
        for k in range(bays):
            x0 = -length / 2 + k * bw + 0.03
            x1 = -length / 2 + (k + 1) * bw - 0.03
            add_book_row_straight(bm, rng, MAT["books"], x0, x1, f * (depth / 2 - 0.03), -f, z, max_h)
    bm.box(charcoal, -length / 2, min(wall * depth / 2, f * (depth / 2 + 0.004)),
           length / 2, max(wall * depth / 2, f * (depth / 2 + 0.004)), height, height + 0.02)


def build_classic(bm, shelf, rng):
    """classic / classic-long: single-sided walnut bookcase, 2.85 m, 5 tiers."""
    length = shelf_length(shelf)
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = 2.85
    f = -(shelf_wall_side(shelf) or 1.0)  # open-face direction
    walnut, dark, shelf_wood = MAT["wood_panel"], MAT["walnut_dark"], MAT["wood_shelf"]
    bw = length / bays
    # carcass
    bm.box(dark, -length / 2, -f * depth / 2, length / 2, -f * (depth / 2 - 0.02), 0.0, height)
    bm.box(walnut, -length / 2, -depth / 2, -length / 2 + 0.04, depth / 2, 0.0, height)
    bm.box(walnut, length / 2 - 0.04, -depth / 2, length / 2, depth / 2, 0.0, height)
    # panelled plinth: base rail + top rail + stiles, recessed per-bay panel
    bm.box(walnut, -length / 2, -depth / 2, length / 2, depth / 2, 0.0, 0.06)
    bm.box(walnut, -length / 2, -f * depth / 2, length / 2, f * (depth / 2 - 0.03), 0.06, 0.30)
    bm.box(walnut, -length / 2 - 0.015, -depth / 2, length / 2 + 0.015, depth / 2, 0.30, 0.35)
    for k in range(bays + 1):
        x = -length / 2 + k * bw
        bm.box(walnut, x - 0.05, -f * (depth / 2 - 0.03), x + 0.05, f * depth / 2, 0.06, 0.30)
    for k in range(bays):
        x0 = -length / 2 + k * bw + 0.07
        x1 = -length / 2 + (k + 1) * bw - 0.07
        bm.box(dark, x0, f * (depth / 2 - 0.026), x1, f * (depth / 2 - 0.018), 0.10, 0.27)
    # tier boards
    levels = []
    for i in range(tiers):
        z = 0.40 + i * 0.42
        levels.append(z)
        bm.box(shelf_wood, -length / 2 + 0.04, -depth / 2 + 0.02, length / 2 - 0.04, depth / 2 - 0.02, z - 0.025, z)
    # vertical pilasters with three reeded grooves each
    pilasters = [-length / 2 + 0.045]
    pilasters += [-length / 2 + k * bw for k in range(1, bays)]
    pilasters.append(length / 2 - 0.045)
    for x in pilasters:
        bm.box(walnut, x - 0.045, f * (depth / 2 - 0.02), x + 0.045, f * (depth / 2 + 0.055), 0.35, height - 0.16)
        for g in (-0.026, 0.0, 0.026):
            bm.box(dark, x + g - 0.006, f * (depth / 2 + 0.02), x + g + 0.006, f * (depth / 2 + 0.062), 0.44, height - 0.22)
    # stepped projecting cornice + top cap
    for out, z0, z1 in ((0.02, height - 0.18, height - 0.12), (0.05, height - 0.12, height - 0.06), (0.08, height - 0.06, height)):
        bm.box(walnut, -length / 2 - out, -f * depth / 2, length / 2 + out, f * (depth / 2 + out), z0, z1)
    bm.box(walnut, -length / 2 - 0.10, -f * depth / 2, length / 2 + 0.10, f * (depth / 2 + 0.10), height, height + 0.03)
    # arched valance inside the top tier (short angled bars across each bay)
    spring = levels[-1] + 0.06
    for k in range(bays):
        bx = -length / 2 + (k + 0.5) * bw
        half = max(0.14, bw / 2 - 0.06)
        rise = min(0.30, half * 0.72)
        prev = None
        for seg in range(14):
            ang = math.pi - math.pi * seg / 13
            px = bx + half * math.cos(ang)
            pz = spring + rise * math.sin(ang)
            if prev is not None:
                bm.bar_xz(walnut, prev[0], prev[1], px, pz, 0.05, f * (depth / 2 + 0.006), f * (depth / 2 + 0.05))
            # joint filler so consecutive voussoirs never show cracks
            bm.box(walnut, px - 0.032, f * (depth / 2 + 0.004), px + 0.032, f * (depth / 2 + 0.052), pz - 0.032, pz + 0.032)
            prev = (px, pz)
    # books between the pilasters
    for i, z in enumerate(levels):
        max_h = min(0.27, 0.42 - 0.05)
        for k in range(bays):
            x0 = -length / 2 + k * bw + 0.058
            x1 = -length / 2 + (k + 1) * bw - 0.058
            add_book_row_straight(bm, rng, MAT["classic_books"], x0, x1, f * (depth / 2 - 0.032), -f, z, max_h)


def build_curved_classic(bm, shelf, rng):
    """微弧形古典书架: single-sided arc-swept walnut unit.

    Round-6 layout: the unit backs onto the curved corridor wall
    (r = arc.radius_m) and its book spines face inward, towards the atrium.
    """
    arc = shelf["arc"]
    radius = float(arc["radius_m"])  # wall inner face radius (13.8 m)
    depth = float(shelf["depth_m"])
    gap = float(shelf.get("wall_gap_mm", 8.0)) / 1000.0
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = float(shelf.get("height_m", 2.70))
    book_pool = MAT["grey_books"] if shelf.get("book") == "grey" else MAT["classic_books"]
    span = math.radians(float(arc["span_deg"]))
    half = span / 2.0
    cx, cy = -radius, 0.0
    r_back = radius - gap  # back panel sits against the wall
    r_front = r_back - depth  # open face towards the atrium
    segments = max(6, 3 * bays)
    walnut, dark, shelf_wood = MAT["wood_panel"], MAT["walnut_dark"], MAT["wood_shelf"]
    # curved back panel (wall side)
    bm.arc_sector(dark, cx, cy, r_back - 0.02, r_back, -half, half, 0.0, height, segments)
    # curved plinth, stepped
    bm.arc_sector(walnut, cx, cy, r_front - 0.03, r_back, -half, half, 0.0, 0.06, segments)
    bm.arc_sector(walnut, cx, cy, r_front, r_back, -half, half, 0.06, 0.16, segments)
    # curved shelf boards
    step = (height - 0.28 - 0.16) / tiers
    levels = []
    for i in range(tiers):
        z = 0.16 + i * step
        levels.append(z)
        bm.arc_sector(shelf_wood, cx, cy, r_front, r_back - 0.02, -half, half, z - 0.02, z, segments)
    # radial divisions and end panels
    for k in range(bays + 1):
        ang = -half + span * k / bays
        thickness = 0.02 if k in (0, bays) else 0.012
        bm.arc_box(walnut, cx, cy, ang, r_front, r_back - 0.01, -thickness, thickness, 0.16, height - 0.02)
    # books stand on the boards with their spines at the open (atrium) face
    delta = span / bays
    pad = 0.035 / max(0.5, radius - 0.1)
    max_h = min(0.27, step - 0.05)
    for k in range(bays):
        a0 = -half + k * delta + pad
        a1 = -half + (k + 1) * delta - pad
        for z in levels:
            add_book_row_arc(bm, rng, book_pool, cx, cy, a0, a1, r_front + 0.02, 1.0, z, max_h)
    # curved stepped cornice projecting over the open face
    for out, z0, z1 in ((0.02, height - 0.16, height - 0.10), (0.05, height - 0.10, height - 0.04), (0.08, height - 0.04, height)):
        bm.arc_sector(walnut, cx, cy, r_front - out, r_back, -half, half, z0, z1, segments)
    # thin brass picture-light bar + emissive strip under the cornice
    bm.arc_sector(MAT["brass"], cx, cy, r_front + 0.12, r_front + 0.17, -half, half, height - 0.26, height - 0.22, segments)
    bm.arc_sector(MAT["picture_light"], cx, cy, r_front + 0.12, r_front + 0.155, -half, half, height - 0.22, height - 0.205, segments)


def build_ring(bm, shelf, rng):
    """环形书柜: 1.05 m full ring; spines face the outer walkway, back panel
    faces the ring centre."""
    arc = shelf["arc"]
    radius = float(arc["radius_m"])
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = 1.05
    r_in = radius - depth
    charcoal = MAT["charcoal"]
    # white casters / feet
    for i in range(8):
        a = 2 * math.pi * (i + 0.5) / 8
        bm.cylinder(MAT["white_metal"], (radius - 0.18) * math.cos(a), (radius - 0.18) * math.sin(a), 0.0, 0.06, 0.045, 8)
    # body base band
    bm.ring(charcoal, r_in, radius, 0.06, 0.10, 48)
    # solid inner back panel, visible from the ring centre
    bm.ring(charcoal, r_in, r_in + 0.02, 0.06, 1.00, 48)
    # three book tiers
    step = 0.28
    levels = []
    for i in range(tiers):
        z = 0.12 + i * step
        levels.append(z)
        bm.ring(charcoal, r_in + 0.01, radius, z - 0.02, z, 48)
    # radial dividers
    for k in range(bays):
        ang = 2 * math.pi * k / bays
        bm.arc_box(charcoal, 0.0, 0.0, ang, r_in + 0.01, radius - 0.02, -0.012, 0.012, 0.06, 1.00)
    # books facing the outer walkway (spines at the outer radius)
    delta = 2 * math.pi / bays
    pad = 0.04 / max(0.5, radius - 0.1)
    max_h = min(0.27, step - 0.06)
    for k in range(bays):
        a0 = k * delta + pad
        a1 = (k + 1) * delta - pad
        for z in levels:
            add_book_row_arc(bm, rng, MAT["books"], 0.0, 0.0, a0, a1, radius - 0.02, -1.0, z, max_h)
    # overhanging flat annular countertop
    bm.ring(charcoal, r_in - 0.02, radius + 0.06, 0.99, height, 48)


def build_arc_low(bm, shelf, rng):
    """微弧形古典书架 (low arc case): 2-3 book rows, thick overhanging top.

    The unit stands free in the round study hall; its back is the arc at
    `arc.radius_m` and its book spines face the atrium centre.
    """
    arc = shelf["arc"]
    radius = float(arc["radius_m"])
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = float(shelf.get("height_m", 1.15))
    span = math.radians(float(arc["span_deg"]))
    half = span / 2.0
    cx, cy = -radius, 0.0
    r_back = radius
    r_front = radius - depth
    segments = max(8, 4 * bays)
    walnut, dark, shelf_wood = MAT["wood_panel"], MAT["walnut_dark"], MAT["wood_shelf"]
    # back panel and end cheeks
    bm.arc_sector(dark, cx, cy, r_back - 0.02, r_back, -half, half, 0.0, height, segments)
    for ang in (-half, half):
        bm.arc_box(walnut, cx, cy, ang, r_front, r_back, -0.015, 0.015, 0.0, height)
    # plinth: base rail, recessed panel, top rail
    bm.arc_sector(walnut, cx, cy, r_front - 0.015, r_back, -half, half, 0.0, 0.06, segments)
    bm.arc_sector(walnut, cx, cy, r_front + 0.02, r_back, -half, half, 0.06, 0.24, segments)
    bm.arc_sector(walnut, cx, cy, r_front - 0.015, r_back, -half, half, 0.24, 0.28, segments)
    for k in range(bays + 1):
        ang = -half + span * k / bays
        bm.arc_box(walnut, cx, cy, ang, r_front + 0.01, r_front + 0.05, -0.05, 0.05, 0.06, 0.24)
    # book boards + top slab
    step = (height - 0.28 - 0.06) / tiers
    levels = []
    for i in range(tiers):
        z = 0.28 + i * step
        levels.append(z)
        bm.arc_sector(shelf_wood, cx, cy, r_front + 0.01, r_back - 0.02, -half, half, z - 0.022, z, segments)
    bm.arc_sector(walnut, cx, cy, r_front - 0.055, r_back + 0.02, -half, half, height - 0.06, height - 0.02, segments)
    bm.arc_sector(walnut, cx, cy, r_front - 0.065, r_back + 0.03, -half, half, height - 0.02, height, segments)
    # bay pilasters with three reeded grooves on the face
    for k in range(bays + 1):
        ang = -half + span * k / bays
        thickness = 0.025 if k in (0, bays) else 0.014
        bm.arc_box(walnut, cx, cy, ang, r_front - 0.005, r_back - 0.01, -thickness, thickness, 0.28, height - 0.06)
        bm.arc_box(walnut, cx, cy, ang, r_front - 0.02, r_front + 0.03, -0.032, 0.032, 0.28, height - 0.06)
        for grooved in (-0.018, 0.0, 0.018):
            bm.arc_box(dark, cx, cy, ang + grooved / max(0.6, radius - 0.2), r_front - 0.028,
                       r_front - 0.02, -0.004, 0.004, 0.32, height - 0.10)
    # books, spines at the open face
    delta = span / bays
    pad = 0.04 / max(0.6, radius - 0.2)
    max_h = min(0.27, step - 0.05)
    for k in range(bays):
        a0 = -half + k * delta + pad
        a1 = -half + (k + 1) * delta - pad
        for z in levels:
            add_book_row_arc(bm, rng, MAT["classic_books"], cx, cy, a0, a1, r_front + 0.03, 1.0, z, max_h)


def build_arc_low_columns(shelf, rng):
    """One ShelfMesh per bay of a low arc case (2F rings 1-3).

    Splitting per column keeps the shelves editable/selectable by column like
    the 5F units; neighbouring columns share the half-pilaster at the joint,
    so the assembled case is watertight.
    """
    arc = shelf["arc"]
    radius = float(arc["radius_m"])
    depth = float(shelf["depth_m"])
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = float(shelf.get("height_m", 1.15))
    span = math.radians(float(arc["span_deg"]))
    half = span / 2.0
    sub = span / bays
    cx, cy = -radius, 0.0
    r_back = radius
    r_front = radius - depth
    walnut, dark, shelf_wood = MAT["wood_panel"], MAT["walnut_dark"], MAT["wood_shelf"]
    step = (height - 0.28 - 0.06) / tiers
    levels = [0.28 + i * step for i in range(tiers)]
    meshes = []
    for k in range(bays):
        bm = ShelfMesh()
        a0 = -half + k * sub
        a1 = a0 + sub
        seg = max(3, int(round(20 / bays)))
        bm.arc_sector(dark, cx, cy, r_back - 0.02, r_back, a0, a1, 0.0, height, seg)
        bm.arc_sector(walnut, cx, cy, r_front - 0.015, r_back, a0, a1, 0.0, 0.06, seg)
        bm.arc_sector(walnut, cx, cy, r_front + 0.02, r_back, a0, a1, 0.06, 0.24, seg)
        bm.arc_sector(walnut, cx, cy, r_front - 0.015, r_back, a0, a1, 0.24, 0.28, seg)
        for z in levels:
            bm.arc_sector(shelf_wood, cx, cy, r_front + 0.01, r_back - 0.02, a0, a1,
                          z - 0.022, z, seg)
        bm.arc_sector(walnut, cx, cy, r_front - 0.055, r_back + 0.02, a0, a1,
                      height - 0.06, height - 0.02, seg)
        bm.arc_sector(walnut, cx, cy, r_front - 0.065, r_back + 0.03, a0, a1,
                      height - 0.02, height, seg)
        # half-pilaster at each end, one groove per half
        for ang, t0, t1 in ((a0, 0.0, 0.0125), (a1, -0.0125, 0.0)):
            bm.arc_box(walnut, cx, cy, ang, r_front - 0.005, r_back - 0.01, t0, t1,
                       0.28, height - 0.06)
            bm.arc_box(walnut, cx, cy, ang, r_front - 0.02, r_front + 0.03, t0, t1,
                       0.28, height - 0.06)
            bm.arc_box(dark, cx, cy, ang + (0.006 if t1 > 0 else -0.006) / max(0.6, radius - 0.2),
                       r_front - 0.028, r_front - 0.02, -0.004, 0.004, 0.32, height - 0.10)
        # plinth stile halves
        for ang, t0, t1 in ((a0, 0.0, 0.025), (a1, -0.025, 0.0)):
            bm.arc_box(walnut, cx, cy, ang, r_front + 0.01, r_front + 0.05, t0, t1, 0.06, 0.24)
        pad = 0.04 / max(0.6, radius - 0.2)
        max_h = min(0.27, step - 0.05)
        for z in levels:
            add_book_row_arc(bm, rng, MAT["classic_books"], cx, cy, a0 + pad, a1 - pad,
                             r_front + 0.03, 1.0, z, max_h)
        meshes.append(bm)
    return meshes


def build_arc_wall_columns(shelf, rng):
    """One ShelfMesh per bay of the 5F-style wall case (2F outer ring)."""
    arc = shelf["arc"]
    radius = float(arc["radius_m"])
    depth = float(shelf["depth_m"])
    gap = float(shelf.get("wall_gap_mm", 10.0)) / 1000.0
    bays = max(1, int(shelf["bays"]))
    tiers = max(1, int(shelf["tiers"]))
    height = float(shelf.get("height_m", 2.70))
    span = math.radians(float(arc["span_deg"]))
    half = span / 2.0
    sub = span / bays
    cx, cy = -radius, 0.0
    r_back = radius - gap
    r_front = r_back - depth
    walnut, dark, shelf_wood = MAT["wood_panel"], MAT["walnut_dark"], MAT["wood_shelf"]
    step = (height - 0.28 - 0.16) / tiers
    levels = [0.16 + i * step for i in range(tiers)]
    meshes = []
    for k in range(bays):
        bm = ShelfMesh()
        a0 = -half + k * sub
        a1 = a0 + sub
        seg = max(4, int(round(28 / bays)))
        bm.arc_sector(dark, cx, cy, r_back - 0.02, r_back, a0, a1, 0.0, height, seg)
        bm.arc_sector(walnut, cx, cy, r_front - 0.03, r_back, a0, a1, 0.0, 0.06, seg)
        bm.arc_sector(walnut, cx, cy, r_front, r_back, a0, a1, 0.06, 0.16, seg)
        for z in levels:
            bm.arc_sector(shelf_wood, cx, cy, r_front, r_back - 0.02, a0, a1,
                          z - 0.02, z, seg)
        for ang, t0, t1 in ((a0, 0.0, 0.01), (a1, -0.01, 0.0)):
            bm.arc_box(walnut, cx, cy, ang, r_front, r_back - 0.01, t0, t1,
                       0.16, height - 0.02)
        for out, z0, z1 in ((0.02, height - 0.16, height - 0.10),
                            (0.05, height - 0.10, height - 0.04),
                            (0.08, height - 0.04, height)):
            bm.arc_sector(walnut, cx, cy, r_front - out, r_back, a0, a1, z0, z1, seg)
        bm.arc_sector(MAT["brass"], cx, cy, r_front + 0.12, r_front + 0.17, a0, a1,
                      height - 0.26, height - 0.22, seg)
        bm.arc_sector(MAT["picture_light"], cx, cy, r_front + 0.12, r_front + 0.155, a0, a1,
                      height - 0.22, height - 0.205, seg)
        pad = 0.035 / max(0.5, radius - 0.1)
        max_h = min(0.27, step - 0.05)
        for z in levels:
            add_book_row_arc(bm, rng, MAT["grey_books"], cx, cy, a0 + pad, a1 - pad,
                             r_front + 0.02, 1.0, z, max_h)
        meshes.append(bm)
    return meshes


def build_arc_desk(desk):
    """微弧形古典阅读桌 + 座椅: curved desk with a brass-railed book ledge."""
    arc = desk["arc"]
    radius = float(arc["radius_m"])  # outer edge of the desk top
    depth = float(desk["depth_m"])
    span = math.radians(float(arc["span_deg"]))
    half = span / 2.0
    seats = max(1, int(desk["seats"]))
    cx, cy = -radius, 0.0
    r_in = radius - depth
    segments = max(10, 3 * seats)
    wood, dark, brass = MAT["wood_panel"], MAT["walnut_dark"], MAT["brass"]
    leather = MAT["leather"]
    verts, faces, mats = [], [], []
    bm = ShelfMesh()
    # top, apron, panels, legs
    bm.arc_sector(wood, cx, cy, r_in - 0.02, radius, -half, half, 0.74, 0.78, segments)
    bm.arc_sector(dark, cx, cy, r_in, radius - 0.03, -half, half, 0.66, 0.74, segments)
    bm.arc_sector(dark, cx, cy, r_in + 0.01, r_in + 0.04, -half, half, 0.18, 0.74, segments)
    # pedestal legs at every seat division
    for k in range(seats + 1):
        ang = -half + 2.0 * half * k / seats
        bm.arc_box(dark, cx, cy, ang, r_in + 0.03, radius - 0.05, -0.035, 0.035, 0.0, 0.74)
        bm.arc_box(wood, cx, cy, ang, r_in - 0.005, radius, -0.04, 0.04, 0.60, 0.66)
    # The bookcase behind the desk finishes flush; the brass reading-light bar
    # stands directly on the desk edge against it (see the side-view photo):
    # slim brass posts on dark base plates carry a round brass tube, with the
    # warm linear light tucked underneath.
    lamp_r = r_in + 0.075
    lamp_z = 1.07
    post_count = max(3, seats // 2 + 1)
    for k in range(post_count):
        ang = -half + 2.0 * half * (k + 0.5) / post_count
        px = cx + lamp_r * math.cos(ang)
        py = cy + lamp_r * math.sin(ang)
        phi = ang - math.pi / 2.0
        bm.rot_box(MAT["dark_metal"], px, py, phi, -0.080, -0.048, 0.080, 0.048, 0.777, 0.782)
        bm.cylinder(brass, px, py, 0.782, lamp_z, 0.009, 8)
    lamp_seg = max(10, 2 * segments)
    prev = None
    for k in range(lamp_seg + 1):
        ang = -half + 2.0 * half * k / lamp_seg
        point = (cx + lamp_r * math.cos(ang), cy + lamp_r * math.sin(ang), lamp_z)
        if prev is not None:
            bm.tube(brass, prev, point, 0.013, 8)
        prev = point
    bm.arc_sector(MAT["picture_light"], cx, cy, lamp_r - 0.008, lamp_r + 0.008,
                  -half, half, lamp_z - 0.020, lamp_z - 0.013, segments)
    # chairs on the outer side, backs outward, facing the desk
    for k in range(seats):
        ang = -half + 2.0 * half * (k + 0.5) / seats
        rho = radius + 0.30
        px = cx + rho * math.cos(ang)
        py = cy + rho * math.sin(ang)
        phi = ang - math.pi / 2.0
        bm.rot_box(leather, px, py, phi, -0.23, -0.21, 0.23, 0.21, 0.44, 0.49)
        bm.rot_box(leather, px, py, phi, -0.23, 0.18, 0.23, 0.225, 0.49, 0.99)
        bm.rot_box(dark, px, py, phi, -0.235, 0.175, 0.235, 0.23, 0.30, 0.44)
        bm.rot_box(dark, px, py, phi, -0.235, 0.215, 0.235, 0.235, 0.93, 0.99)
        for lx in (-0.19, 0.19):
            for ly in (-0.16, 0.16):
                bm.rot_box(dark, px, py, phi, lx - 0.018, ly - 0.018, lx + 0.018, ly + 0.018, 0.0, 0.44)
    return bm


def _lerp_table(table, t):
    if t <= table[0][0]:
        return table[0][1]
    for (t0, v0), (t1, v1) in zip(table, table[1:]):
        if t <= t1:
            f = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * f
    return table[-1][1]


HULL_BEAM = [
    (0.00, 0.300), (0.05, 0.365), (0.14, 0.405), (0.28, 0.420), (0.42, 0.418),
    (0.56, 0.395), (0.70, 0.345), (0.80, 0.270), (0.88, 0.190), (0.94, 0.115), (1.00, 0.020),
]
HULL_KEEL = [
    (0.00, 0.315), (0.06, 0.235), (0.14, 0.130), (0.24, 0.045), (0.34, 0.010),
    (0.48, 0.000), (0.62, 0.015), (0.74, 0.055), (0.84, 0.135), (0.92, 0.250), (1.00, 0.430),
]
HULL_SHEER = [
    (0.00, 1.120), (0.06, 1.060), (0.14, 0.975), (0.24, 0.890), (0.36, 0.805),
    (0.50, 0.760), (0.64, 0.775), (0.76, 0.825), (0.86, 0.905), (0.94, 1.000), (1.00, 1.090),
]


def add_junk_hull(bm, loa, beam, mats):
    """Loft a simplified Ningbo junk hull; +X = bow, z measured from the keel."""
    stations = 20
    us = [0.0, 0.10, 0.22, 0.36, 0.52, 0.68, 0.84, 1.0]
    grid = []
    for i in range(stations + 1):
        t = i / stations
        x = -loa / 2.0 + loa * t
        hb = _lerp_table(HULL_BEAM, t) * (beam / 0.84)
        zk = _lerp_table(HULL_KEEL, t)
        zs = _lerp_table(HULL_SHEER, t)
        row = {"t": t, "x": x, "hb": hb, "zk": zk, "zs": zs, "port": [], "star": []}
        for u in us:
            w = hb * math.sin(math.pi / 2.0 * (u ** 0.72))
            z = zk + (zs - zk) * u
            row["port"].append((-w, z))
            row["star"].append((w, z))
        grid.append(row)
    # hull skin, painted in bands (red bottom / black topsides / white sheer)
    for i in range(stations):
        a, b = grid[i], grid[i + 1]
        for j in range(len(us) - 1):
            for side in ("port", "star"):
                p0 = (a["x"], a[side][j][0], a[side][j][1])
                p1 = (a["x"], a[side][j + 1][0], a[side][j + 1][1])
                p2 = (b["x"], b[side][j + 1][0], b[side][j + 1][1])
                p3 = (b["x"], b[side][j][0], b[side][j][1])
                zc = (p0[2] + p1[2] + p2[2] + p3[2]) / 4.0
                # green topside panels at bow and stern, painted on the hull itself
                if j >= len(us) - 2 and (i >= stations - 4 or i <= 2):
                    mat = mats["green"]
                elif zc < 0.165:
                    mat = mats["red"]
                else:
                    mat = mats["black"]
                bm.quad(mat, p0, p1, p2, p3)
    # deck: one flat strip between the two deck edges
    for i in range(stations):
        a, b = grid[i], grid[i + 1]
        w0 = max(0.01, a["hb"] - 0.055)
        w1 = max(0.01, b["hb"] - 0.055)
        zd0 = a["zs"] - 0.14
        zd1 = b["zs"] - 0.14
        bm.quad(mats["deck"], (a["x"], -w0, zd0), (a["x"], w0, zd0),
                (b["x"], w1, zd1), (b["x"], -w1, zd1))
    # smooth white sheer stripe following the hull surface
    def sec_point(row, u, side):
        w = row["hb"] * math.sin(math.pi / 2.0 * (u ** 0.72))
        z = row["zk"] + (row["zs"] - row["zk"]) * u
        return (row["x"], (-w if side == "port" else w) * 1.004, z)

    for i in range(stations):
        a, b = grid[i], grid[i + 1]
        for side in ("port", "star"):
            bm.quad(mats["white"], sec_point(a, 0.745, side), sec_point(a, 0.865, side),
                    sec_point(b, 0.865, side), sec_point(b, 0.745, side))
    # transom cap, painted green
    stern = grid[0]
    pts = [(stern["x"], y, z) for y, z in stern["port"]] + [
        (stern["x"], y, z) for y, z in reversed(stern["star"])
    ]
    center = (stern["x"], 0.0, (stern["zk"] + stern["zs"]) / 2.0)
    for k in range(len(pts) - 1):
        bm.tri(mats["green"], center, pts[k], pts[k + 1])
    return grid


def add_battened_sail(bm, mat, mast_x, mast_z, chord, drop, peak_rise, camber=0.10, battens=9, yaw=0.0):
    """One battened junk sail: a cambered quad grid with batten strips."""
    tack = (mast_x + 0.26, 0.0, mast_z + 0.62)
    throat = (mast_x + 0.03, 0.0, mast_z + drop)
    peak = (mast_x - chord, 0.0, mast_z + drop + peak_rise)
    clew = (mast_x - chord * 1.06, 0.0, mast_z + 0.34)
    nu, nv = 8, 10
    grid = []
    for iu in range(nu + 1):
        fu = iu / nu
        luff = (tack[0] + (throat[0] - tack[0]) * fu, tack[2] + (throat[2] - tack[2]) * fu)
        leech = (clew[0] + (peak[0] - clew[0]) * fu, clew[2] + (peak[2] - clew[2]) * fu)
        row = []
        for iv in range(nv + 1):
            fv = iv / nv
            x = luff[0] + (leech[0] - luff[0]) * fv
            z = luff[1] + (leech[1] - luff[1]) * fv
            y = camber * math.sin(math.pi * fv) * (0.35 + 0.65 * fu)
            dx = x - mast_x
            row.append((mast_x + dx * math.cos(yaw) - y * math.sin(yaw),
                        y * math.cos(yaw) + dx * math.sin(yaw), z))
        grid.append(row)
    for iu in range(nu):
        for iv in range(nv):
            bm.quad(mat, grid[iu][iv], grid[iu][iv + 1], grid[iu + 1][iv + 1], grid[iu + 1][iv])
    # battens run across the sail (port/starboard faces both get one strip)
    for k in range(1, battens):
        iu = min(nu, max(1, round(k * nu / battens)))
        row = grid[iu]
        for iv in range(nv):
            x0, y0, z0 = row[iv]
            x1, y1, z1 = row[iv + 1]
            for sign in (-1.0, 1.0):
                bm.quad(
                    MAT["batten"],
                    (x0, y0 + sign * 0.006, z0 - 0.016), (x1, y1 + sign * 0.006, z1 - 0.016),
                    (x1, y1 + sign * 0.006, z1 + 0.016), (x0, y0 + sign * 0.006, z0 + 0.016),
                )


def _bl_angle(bearing_deg):
    """Compass bearing -> Blender XY angle (bearing runs clockwise from +Y)."""
    return math.pi / 2.0 - math.radians(bearing_deg)


def add_arched_wall_bay(verts, faces, face_mats, material, cx, cy, a_center, r_in, r_out,
                        half_pitch_m, spring_z, arch_radius_m, top_z, arch_segments=26):
    """One arcade bay: full-pitch spandrel wall with a semicircular opening.

    The 2D profile (arc-length, height) is tessellated and extruded between the
    two wall radii, so the intrados stays smooth and the bay meets its
    neighbours exactly.
    """
    from mathutils import Vector
    from mathutils.geometry import tessellate_polygon

    profile = [
        (-half_pitch_m, spring_z),
        (-half_pitch_m, top_z),
        (half_pitch_m, top_z),
        (half_pitch_m, spring_z),
    ]
    for k in range(arch_segments + 1):
        phi = math.pi * k / arch_segments
        profile.append((arch_radius_m * math.cos(phi), spring_z + arch_radius_m * math.sin(phi)))
    pts = []
    for point in profile:
        if not pts or abs(point[0] - pts[-1][0]) > 1e-9 or abs(point[1] - pts[-1][1]) > 1e-9:
            pts.append(point)
    if abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    area = sum(
        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        for i in range(len(pts))
    )
    if area < 0:
        pts.reverse()
    tris = tessellate_polygon([[Vector((x, y, 0.0)) for x, y in pts]])
    if not tris:
        raise RuntimeError("arcade bay tessellation failed")
    base = len(verts)
    r_mid = (r_in + r_out) / 2.0
    for x, y in pts:
        ang = a_center + x / r_mid
        verts.append((cx + r_in * math.cos(ang), cy + r_in * math.sin(ang), y))
    for x, y in pts:
        ang = a_center + x / r_mid
        verts.append((cx + r_out * math.cos(ang), cy + r_out * math.sin(ang), y))
    n = len(pts)
    start = len(faces)
    for a, b, c in tris:
        faces.append((base + c, base + b, base + a))
        faces.append((base + n + a, base + n + b, base + n + c))
    for i in range(n):
        j = (i + 1) % n
        x0, _ = pts[i]
        x1, _ = pts[j]
        # the two vertical bay edges are shared with the neighbouring bays
        if abs(abs(x0) - half_pitch_m) < 1e-6 and abs(abs(x1) - half_pitch_m) < 1e-6:
            continue
        faces.append((base + i, base + j, base + n + j, base + n + i))
    face_mats.extend([material] * (len(faces) - start))


def build_atrium_hall(collection, floor, mats):
    """2F round study hall: inlay, 20-bay arcade, podium, junk, display books."""
    hall = FLOOR["details"]["atrium_hall"]
    cx, cy = 0.0, 0.0
    R = float(hall["radius_mm"]) * SCALE
    wall_t = float(hall["wall_thickness_mm"]) * SCALE
    height = float(hall["wall_height_m"])
    spring = float(hall["arch_spring_m"])
    bays = int(hall["bays"])
    pier_start = float(hall["pier_start_bearing_deg"])
    pier_w = float(hall["pier_width_mm"]) * SCALE
    r_in, r_out = R, R + wall_t
    pitch = 2.0 * math.pi / bays
    arch_r = (pitch * R - pier_w) / 2.0
    half_pitch = pitch * R / 2.0
    platform = hall["platform"]
    r1 = float(platform["lower_radius_mm"]) * SCALE
    h1 = float(platform["lower_height_m"])
    r2 = float(platform["upper_radius_mm"]) * SCALE
    h2 = float(platform["upper_height_m"])
    boat = hall["boat"]
    loa = float(boat["loa_mm"]) * SCALE
    beam = float(boat["beam_mm"]) * SCALE

    group = add_empty("Atrium_Hall", collection, extras={"kind": "atrium_hall", "floor_id": FLOOR_ID})
    parent_to(group, floor)

    # ---- floor inlay: stone bands + radial joints ------------------------
    inlay = ShelfMesh()
    for ring_mm in hall.get("inlay_rings_mm", [3100.0, 6475.0, 9850.0]):
        radius_m = float(ring_mm) / 1000.0
        inlay.ring(mats["stone"], radius_m - 0.05, radius_m + 0.05, 0.004, 0.012, 96)
    # two extra bands framing the corridor: outside ring 3, inside ring 4
    extra_half = float(hall.get("extra_ring_width_mm", 160.0)) / 2e3
    for ring_mm in hall.get("extra_rings_mm", []):
        radius_m = float(ring_mm) / 1000.0
        inlay.ring(mats["stone"], radius_m - extra_half, radius_m + extra_half, 0.004, 0.012, 128)
    # radial joints as thin wall boxes, out to the new floor edge
    jv, jf = [], []
    joint_outer = (float(hall.get("floor_radius_mm", 14350.0)) - 150.0) / 1000.0
    if hall.get("show_floor_joints", True):
        for k in range(36):
            b = 10.0 * k
            p0 = (3.2 * math.sin(math.radians(b)), 3.2 * math.cos(math.radians(b)))
            p1 = (joint_outer * math.sin(math.radians(b)), joint_outer * math.cos(math.radians(b)))
            add_wall_box(jv, jf, p0, p1, 0.014, 0.006, 0.0)
    inlay_obj = add_mesh_object("Atrium_Hall_Inlay", inlay.verts, inlay.faces, None, collection,
                                materials=inlay.materials, face_mats=inlay.face_mats)
    parent_to(inlay_obj, group)
    if jv:
        joints_obj = add_mesh_object("Atrium_Hall_Joints", jv, jf, mats["joint"], collection,
                                     {"kind": "floor_inlay", "floor_id": FLOOR_ID})
        parent_to(joints_obj, group)

    # ---- arcade -----------------------------------------------------------
    arcade = add_empty("Atrium_Arcade", collection, extras={"kind": "arcade", "floor_id": FLOOR_ID})
    parent_to(arcade, group)
    niche_depth = 0.35
    r_niche = r_in + niche_depth
    # solid outer drum: the bay arches are 0.35 m deep niches, not through holes
    if hall.get("show_arcade_backing", True):
        outer_v, outer_f = [], []
        add_ring(outer_v, outer_f, cx, cy, r_niche, r_out, 0.0, height, 72)
        outer = add_mesh_object("Arcade_OuterWall", outer_v, outer_f, mats["stone_wall"],
                                collection, {"kind": "arcade_wall", "floor_id": FLOOR_ID})
        parent_to(outer, arcade)

    piers_v, piers_f = [], []
    pier_half = math.degrees((pier_w / 2.0) / r_in)
    for k in range(bays):
        b = pier_start + 360.0 * k / bays
        add_arc_sector(piers_v, piers_f, cx, cy, r_in, r_niche,
                       _bl_angle(b - pier_half), _bl_angle(b + pier_half), 0.0, spring, 10)
    piers = add_mesh_object("Arcade_Piers", piers_v, piers_f, mats["stone_wall"], collection,
                            {"kind": "arcade_pier", "floor_id": FLOOR_ID})
    parent_to(piers, arcade)

    arches_v, arches_f, arches_m = [], [], []
    for k in range(bays):
        b = 360.0 * k / bays
        add_arched_wall_bay(arches_v, arches_f, arches_m, 0, cx, cy, _bl_angle(b), r_in, r_niche,
                            half_pitch, spring, arch_r, height, 26)
    arches = add_mesh_object("Arcade_Arches", arches_v, arches_f, mats["stone_wall"], collection,
                             {"kind": "arcade_arch", "floor_id": FLOOR_ID})
    parent_to(arches, arcade)

    ent_v, ent_f = [], []
    add_ring(ent_v, ent_f, cx, cy, r_in - 0.06, r_out + 0.06, height - 0.14, height, 72)
    add_ring(ent_v, ent_f, cx, cy, r_in - 0.02, r_out + 0.02, height - 0.20, height - 0.14, 72)
    ent = add_mesh_object("Arcade_Entablature", ent_v, ent_f, mats["stone_wall"], collection,
                          {"kind": "arcade_entablature", "floor_id": FLOOR_ID})
    parent_to(ent, arcade)

    # ---- outermost ring: 5F-style continuous wood wall + infill panels ----
    outer = hall.get("outer_ring")
    if outer:
        ring_group = add_empty("Outer_Ring", collection,
                               extras={"kind": "outer_ring", "floor_id": FLOOR_ID})
        parent_to(ring_group, group)
        r_wall_in = float(outer["r_inner_mm"]) / 1000.0
        r_wall_out = float(outer["r_outer_mm"]) / 1000.0
        wall_h = float(outer["height_m"])
        wall_v, wall_f = [], []
        for band in outer["bands"]:
            b0 = float(band["start"])
            b1 = b0 + float(band["span"])
            add_arc_sector(wall_v, wall_f, cx, cy, r_wall_in, r_wall_out,
                           _bl_angle(b0), _bl_angle(b1), 0.0, wall_h, 32)
        wall_obj = add_mesh_object("Outer_Ring_Wall", wall_v, wall_f, mats["wood_panel"],
                                   collection, {"kind": "outer_ring_wall", "floor_id": FLOOR_ID})
        parent_to(wall_obj, ring_group)
        fill_front = float(outer["fill_front_mm"]) / 1000.0
        fill_h = float(outer["shelf_height_m"])
        fill_v, fill_f = [], []
        for fill in outer["fills"]:
            b0 = float(fill["start"])
            b1 = b0 + float(fill["span"])
            add_arc_sector(fill_v, fill_f, cx, cy, fill_front, r_wall_in,
                           _bl_angle(b0), _bl_angle(b1), 0.0, fill_h, 16)
        fill_obj = add_mesh_object("Outer_Ring_Fills", fill_v, fill_f, mats["wood_panel"],
                                   collection, {"kind": "outer_ring_fill", "floor_id": FLOOR_ID})
        parent_to(fill_obj, ring_group)
        # dark skirting along the panel face
        skirt_v, skirt_f = [], []
        for fill in outer["fills"]:
            b0 = float(fill["start"])
            b1 = b0 + float(fill["span"])
            add_arc_sector(skirt_v, skirt_f, cx, cy, fill_front - 0.01, fill_front + 0.02,
                           _bl_angle(b0), _bl_angle(b1), 0.0, 0.10, 12)
        skirt_obj = add_mesh_object("Outer_Ring_Skirting", skirt_v, skirt_f,
                                    mats["walnut_dark"], collection,
                                    {"kind": "outer_ring_fill", "floor_id": FLOOR_ID})
        parent_to(skirt_obj, ring_group)

    # ---- podium -----------------------------------------------------------
    podium = add_empty("Podium", collection, extras={"kind": "podium", "floor_id": FLOOR_ID})
    parent_to(podium, group)
    base = ShelfMesh()
    base.cylinder(mats["walnut_dark"], 0, 0, 0.0, 0.12, r1 - 0.14, 72)
    add_obj = add_mesh_object("Podium_Base", base.verts, base.faces, None, collection,
                              materials=base.materials, face_mats=base.face_mats)
    parent_to(add_obj, podium)
    body = ShelfMesh()
    body.cylinder(mats["wood_panel"], 0, 0, 0.12, h1 - 0.10, r1 - 0.05, 72)
    body.ring(mats["walnut_dark"], r1 - 0.052, r1 - 0.042, 0.26, 0.275, 72)
    body.ring(mats["walnut_dark"], r1 - 0.052, r1 - 0.042, h1 - 0.30, h1 - 0.285, 72)
    body_obj = add_mesh_object("Podium_Body", body.verts, body.faces, None, collection,
                               materials=body.materials, face_mats=body.face_mats)
    parent_to(body_obj, podium)
    top = ShelfMesh()
    top.cylinder(mats["wood_shelf"], 0, 0, h1 - 0.10, h1, r1, 72)
    top.cylinder(mats["wood_shelf"], 0, 0, h1, h1 + 0.02, r1 - 0.03, 72)
    top_obj = add_mesh_object("Podium_Top", top.verts, top.faces, None, collection,
                              materials=top.materials, face_mats=top.face_mats)
    parent_to(top_obj, podium)
    upper = ShelfMesh()
    upper.cylinder(mats["walnut_dark"], 0, 0, h1 + 0.02, h1 + 0.09, r2 - 0.10, 72)
    upper.cylinder(mats["wood_panel"], 0, 0, h1 + 0.09, h2 - 0.08, r2 - 0.03, 72)
    upper.cylinder(mats["wood_shelf"], 0, 0, h2 - 0.08, h2, r2, 72)
    upper_obj = add_mesh_object("Podium_Upper", upper.verts, upper.faces, None, collection,
                                materials=upper.materials, face_mats=upper.face_mats)
    parent_to(upper_obj, podium)

    # solid mahogany cradle, aligned with the hull centreline: a plinth plus a
    # saddle whose top follows the keel, so the boat rests directly on it
    keel_z = h2 + 0.26
    cradle_phi = math.radians(90.0 - float(boat["bearing_deg"]))
    cradle = ShelfMesh()
    cradle.rot_box(mats["walnut_dark"], 0, 0, cradle_phi, -0.92, -0.30, 0.92, 0.30, h2, h2 + 0.08)
    saddle_steps = 14
    for i in range(saddle_steps):
        x0 = -0.92 + 1.84 * i / saddle_steps
        x1 = -0.92 + 1.84 * (i + 1) / saddle_steps
        t = ((x0 + x1) / 2.0 + loa / 2.0) / loa
        keel_local = _lerp_table(HULL_KEEL, max(0.0, min(1.0, t)))
        cradle.rot_box(mats["wood_shelf"], 0, 0, cradle_phi, x0, -0.24, x1, 0.24,
                       h2 + 0.08, keel_z + keel_local - 0.004)
    cradle_obj = add_mesh_object("Boat_Cradle", cradle.verts, cradle.faces, None, collection,
                                 materials=cradle.materials, face_mats=cradle.face_mats)
    parent_to(cradle_obj, podium)

    # ---- boat ------------------------------------------------------------
    boat_group = add_empty(
        "Boat", collection, location=(0.0, 0.0, keel_z),
        rotation_z=math.radians(90.0 - float(boat["bearing_deg"])),
        extras={"kind": "boat", "floor_id": FLOOR_ID, "loa_m": loa},
    )
    parent_to(boat_group, group)
    hull_mats = {
        "red": mats["hull_red"], "black": mats["hull_black"], "green": mats["hull_green"],
        "white": mats["hull_white"], "deck": mats["deck"],
    }
    hull = ShelfMesh()
    grid = add_junk_hull(hull, loa, beam, hull_mats)
    hull_obj = add_mesh_object("Boat_Hull", hull.verts, hull.faces, None, collection,
                               materials=hull.materials, face_mats=hull.face_mats)
    parent_to(hull_obj, boat_group)

    def deck_z_at(x):
        t = (x + loa / 2.0) / loa
        return _lerp_table(HULL_SHEER, max(0.0, min(1.0, t))) - 0.14

    masts = ShelfMesh()
    mast_specs = [
        (float(boat.get("fore_x_m", 1.02)), float(boat["deck_mast_fore_m"]), 7.0),
        (0.10, float(boat["deck_mast_main_m"]), 0.0),
        (float(boat.get("mizzen_x_m", -1.28)), float(boat["deck_mast_mizzen_m"]), -8.0),
    ]
    mast_tops = []
    for x, mast_h, rake in mast_specs:
        deck = deck_z_at(x)
        top = (x + math.sin(math.radians(rake)) * mast_h, 0.0, deck + math.cos(math.radians(rake)) * mast_h)
        masts.tube(mats["walnut_dark"], (x, 0.0, deck - 0.05), top, 0.038, 8)
        masts.tube(mats["walnut_dark"], (x, 0.0, deck + 0.05), (x, 0.0, deck + 0.10), 0.055, 8)
        mast_tops.append(top)
    for top in mast_tops:
        masts.cylinder(mats["brass"], top[0], top[1], top[2] - 0.05, top[2] + 0.04, 0.035, 8)
    masts_obj = add_mesh_object("Boat_Masts", masts.verts, masts.faces, None, collection,
                                materials=masts.materials, face_mats=masts.face_mats)
    parent_to(masts_obj, boat_group)

    sails = ShelfMesh()
    add_battened_sail(sails, mats["sail"], 0.10, deck_z_at(0.10), 1.95, 2.10, 0.55,
                      battens=9, yaw=math.radians(-7.0))
    add_battened_sail(sails, mats["sail"], 1.02, deck_z_at(1.02), 1.35, 1.50, 0.38,
                      battens=8, yaw=math.radians(5.0))
    add_battened_sail(sails, mats["sail"], -1.28, deck_z_at(-1.28), 0.92, 1.35, 0.30,
                      battens=7, yaw=math.radians(-12.0))
    sails_obj = add_mesh_object("Boat_Sails", sails.verts, sails.faces, None, collection,
                                materials=sails.materials, face_mats=sails.face_mats)
    parent_to(sails_obj, boat_group)

    rig = ShelfMesh()
    bow = (loa / 2.0 - 0.02, 0.0, _lerp_table(HULL_SHEER, 1.0) - 0.02)
    stern_pt = (-loa / 2.0 + 0.02, 0.0, _lerp_table(HULL_SHEER, 0.0) - 0.02)
    for top, target in (
        (mast_tops[0], bow), (mast_tops[1], bow), (mast_tops[1], stern_pt),
        (mast_tops[2], stern_pt),
    ):
        rig.tube(mats["dark_metal"], top, target, 0.006, 4)
    for top, x, sign in (
        (mast_tops[0], 1.02, 1), (mast_tops[0], 1.02, -1),
        (mast_tops[1], 0.10, 1), (mast_tops[1], 0.10, -1),
        (mast_tops[2], -1.28, 1), (mast_tops[2], -1.28, -1),
    ):
        w = _lerp_table(HULL_BEAM, (x + loa / 2.0) / loa) * (beam / 0.84) * 0.96
        z = deck_z_at(x)
        rig.tube(mats["dark_metal"], top, (x - 0.18 * sign, sign * w, z), 0.005, 4)
    rig_obj = add_mesh_object("Boat_Rigging", rig.verts, rig.faces, None, collection,
                              materials=rig.materials, face_mats=rig.face_mats)
    parent_to(rig_obj, boat_group)

    details = ShelfMesh()
    blue = mats["blue_paint"]
    # poop rail
    for sign in (-1.0, 1.0):
        for k in range(4):
            x = -1.72 + k * 0.14
            w = _lerp_table(HULL_BEAM, (x + loa / 2.0) / loa) * (beam / 0.84) * 0.92
            z = deck_z_at(x)
            details.rot_box(blue, 0, 0, 0.0, x - 0.02, sign * w - 0.02, x + 0.02, sign * w + 0.02, z, z + 0.34)
        details.tube(blue,
                     (-1.74, sign * (_lerp_table(HULL_BEAM, 0.06) * (beam / 0.84) * 0.92), deck_z_at(-1.74) + 0.33),
                     (-1.26, sign * (_lerp_table(HULL_BEAM, 0.2) * (beam / 0.84) * 0.92), deck_z_at(-1.26) + 0.33),
                     0.018, 6)
    # winch frame and hatch coamings
    for x in (0.52, 0.70):
        details.rot_box(blue, 0, 0, 0.0, x - 0.03, -0.20, x + 0.03, -0.16, deck_z_at(x), deck_z_at(x) + 0.30)
        details.rot_box(blue, 0, 0, 0.0, x - 0.03, 0.16, x + 0.03, 0.20, deck_z_at(x), deck_z_at(x) + 0.30)
    details.rot_box(blue, 0, 0, 0.0, 0.50, -0.20, 0.72, 0.20, deck_z_at(0.6) + 0.28, deck_z_at(0.6) + 0.32)
    for x, w in ((-0.55, 0.30), (0.55, 0.34)):
        details.rot_box(mats["walnut_dark"], 0, 0, 0.0, x - 0.28, -w / 2, x + 0.28, w / 2,
                        deck_z_at(x), deck_z_at(x) + 0.12)
    # (rudder removed 2026-12-08: it read as a floating black piece behind the transom)
    # flag
    top = mast_tops[1]
    flag_pole_h = 0.42
    details.rot_box(mats["brass"], 0, 0, 0.0, top[0] - 0.012, -0.012, top[0] + 0.012, 0.012,
                    top[2], top[2] + flag_pole_h)
    details.rot_box(mats["hull_red"], 0, 0, 0.0, top[0], 0.0, top[0] + 0.30, 0.012,
                    top[2] + flag_pole_h - 0.20, top[2] + flag_pole_h)
    det_obj = add_mesh_object("Boat_Deck_Details", details.verts, details.faces, None, collection,
                              materials=details.materials, face_mats=details.face_mats)
    parent_to(det_obj, boat_group)
    # Ningbo transom lettering
    txt = add_text_mesh(
        "Boat_Transom_Text", "寧波", mats["hull_white"], collection,
        location=(-loa / 2.0 - 0.016, 0.0, 0.82),
        rotation=(math.pi / 2, 0.0, -math.pi / 2), size=0.165, extrude=0.005,
    )
    parent_to(txt, boat_group)

    # ---- open display books around the podium -----------------------------
    books = ShelfMesh()
    count = int(hall["open_books"]["count"])
    book_r = float(hall["open_books"]["radius_mm"]) * SCALE
    start_b = float(hall["open_books"]["bearing_start_deg"])
    for k in range(count):
        b = start_b + 360.0 * k / count
        bx = book_r * math.sin(math.radians(b))
        by = book_r * math.cos(math.radians(b))
        angle = -math.radians(b)
        books.rot_box(mats["dark_metal"], bx, by, angle, -0.24, -0.17, 0.24, 0.17, h1, h1 + 0.035)
        cover = mats["cover_red"] if k % 2 == 0 else mats["cover_blue"]
        books.rot_box(cover, bx, by, angle, -0.31, -0.22, 0.31, 0.22, h1 + 0.035, h1 + 0.055)
        books.rot_box(mats["page"], bx, by, angle, -0.30, -0.205, -0.005, 0.205, h1 + 0.055, h1 + 0.075)
        books.rot_box(mats["page"], bx, by, angle, 0.005, -0.205, 0.30, 0.205, h1 + 0.055, h1 + 0.075)
        books.rot_box(cover, bx, by, angle, -0.012, -0.22, 0.012, 0.22, h1 + 0.055, h1 + 0.08)
        books.rot_box(cover, bx, by, angle, -0.22, -0.13, -0.02, 0.13, h1 + 0.075, h1 + 0.077)
    books_obj = add_mesh_object("Display_Books", books.verts, books.faces, None, collection,
                                materials=books.materials, face_mats=books.face_mats)
    parent_to(books_obj, group)
    boxes = ShelfMesh()
    for k, b in enumerate((22.5, 157.5, 247.5)):
        bx = book_r * math.sin(math.radians(b))
        by = book_r * math.cos(math.radians(b))
        angle = -math.radians(b)
        boxes.rot_box(mats["acrylic"], bx, by, angle, -0.21, -0.15, 0.21, 0.15, h1, h1 + 0.11)
        boxes.rot_box(mats["cover_blue"], bx, by, angle, -0.17, -0.11, 0.17, 0.11, h1 + 0.02, h1 + 0.07)
    boxes_obj = add_mesh_object("Display_Boxes", boxes.verts, boxes.faces, None, collection,
                                materials=boxes.materials, face_mats=boxes.face_mats)
    parent_to(boxes_obj, group)
    # do-not-touch plaque facing south (2F hand edit 2026-12-08: removed)
    if hall.get("podium_sign", True):
        plaque = ShelfMesh()
        plaque.rot_box(mats["sign_panel"], 0, -(r1 - 0.02), 0.0, -0.16, -0.012, 0.16, 0.012,
                       h1 + 0.02, h1 + 0.12)
        plaque_obj = add_mesh_object("Podium_Sign", plaque.verts, plaque.faces, None, collection,
                                     materials=plaque.materials, face_mats=plaque.face_mats)
        parent_to(plaque_obj, group)
        plate_txt = add_text_mesh(
            "Podium_Sign_Text", "请勿触摸展品", mats["sign_text"], collection,
            location=(0.0, -(r1 - 0.04), h1 + 0.07), rotation=(math.pi / 2, 0.0, 0.0),
            size=0.035, extrude=0.002,
        )
        parent_to(plate_txt, group)

    # ---- curved reading desks ---------------------------------------------
    desks_group = add_empty("Arc_Desks", collection, extras={"kind": "furniture", "floor_id": FLOOR_ID})
    parent_to(desks_group, floor)
    for desk in FLOOR["details"]["arc_desks"]:
        bx, by = to_blender(desk["plan"])
        node = add_empty(
            desk["desk_id"], collection, location=(bx, by, 0.0),
            rotation_z=-math.radians(desk["rotation_deg"]),
            extras={
                "kind": "furniture", "floor_id": FLOOR_ID, "desk_id": desk["desk_id"],
                "seats": desk["seats"],
            },
        )
        parent_to(node, desks_group)
        bm = build_arc_desk(desk)
        mesh = add_mesh_object(
            f"{desk['desk_id']}_mesh", bm.verts, bm.faces, None, collection,
            materials=bm.materials, face_mats=bm.face_mats,
        )
        parent_to(mesh, node)


def build_ring_nook(shelf_id, collection, node):
    """Round reading table + four chairs inside a ring shelf."""
    table = ShelfMesh()
    table.cylinder(MAT["nook_top"], 0.0, 0.0, 0.72, 0.75, 0.45, 28)
    table.cylinder(MAT["nook_base"], 0.0, 0.0, 0.04, 0.72, 0.055, 12)
    table.cylinder(MAT["nook_base"], 0.0, 0.0, 0.0, 0.04, 0.28, 20)
    table_obj = add_mesh_object(
        f"Ring_Nook_{shelf_id}_Table", table.verts, table.faces, None, collection,
        extras={"kind": "furniture", "floor_id": FLOOR_ID},
        materials=table.materials, face_mats=table.face_mats,
    )
    parent_to(table_obj, node)
    for idx in range(4):
        a = math.pi / 2 + idx * math.pi / 2
        px, py = 0.85 * math.cos(a), 0.85 * math.sin(a)
        phi = a - math.pi / 2
        chair = ShelfMesh()
        seat, dark = MAT["nook_chair"], MAT["dark_metal"]
        chair.rot_box(seat, px, py, phi, -0.21, -0.20, 0.21, 0.20, 0.44, 0.48)
        chair.rot_box(seat, px, py, phi, -0.21, 0.18, 0.21, 0.215, 0.48, 0.90)
        for lx in (-0.17, 0.17):
            for ly in (-0.16, 0.16):
                chair.rot_box(dark, px, py, phi, lx - 0.015, ly - 0.015, lx + 0.015, ly + 0.015, 0.0, 0.44)
        chair_obj = add_mesh_object(
            f"Ring_Nook_{shelf_id}_Chair_{idx:02d}", chair.verts, chair.faces, None, collection,
            extras={"kind": "furniture", "floor_id": FLOOR_ID},
            materials=chair.materials, face_mats=chair.face_mats,
        )
        parent_to(chair_obj, node)


def build_legacy_shelf(bm, shelf):
    """Original generic builder, kept for floors whose shelves carry no `type`."""
    length = float(shelf["length_m"])
    depth = float(shelf["depth_m"])
    height = 2.2
    black, wood = MAT["black_shelf"], MAT["wood_shelf"]
    for x in (-length / 2, length / 2):
        bm.box(black, x - 0.02, -depth / 2, x + 0.02, depth / 2, 0.0, height)
    for k in range(1, int(shelf["bays"])):
        x = -length / 2 + k * 1.0
        for y in (-depth / 2 + 0.02, depth / 2 - 0.02):
            bm.box(black, x - 0.02, y - 0.02, x + 0.02, y + 0.02, 0.0, height)
    for z in (0.05, 0.45, 0.85, 1.25, 1.65, 2.05):
        bm.box(wood, -length / 2, -depth / 2, length / 2, depth / 2, z - 0.02, z + 0.02)
    rng = random.Random(sum(ord(c) for c in shelf["shelf_id"]) * 7919)
    for bay in range(int(shelf["bays"])):
        x_start = -length / 2 + bay * 1.0 + 0.06
        x_end = x_start + 0.88
        for level in (0.45, 0.85, 1.25, 1.65):
            for side in (-1.0, 1.0):
                cursor = x_start
                y_center = side * (depth / 2 - 0.10)
                while cursor < x_end - 0.05:
                    w = rng.uniform(0.022, 0.048)
                    h = rng.uniform(0.16, 0.27)
                    bm.box(
                        rng.choice(MAT["books"]), cursor, y_center - 0.075, cursor + w, y_center + 0.075,
                        level + 0.02, level + 0.02 + h,
                    )
                    cursor += w + rng.uniform(0.003, 0.012)


TYPE_BUILDERS = {
    "no1": build_no1,
    "no2": build_no2,
    "no3": build_no3,
    "classic": build_classic,
    "classic-long": build_classic,
    "curved-classic": build_curved_classic,
    "arc-low": build_arc_low,
    "arc-wall": build_curved_classic,
    "ring": build_ring,
}


def build():
    reset_scene()
    scene = bpy.context.scene
    collection = scene.collection
    is_top = FLOOR_ID == "5F"
    has_atrium = ATRIUM is not None
    HALL = FLOOR.get("details", {}).get("atrium_hall")

    # ---- materials (classical rotunda + reading-zone palette) -------------
    # 2F follows the hall photographs: warm-white arches/tiles, mahogany cases
    warm_hall = FLOOR_ID == "2F"
    marble_color = (0.972, 0.922, 0.792) if warm_hall else (0.90, 0.87, 0.80)
    inlay_color = (0.35, 0.27, 0.19) if warm_hall else (0.22, 0.18, 0.15)
    wall_stone_color = (0.958, 0.906, 0.778) if warm_hall else (0.84, 0.80, 0.72)
    wood_panel_color = (0.185, 0.050, 0.030) if warm_hall else (0.34, 0.19, 0.11)
    wood_shelf_color = (0.235, 0.065, 0.038) if warm_hall else (0.42, 0.24, 0.14)
    walnut_color = (0.105, 0.028, 0.017) if warm_hall else (0.24, 0.13, 0.08)
    marble_mat = make_material("Marble", marble_color, roughness=0.22)
    inlay_mat = make_material("StoneInlay", inlay_color, roughness=0.32)
    stone_wall = make_material("StoneWall", wall_stone_color, roughness=0.45)
    partition_mat = make_material("Partition", (0.88, 0.85, 0.78), roughness=0.5)
    facade_mat = make_material("Facade", (0.14, 0.15, 0.16), metallic=0.6, roughness=0.35)
    glass_mat = make_material("GlassPartition", (0.55, 0.72, 0.76), roughness=0.12)
    wood_panel = make_material("WoodPanel", wood_panel_color, roughness=0.34)
    brass_mat = make_material("Brass", (0.72, 0.48, 0.17), metallic=0.9, roughness=0.25)
    dark_metal = make_material("DarkMetal", (0.10, 0.10, 0.11), metallic=0.75, roughness=0.4)
    wood_shelf = make_material("ShelfWood", wood_shelf_color, roughness=0.42)
    black_shelf = make_material("ShelfBlack", (0.08, 0.08, 0.09), metallic=0.5, roughness=0.5)
    book_mats = [
        make_material("Book_Red", (0.48, 0.16, 0.14), roughness=0.7),
        make_material("Book_Blue", (0.16, 0.26, 0.40), roughness=0.7),
        make_material("Book_Cream", (0.78, 0.72, 0.58), roughness=0.7),
        make_material("Book_Green", (0.20, 0.32, 0.20), roughness=0.7),
        make_material("Book_Ochre", (0.62, 0.47, 0.21), roughness=0.7),
    ]
    # 5F shelf typology palette
    charcoal_mat = make_material("ShelfCharcoal", (0.055, 0.055, 0.065), metallic=0.55, roughness=0.42)
    end_grey_mat = make_material("ShelfEndGrey", (0.22, 0.22, 0.23), roughness=0.6)
    silver_mat = make_material("ShelfSilver", (0.62, 0.62, 0.63), metallic=0.85, roughness=0.3)
    label_white_mat = make_material("ShelfLabelWhite", (0.93, 0.93, 0.90), roughness=0.5)
    maroon_mat = make_material("ShelfNoticeMaroon", (0.36, 0.10, 0.10), roughness=0.55)
    bookend_mat = make_material("ShelfBookendMetal", (0.55, 0.56, 0.57), metallic=0.7, roughness=0.35)
    walnut_dark = make_material("WalnutDark", walnut_color, roughness=0.4)
    plaster_mat = make_material("RoomPlaster", (0.80, 0.78, 0.74), roughness=0.85)
    nook_top_mat = make_material("NookTableTop", (0.45, 0.45, 0.46), roughness=0.5)
    nook_base_mat = make_material("NookTableBase", (0.86, 0.85, 0.82), roughness=0.6)
    nook_chair_mat = make_material("NookChair", (0.72, 0.70, 0.66), roughness=0.6)
    white_metal_mat = make_material("WhiteMetal", (0.90, 0.90, 0.88), metallic=0.3, roughness=0.4)
    picture_light_mat = make_material(
        "PictureLight", (0.95, 0.82, 0.55), roughness=0.5,
        emission=(1.0, 0.85, 0.60), strength=1.5,
    )
    # 2F study-hall palette: stone paving, grey book sets, boat paint, leather
    stone_joint_mat = make_material("StoneJoint", (0.58, 0.55, 0.48), roughness=0.4)
    arcade_back_mat = make_material("ArcadeBacking", (0.66, 0.62, 0.55), roughness=0.7)
    book_grey_mat = make_material("Book_Grey", (0.58, 0.57, 0.52), roughness=0.7)
    book_slate_mat = make_material("Book_Slate", (0.42, 0.45, 0.46), roughness=0.7)
    book_bone_mat = make_material("Book_Bone", (0.80, 0.78, 0.70), roughness=0.7)
    leather_mat = make_material("Leather", (0.26, 0.13, 0.07), roughness=0.55)
    page_mat = make_material("BookPage", (0.93, 0.90, 0.82), roughness=0.8)
    cover_red_mat = make_material("BookCoverRed", (0.30, 0.09, 0.08), roughness=0.6)
    cover_blue_mat = make_material("BookCoverBlue", (0.10, 0.14, 0.28), roughness=0.6)
    acrylic_mat = make_material("Acrylic", (0.80, 0.88, 0.90), roughness=0.1)
    hull_black_mat = make_material("Hull_Black", (0.045, 0.05, 0.05), roughness=0.32)
    hull_red_mat = make_material("Hull_Red", (0.30, 0.06, 0.05), roughness=0.4)
    hull_green_mat = make_material("Hull_Green", (0.05, 0.28, 0.15), roughness=0.4)
    hull_white_mat = make_material("Hull_White", (0.86, 0.84, 0.78), roughness=0.45)
    deck_mat = make_material("BoatDeck", (0.35, 0.22, 0.10), roughness=0.55)
    sail_mat = make_material("BoatSail", (0.54, 0.42, 0.25), roughness=0.92)
    batten_mat = make_material("BoatBatten", (0.18, 0.12, 0.07), roughness=0.7)
    blue_paint_mat = make_material("BoatBlue", (0.09, 0.22, 0.42), roughness=0.45)
    MAT.update({
        "charcoal": charcoal_mat,
        "end_grey": end_grey_mat,
        "silver": silver_mat,
        "label_white": label_white_mat,
        "maroon": maroon_mat,
        "bookend": bookend_mat,
        "dark_metal": dark_metal,
        "wood_panel": wood_panel,
        "wood_shelf": wood_shelf,
        "black_shelf": black_shelf,
        "walnut_dark": walnut_dark,
        "brass": brass_mat,
        "plaster": plaster_mat,
        "nook_top": nook_top_mat,
        "nook_base": nook_base_mat,
        "nook_chair": nook_chair_mat,
        "white_metal": white_metal_mat,
        "picture_light": picture_light_mat,
        "desk_light": picture_light_mat,
        "books": book_mats,
        # antique reading palette for the classical cases
        "classic_books": [book_mats[0], book_mats[2], book_mats[4]],
        "grey_books": [book_grey_mat, book_slate_mat, book_bone_mat],
        "marble": marble_mat,
        "stone": inlay_mat,
        "joint": stone_joint_mat,
        "stone_wall": stone_wall,
        "arcade_back": arcade_back_mat,
        "leather": leather_mat,
        "page": page_mat,
        "cover_red": cover_red_mat,
        "cover_blue": cover_blue_mat,
        "acrylic": acrylic_mat,
        "hull_black": hull_black_mat,
        "hull_red": hull_red_mat,
        "hull_green": hull_green_mat,
        "hull_white": hull_white_mat,
        "deck": deck_mat,
        "sail": sail_mat,
        "batten": batten_mat,
        "blue_paint": blue_paint_mat,
    })
    ceiling_mat = make_material("Ceiling", (0.95, 0.93, 0.88), roughness=0.85)
    cove_mat = make_material("CoveLight", (1.0, 0.88, 0.66), roughness=0.5, emission=(1.0, 0.86, 0.62), strength=0.8)
    downlight_mat = make_material("Downlight", (1.0, 0.96, 0.88), roughness=0.5, emission=(1.0, 0.95, 0.85), strength=1.2)
    lamp_mat = make_material("LampShade", (0.96, 0.91, 0.80), roughness=0.6, emission=(1.0, 0.88, 0.66), strength=0.5)
    table_mat = make_material("TableTop", (0.70, 0.55, 0.36), roughness=0.45)
    chair_mats = [
        make_material("Chair_Green", (0.48, 0.55, 0.50), roughness=0.8),
        make_material("Chair_Blue", (0.28, 0.42, 0.60), roughness=0.8),
        make_material("Chair_Pink", (0.74, 0.54, 0.54), roughness=0.8),
        make_material("Chair_Cream", (0.84, 0.79, 0.68), roughness=0.8),
    ]
    stair_mat = make_material("StairMarble", (0.86, 0.83, 0.76), roughness=0.3)
    planter_mat = make_material("Planter", (0.92, 0.91, 0.88), roughness=0.4)
    plant_mat = make_material("Plant", (0.20, 0.38, 0.20), roughness=0.9)
    sign_mat = make_material("SignPanel", (0.96, 0.95, 0.92), roughness=0.5)
    sign_text = make_material("SignText", (0.10, 0.10, 0.11), roughness=0.5)
    door_mat = wood_panel
    MAT["sign_panel"] = sign_mat
    MAT["sign_text"] = sign_text

    # optional herringbone wood floor material (top floor reading zones)
    herring_mat = make_texture_material("HerringboneFloor", herringbone_image()) if is_top else None

    root = add_empty(
        "EIT-Library",
        collection,
        extras={"building_id": BUILDING_ID, "model_version": MODEL_VERSION, "kind": "building"},
    )
    floor = add_empty(
        FLOOR_ID,
        collection,
        location=(0.0, 0.0, ELEVATION),
        extras={"floor_id": FLOOR_ID, "name": FLOOR["name"], "elevation_m": ELEVATION, "kind": "floor"},
    )
    parent_to(floor, root)

    # ---- slab (tessellated, with optional atrium void) --------------------
    from mathutils.geometry import tessellate_polygon

    outline = [to_blender(p) for p in FLOOR["slab"]["outline"]]
    area = sum(
        outline[i][0] * outline[(i + 1) % len(outline)][1]
        - outline[(i + 1) % len(outline)][0] * outline[i][1]
        for i in range(len(outline))
    )
    if area < 0:
        outline.reverse()
    thickness = FLOOR["slab"]["thickness_m"]
    loops = [outline]
    atrium_center = atrium_radius = None
    if has_atrium:
        atrium_center = to_blender(ATRIUM["center"])
        atrium_radius = ATRIUM["radius_mm"] * SCALE
        seg = 72
        hole = [
            (
                atrium_center[0] + atrium_radius * math.cos(-i * 2 * math.pi / seg),
                atrium_center[1] + atrium_radius * math.sin(-i * 2 * math.pi / seg),
            )
            for i in range(seg)
        ]
        loops.append(hole)
    pts = [p for loop in loops for p in loop]
    tris = tessellate_polygon(loops)
    npts = len(pts)
    verts, faces = [], []
    for x, y in pts:
        verts.append((x, y, 0.0))
    for x, y in pts:
        verts.append((x, y, -thickness))
    for a, b, c in tris:
        faces.append((a, b, c))
        faces.append((npts + c, npts + b, npts + a))
    offset = 0
    for loop in loops:
        m = len(loop)
        for i in range(m):
            j = (i + 1) % m
            faces.append((offset + i, offset + j, npts + offset + j, npts + offset + i))
        offset += m
    slab = add_mesh_object("Slab", verts, faces, marble_mat, collection, {"kind": "slab", "floor_id": FLOOR_ID})
    parent_to(slab, floor)

    # ---- 2F round study hall (inlay, arcade, podium, junk, desks) ---------
    if HALL:
        build_atrium_hall(collection, floor, MAT)

    # ---- wood floor finish in reading zones (top floor) ------------------
    if herring_mat is not None:
        zones = [
            ((20000, 66500), (66000, 83000)),  # south reading area
            ((30000, 16500), (55000, 29500)),  # north classical reading room
        ]
        finish_group = add_empty("FloorFinish", collection, extras={"kind": "floor_finish", "floor_id": FLOOR_ID})
        parent_to(finish_group, floor)
        for idx, ((x0, y0), (x1, y1)) in enumerate(zones):
            p0 = to_blender((x0, y0))
            p1 = to_blender((x1, y1))
            xa, xb = sorted((p0[0], p1[0]))
            ya, yb = sorted((p0[1], p1[1]))
            zv, zf = [], []
            add_box(zv, zf, xa, ya, xb, yb, 0.004, 0.012)
            obj = add_mesh_object(f"WoodFloor_{idx}", zv, zf, herring_mat, collection)
            uv = obj.data.uv_layers.new(name="UVMap")
            for loop in obj.data.loops:
                co = obj.data.vertices[loop.vertex_index].co
                uv.data[loop.index].uv = ((co.x - xa) / 2.0, (co.y - ya) / 2.0)
            parent_to(obj, finish_group)

    # ---- walls ------------------------------------------------------------
    wall_group = add_empty("Walls", collection, extras={"kind": "walls", "floor_id": FLOOR_ID})
    parent_to(wall_group, floor)
    kind_mats = {"structural": stone_wall, "partition": partition_mat, "glass": glass_mat, "facade": facade_mat}
    kind_names = {
        "structural": "Walls_Structural",
        "partition": "Walls_Partition",
        "glass": "Walls_Glass",
        "facade": "Facade",
    }
    for wall in FLOOR["walls"]:
        verts, faces = [], []
        for segment in wall["segments"]:
            p0 = to_blender(segment[0])
            p1 = to_blender(segment[1])
            add_wall_box(verts, faces, p0, p1, wall["thickness_m"], wall["height_m"])
        if not verts:
            continue
        obj = add_mesh_object(
            kind_names[wall["kind"]], verts, faces, kind_mats[wall["kind"]], collection,
            {"kind": wall["kind"], "floor_id": FLOOR_ID},
        )
        parent_to(obj, wall_group)

    # ---- dark wood skirting along structural walls -----------------------
    skirt_v, skirt_f = [], []
    for wall in FLOOR["walls"]:
        if wall["kind"] != "structural":
            continue
        for segment in wall["segments"]:
            p0 = to_blender(segment[0])
            p1 = to_blender(segment[1])
            add_wall_box(skirt_v, skirt_f, p0, p1, wall["thickness_m"] + 0.03, 0.16)
    if skirt_v:
        skirt = add_mesh_object("Wall_Skirting", skirt_v, skirt_f, wood_panel, collection, {"kind": "skirting", "floor_id": FLOOR_ID})
        parent_to(skirt, wall_group)

    # ---- interior wall linings (classical room exterior face, atrium ring) --
    if INTERIOR_WALLS:
        from mathutils.geometry import tessellate_polygon as _tess
        iw_group = add_empty(
            "Interior_Walls", collection,
            extras={"kind": "interior_walls", "floor_id": FLOOR_ID},
        )
        parent_to(iw_group, floor)
        for spec in INTERIOR_WALLS:
            height = float(spec.get("height_m", 2.8))
            wall_id = spec.get("id", "Interior_Wall")
            if spec.get("kind") == "classic-north":
                poly = [to_blender(p) for p in spec["outline"]]
                cleaned = []
                for p in poly:
                    if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-4:
                        cleaned.append(p)
                while len(cleaned) > 1 and math.hypot(
                    cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]
                ) < 1e-4:
                    cleaned.pop()
                if len(cleaned) < 3:
                    continue
                area2 = sum(
                    cleaned[i][0] * cleaned[(i + 1) % len(cleaned)][1]
                    - cleaned[(i + 1) % len(cleaned)][0] * cleaned[i][1]
                    for i in range(len(cleaned))
                )
                if area2 < 0:
                    cleaned.reverse()
                tris = _tess([cleaned])
                if not tris:
                    continue
                n = len(cleaned)
                verts = [(x, y, height) for x, y in cleaned] + [(x, y, 0.0) for x, y in cleaned]
                faces = []
                for a, b, c in tris:
                    faces.append((a, b, c))
                    faces.append((n + c, n + b, n + a))
                for i in range(n):
                    j = (i + 1) % n
                    faces.append((i, j, n + j, n + i))
                obj = add_mesh_object(
                    wall_id, verts, faces, wood_panel, collection,
                    {"kind": "interior_wall", "floor_id": FLOOR_ID, "wall_id": wall_id},
                )
                parent_to(obj, iw_group)
            elif spec.get("kind") == "atrium-ring":
                center = to_blender(spec["center"])
                r_in = float(spec["r_in_mm"]) * SCALE
                r_out = float(spec["r_out_mm"]) * SCALE
                for arc_index, arc in enumerate(spec.get("arcs", [])):
                    a0 = math.radians(-float(arc["start_deg"]) - float(arc["span_deg"]))
                    a1 = math.radians(-float(arc["start_deg"]))
                    verts, faces = [], []
                    add_arc_sector(verts, faces, center[0], center[1], r_in, r_out, a0, a1, 0.0, height, 16)
                    obj = add_mesh_object(
                        f"{wall_id}_{arc_index:02d}", verts, faces, wood_panel, collection,
                        {
                            "kind": "interior_wall", "floor_id": FLOOR_ID, "wall_id": wall_id,
                            "start_deg": float(arc["start_deg"]), "span_deg": float(arc["span_deg"]),
                        },
                    )
                    parent_to(obj, iw_group)

    # ---- enclosed rooms become per-room massing blocks -------------------
    if ROOM_BLOCKS:
        from mathutils.geometry import tessellate_polygon as _tess
        room_collection = bpy.data.collections.new(ROOM_BLOCK_COLLECTION)
        collection.children.link(room_collection)
        room_group = add_empty(
            "Room_Blocks", room_collection,
            extras={"kind": "room_blocks", "floor_id": FLOOR_ID, "collection": ROOM_BLOCK_COLLECTION},
        )
        parent_to(room_group, floor)
        for block_index, block in enumerate(ROOM_BLOCKS):
            poly = [to_blender(p) for p in block["outline"]]
            cleaned = []
            for p in poly:
                if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-4:
                    cleaned.append(p)
            while len(cleaned) > 1 and math.hypot(
                cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]
            ) < 1e-4:
                cleaned.pop()
            if len(cleaned) < 3:
                continue
            area2 = sum(
                cleaned[i][0] * cleaned[(i + 1) % len(cleaned)][1]
                - cleaned[(i + 1) % len(cleaned)][0] * cleaned[i][1]
                for i in range(len(cleaned))
            )
            if area2 < 0:
                cleaned.reverse()
            tris = _tess([cleaned])
            if not tris:
                continue
            # solid mass from the slab (z=0) to the storey height (2.8 m); a
            # 0.7 mm per-block step (<20 mm total) keeps overlapping coplanar
            # caps from z-fighting without leaving the storey height
            z0 = 0.0
            z1 = float(block.get("height_m", 2.8)) - 0.0007 * block_index
            n = len(cleaned)
            verts = [(x, y, z1) for x, y in cleaned] + [(x, y, z0) for x, y in cleaned]
            faces = []
            for a, b, c in tris:
                faces.append((a, b, c))
                faces.append((n + c, n + b, n + a))
            for i in range(n):
                j = (i + 1) % n
                faces.append((i, j, n + j, n + i))
            obj = add_mesh_object(
                block["room_id"], verts, faces, plaster_mat, room_collection,
                {
                    "kind": "room_block",
                    "floor_id": FLOOR_ID,
                    "room_id": block["room_id"],
                    "room_name": block.get("room_name", block["room_id"]),
                    "area_m2": block.get("area_m2"),
                    "height_m": block.get("height_m", 2.8),
                },
            )
            parent_to(obj, room_group)

    # ---- atrium: brass + wood railing, stone floor inlay -----------------
    if has_atrium:
        rail_group = add_empty("Atrium_Railing", collection, extras={"kind": "railing", "floor_id": FLOOR_ID})
        parent_to(rail_group, floor)
        r = atrium_radius
        add_railing_ring(collection, rail_group, atrium_center, r, 0.0, "Railing_Main", brass_mat, wood_panel)
        curb_v, curb_f = [], []
        add_ring(curb_v, curb_f, atrium_center[0], atrium_center[1], r + 0.02, r + 0.22, 0.0, 0.12, 72)
        curb = add_mesh_object("Railing_Curb", curb_v, curb_f, stone_wall, collection, {"kind": "railing", "floor_id": FLOOR_ID})
        parent_to(curb, rail_group)

        inlay_group = add_empty("Atrium_Inlay", collection, extras={"kind": "floor_inlay", "floor_id": FLOOR_ID})
        parent_to(inlay_group, floor)
        iv, ifc = [], []
        for rr in (r + 0.55, r + 1.05):
            add_ring(iv, ifc, atrium_center[0], atrium_center[1], rr, rr + 0.15, 0.004, 0.014, 72)
        inlay = add_mesh_object("FloorInlay_Rings", iv, ifc, inlay_mat, collection, {"kind": "floor_inlay", "floor_id": FLOOR_ID})
        parent_to(inlay, inlay_group)

        # lower rotunda: plain cylindrical marble drum, seen across the void
        if is_top:
            lower_group = add_empty("Rotunda", collection, extras={"kind": "atrium_levels", "floor_id": FLOOR_ID})
            parent_to(lower_group, floor)
            wv, wf = [], []
            add_cylinder_wall(wv, wf, atrium_center[0], atrium_center[1], r - 0.02, -7.2, 0.0, 72)
            wall_obj = add_mesh_object("Rotunda_Wall", wv, wf, marble_mat, collection, {"kind": "atrium_level", "floor_id": FLOOR_ID})
            parent_to(wall_obj, lower_group)
            # warm bands / cove lights marking the lower rings
            for zc in (-3.6, -5.2):
                bv, bf = [], []
                add_ring(bv, bf, atrium_center[0], atrium_center[1], r - 0.06, r + 0.02, zc, zc + 0.12, 72)
                band = add_mesh_object(f"Rotunda_Band_{zc}", bv, bf, wood_panel, collection, {"kind": "atrium_level", "floor_id": FLOOR_ID})
                parent_to(band, lower_group)
                cv2, cf2 = [], []
                add_ring(cv2, cf2, atrium_center[0], atrium_center[1], r - 0.05, r - 0.01, zc - 0.06, zc, 72)
                cove2 = add_mesh_object(f"Rotunda_Cove_{zc}", cv2, cf2, cove_mat, collection, {"kind": "lighting", "floor_id": FLOOR_ID})
                parent_to(cove2, lower_group)
            # plain void bottom so the atrium does not read as an infinite shaft
            bottom_v, bottom_f = [], []
            add_cylinder(bottom_v, bottom_f, atrium_center[0], atrium_center[1], -7.45, -7.20, r, 72)
            bottom = add_mesh_object("Atrium_Bottom", bottom_v, bottom_f, inlay_mat, collection, {"kind": "atrium_level", "floor_id": FLOOR_ID})
            parent_to(bottom, lower_group)

    # ---- domed ceiling + cove light (top floor only) ---------------------
    if is_top and has_atrium and SHOW_DOME:
        ceil_group = add_empty("Ceiling", collection, extras={"kind": "ceiling", "floor_id": FLOOR_ID})
        parent_to(ceil_group, floor)
        R = atrium_radius
        z0, rise, rings, segs = 3.0, 3.0, 12, 72
        dv, df = [], []
        for k in range(rings):
            t = k / rings
            r = R * math.cos(t * math.pi / 2)
            z = z0 + rise * math.sin(t * math.pi / 2)
            for i in range(segs):
                a = 2 * math.pi * i / segs
                dv.append((atrium_center[0] + r * math.cos(a), atrium_center[1] + r * math.sin(a), z))
        top_index = len(dv)
        dv.append((atrium_center[0], atrium_center[1], z0 + rise))
        for k in range(rings - 1):
            for i in range(segs):
                j = (i + 1) % segs
                a0 = k * segs
                a1 = (k + 1) * segs
                df.append((a0 + i, a0 + j, a1 + j, a1 + i))
        last = (rings - 1) * segs
        for i in range(segs):
            j = (i + 1) % segs
            df.append((last + i, last + j, top_index))
        dome = add_mesh_object("Ceiling_Dome", dv, df, ceiling_mat, collection, {"kind": "ceiling", "floor_id": FLOOR_ID})
        parent_to(dome, ceil_group)
        # shallow ring ribs on the dome
        ribs_v, ribs_f = [], []
        for ratio in (0.32, 0.55, 0.78):
            rr = R * ratio
            zz = z0 + rise * math.sqrt(max(0.0, 1.0 - ratio * ratio))
            add_ring(ribs_v, ribs_f, atrium_center[0], atrium_center[1], rr - 0.06, rr + 0.06, zz - 0.04, zz + 0.04, 72)
        # meridian ribs
        for i in range(16):
            a = 2 * math.pi * i / 16
            prev = None
            for k in range(rings):
                t = k / rings
                rr = R * math.cos(t * math.pi / 2)
                zz = z0 + rise * math.sin(t * math.pi / 2)
                p = (atrium_center[0] + rr * math.cos(a), atrium_center[1] + rr * math.sin(a), zz)
                if prev is not None:
                    add_tube(ribs_v, ribs_f, prev, p, 0.045, 6)
                prev = p
        ribs = add_mesh_object("Ceiling_Ribs", ribs_v, ribs_f, ceiling_mat, collection, {"kind": "ceiling", "floor_id": FLOOR_ID})
        parent_to(ribs, ceil_group)
        # cornice ring at the dome base
        cv, cf = [], []
        add_ring(cv, cf, atrium_center[0], atrium_center[1], R - 0.05, R + 0.55, z0 - 0.28, z0, segs)
        cornice = add_mesh_object("Ceiling_Cornice", cv, cf, ceiling_mat, collection, {"kind": "ceiling", "floor_id": FLOOR_ID})
        parent_to(cornice, ceil_group)
        # cove light at the dome base
        cov, cof = [], []
        add_ring(cov, cof, atrium_center[0], atrium_center[1], R - 0.02, R + 0.10, z0 - 0.06, z0 + 0.04, segs)
        cove = add_mesh_object("Cove_Light", cov, cof, cove_mat, collection, {"kind": "lighting", "floor_id": FLOOR_ID})
        parent_to(cove, ceil_group)
        # recessed downlights on the dome
        dlv, dlf = [], []
        for i in range(16):
            a = 2 * math.pi * i / 16
            rr = R * 0.62
            zz = z0 + rise * math.sqrt(max(0.0, 1.0 - (rr / R) ** 2)) - 0.02
            add_cylinder(dlv, dlf, atrium_center[0] + rr * math.cos(a), atrium_center[1] + rr * math.sin(a), zz, zz + 0.03, 0.10, 10)
        down = add_mesh_object("Downlights", dlv, dlf, downlight_mat, collection, {"kind": "lighting", "floor_id": FLOOR_ID})
        parent_to(down, ceil_group)

    # ---- plants around the atrium ---------------------------------------
    if has_atrium and SHOW_PLANTS:
        plants_group = add_empty("Plants", collection, extras={"kind": "plants", "floor_id": FLOOR_ID})
        parent_to(plants_group, floor)
        pv, pf = [], []
        fv, ff = [], []
        for ang in (math.pi / 4, 3 * math.pi / 4, 5 * math.pi / 4, 7 * math.pi / 4):
            cx = atrium_center[0] + (atrium_radius + 2.2) * math.cos(ang)
            cy = atrium_center[1] + (atrium_radius + 2.2) * math.sin(ang)
            add_cylinder(pv, pf, cx, cy, 0.0, 0.55, 0.30, 8)
            add_cylinder(fv, ff, cx, cy, 0.55, 1.35, 0.24, 8)
            for dx, dy, dz in ((0.16, 0.08, 0.10), (-0.15, 0.10, 0.16), (0.02, -0.16, 0.05)):
                add_cylinder(fv, ff, cx + dx, cy + dy, 0.55, 1.35 + 0.25 + dz, 0.15, 8)
        planter_obj = add_mesh_object("Planters", pv, pf, planter_mat, collection, {"kind": "plant", "floor_id": FLOOR_ID})
        parent_to(planter_obj, plants_group)
        plant_obj = add_mesh_object("Plant_Foliage", fv, ff, plant_mat, collection, {"kind": "plant", "floor_id": FLOOR_ID})
        parent_to(plant_obj, plants_group)

    # ---- shelves: type-driven typologies (5F) / legacy generic builder ------
    global WALL_SEGMENTS, RING_NOOKS
    WALL_SEGMENTS = [segment for wall in FLOOR["walls"] for segment in wall["segments"]]
    RING_NOOKS = {nook["shelf_id"]: nook for nook in FLOOR.get("details", {}).get("ring_nooks", [])}
    shelves_group = add_empty("Shelves", collection, extras={"kind": "shelves", "floor_id": FLOOR_ID})
    parent_to(shelves_group, floor)
    for shelf in FLOOR["shelves"]:
        bx, by = to_blender(shelf["plan"])
        stype = shelf.get("type")
        extras = {
            "kind": "shelf", "floor_id": FLOOR_ID, "shelf_id": shelf["shelf_id"],
            "section": shelf["section"], "bays": shelf["bays"],
            "length_m": shelf["length_m"], "depth_m": shelf["depth_m"],
            "rotation_deg": shelf["rotation_deg"],
        }
        if stype:
            extras["type"] = stype
            extras["type_name"] = shelf.get("type_name", "")
        if shelf.get("wall_mount"):
            extras["wall_mount"] = True
            extras["wall_gap_mm"] = float(shelf.get("wall_gap_mm", 0.0))
            attach = shelf.get("attach") or {}
            if attach.get("kind"):
                extras["attach_kind"] = attach["kind"]
            if attach.get("ref"):
                extras["attach_ref"] = attach["ref"]
        parent = add_empty(
            shelf["shelf_id"], collection, location=(bx, by, 0.0),
            rotation_z=-math.radians(shelf["rotation_deg"]),
            extras=extras,
        )
        parent_to(parent, shelves_group)
        rng = random.Random(sum(ord(c) for c in shelf["shelf_id"]) * 7919)
        if shelf.get("columns") and stype in ("arc-low", "arc-wall"):
            # split the case into one mesh per column (5F convention)
            column_meshes = (
                build_arc_low_columns(shelf, rng)
                if stype == "arc-low"
                else build_arc_wall_columns(shelf, rng)
            )
            for column_index, column in enumerate(column_meshes):
                mesh = add_mesh_object(
                    f"{shelf['shelf_id']}-C{column_index + 1}", column.verts, column.faces,
                    None, collection, materials=column.materials, face_mats=column.face_mats,
                )
                parent_to(mesh, parent)
        else:
            bm = ShelfMesh()
            builder = TYPE_BUILDERS.get(stype)
            if builder is not None:
                builder(bm, shelf, rng)
            else:
                build_legacy_shelf(bm, shelf)
            if bm.verts:
                mesh = add_mesh_object(
                    f"{shelf['shelf_id']}_mesh", bm.verts, bm.faces, None, collection,
                    materials=bm.materials, face_mats=bm.face_mats,
                )
                parent_to(mesh, parent)
        if stype == "ring" and shelf["shelf_id"] in RING_NOOKS:
            build_ring_nook(shelf["shelf_id"], collection, parent)

    # ---- entrances -------------------------------------------------------
    entrances_group = add_empty("Entrances", collection, extras={"kind": "entrances", "floor_id": FLOOR_ID})
    parent_to(entrances_group, floor)
    for entrance in FLOOR["entrances"]:
        bx, by = to_blender(entrance["plan"])
        parent = add_empty(
            entrance["entrance_id"], collection, location=(bx, by, 0.0),
            rotation_z=-math.radians(entrance.get("rotation_deg", 0)),
            extras={
                "kind": "entrance", "floor_id": FLOOR_ID,
                "entrance_id": entrance["entrance_id"], "entrance_kind": entrance["kind"],
                "width_m": entrance.get("width_m", 1.0),
            },
        )
        parent_to(parent, entrances_group)
        width = entrance.get("width_m", 1.0)
        verts, faces = [], []
        add_box(verts, faces, -width / 2, -0.12, width / 2, 0.12, 0.02, 2.4)
        add_box(verts, faces, -width / 2 - 0.05, -0.14, -width / 2, 0.14, 0.0, 2.4)
        add_box(verts, faces, width / 2, -0.14, width / 2 + 0.05, 0.14, 0.0, 2.4)
        mesh = add_mesh_object(f"{entrance['entrance_id']}_mesh", verts, faces, brass_mat, collection)
        parent_to(mesh, parent)

    # ---- connectors: brass elevator doors / marble stairs ----------------
    connectors_group = add_empty("Connectors", collection, extras={"kind": "connectors", "floor_id": FLOOR_ID})
    parent_to(connectors_group, floor)
    for connector in FLOOR["connectors"]:
        bx, by = to_blender(connector["plan"])
        parent = add_empty(
            connector["connector_id"], collection, location=(bx, by, 0.0),
            extras={
                "kind": "connector", "floor_id": FLOOR_ID,
                "connector_id": connector["connector_id"],
                "connector_kind": connector["kind"], "label": connector.get("label", ""),
            },
        )
        parent_to(parent, connectors_group)
        verts, faces = [], []
        if connector["kind"] == "stair":
            add_helical_stair(verts, faces)
            mesh = add_mesh_object(f"{connector['connector_id']}_mesh", verts, faces, stair_mat, collection)
        else:
            add_box(verts, faces, -0.75, -0.75, 0.75, 0.75, 0.10, 2.30)
            # brass door leaves on the local face toward the building centre
            dx, dy = -bx, -by
            dist = math.hypot(dx, dy) or 1.0
            ux, uy = dx / dist, dy / dist
            px, py = ux * 0.78, uy * 0.78
            nx, ny = -uy, ux
            p0 = (px - nx * 0.6, py - ny * 0.6)
            p1 = (px + nx * 0.6, py + ny * 0.6)
            add_wall_box(verts, faces, p0, p1, 0.06, 2.10, 0.0)
            mesh = add_mesh_object(f"{connector['connector_id']}_mesh", verts, faces, brass_mat, collection)
        parent_to(mesh, parent)

    # ---- door leaves + handles ------------------------------------------
    doors = FLOOR.get("doors", []) if SHOW_DOORS else []
    if doors:
        doors_group = add_empty("Doors", collection, extras={"kind": "doors", "floor_id": FLOOR_ID})
        parent_to(doors_group, floor)
        for idx, door in enumerate(doors):
            bx, by = to_blender(door["plan"])
            w = door["width_m"]
            node = add_empty(
                f"Door_{idx:02d}", collection, location=(bx, by, 0.0),
                rotation_z=-math.radians(door["rotation_deg"]),
                extras={"kind": "door", "floor_id": FLOOR_ID, "width_m": w},
            )
            parent_to(node, doors_group)
            dv, df = [], []
            add_box(dv, df, -w / 2 - 0.07, -0.09, -w / 2, 0.09, 0.0, 2.10)
            add_box(dv, df, w / 2, -0.09, w / 2 + 0.07, 0.09, 0.0, 2.10)
            add_box(dv, df, -w / 2, -0.09, w / 2, 0.09, 2.10, 2.16)
            add_box(dv, df, -w / 2 - 0.02, 0.0, -w / 2 + 0.02, w, 0.0, 2.05)
            mesh = add_mesh_object(f"Door_{idx:02d}_mesh", dv, df, door_mat, collection)
            parent_to(mesh, node)
            hv, hf = [], []
            add_box(hv, hf, -w / 2 + 0.02, w - 0.08, -w / 2 + 0.07, w - 0.03, 0.95, 1.05)
            handle = add_mesh_object(f"Door_{idx:02d}_handle", hv, hf, brass_mat, collection)
            parent_to(handle, node)

    # ---- furniture: pedestal tables with lamps + coloured chairs ---------
    furn = FLOOR.get("details", {}).get("furniture", {})
    tables = furn.get("tables", [])
    chairs = furn.get("chairs", [])
    if tables or chairs:
        furn_group = add_empty("Furniture", collection, extras={"kind": "furniture", "floor_id": FLOOR_ID})
        parent_to(furn_group, floor)

        def make_template_multi(name, verts, faces, face_mats, materials):
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(verts, [], faces)
            mesh.validate()
            mesh.update()
            for mat in materials:
                mesh.materials.append(mat)
            for poly, mat_index in zip(mesh.polygons, face_mats):
                poly.material_index = mat_index
            return mesh

        table_mesh = None
        if tables:
            tv, tf, tm = [], [], []
            add_box_m(tv, tf, tm, 0, -0.9, -0.3, 0.9, 0.3, 0.72, 0.76)
            add_box_m(tv, tf, tm, 1, -0.06, -0.06, 0.06, 0.06, 0.0, 0.72)
            add_box_m(tv, tf, tm, 1, -0.26, -0.26, 0.26, 0.26, 0.0, 0.04)
            add_cylinder_m(tv, tf, tm, 1, 0.0, 0.0, 0.76, 1.02, 0.018, 8)
            add_cylinder_m(tv, tf, tm, 1, 0.0, 0.0, 0.76, 0.79, 0.07, 12)
            add_cylinder_m(tv, tf, tm, 2, 0.0, 0.0, 1.02, 1.20, 0.12, 10)
            table_mesh = make_template_multi("Table_mesh", tv, tf, tm, [table_mat, dark_metal, lamp_mat])
        chair_meshes = []
        if chairs:
            for mat in chair_mats:
                cv, cf, cm = [], [], []
                add_box_m(cv, cf, cm, 0, -0.2, -0.225, 0.2, 0.225, 0.44, 0.48)
                add_box_m(cv, cf, cm, 0, -0.2, 0.185, 0.2, 0.225, 0.48, 0.9)
                for lx in (-0.17, 0.17):
                    for ly in (-0.19, 0.19):
                        add_box_m(cv, cf, cm, 1, lx - 0.02, ly - 0.02, lx + 0.02, ly + 0.02, 0.0, 0.44)
                chair_meshes.append(make_template_multi(f"Chair_{mat.name}", cv, cf, cm, [mat, dark_metal]))

        def place(template, items, prefix):
            for idx, item in enumerate(items):
                bx, by = to_blender(item["plan"])
                obj = bpy.data.objects.new(f"{prefix}_{idx:03d}", template)
                collection.objects.link(obj)
                obj.location = (bx, by, 0.0)
                obj.rotation_euler = (0.0, 0.0, -math.radians(item["rotation_deg"]))
                parent_to(obj, furn_group)

        if table_mesh:
            place(table_mesh, tables, "Table")
        if chair_meshes:
            for idx, item in enumerate(chairs):
                template = chair_meshes[idx % len(chair_meshes)]
                bx, by = to_blender(item["plan"])
                obj = bpy.data.objects.new(f"Chair_{idx:03d}", template)
                collection.objects.link(obj)
                obj.location = (bx, by, 0.0)
                obj.rotation_euler = (0.0, 0.0, -math.radians(item["rotation_deg"]))
                parent_to(obj, furn_group)

            # Add seats along both long sides of every reading-table row; the
            # CAD furniture layer draws the table modules but omits most chairs.
            chair_index = 0
            for table in tables:
                rot = table["rotation_deg"] % 180
                # modules are laid end-to-end along the row; seat on the long sides
                if rot == 90:
                    nx, ny = 0.0, 1.0
                else:
                    nx, ny = 1.0, 0.0
                for side in (-1.0, 1.0):
                    px = table["plan"][0] + nx * 1.05 * side
                    py = table["plan"][1] + ny * 1.05 * side
                    bx, by = to_blender((px, py))
                    # chair local +Y is the back; point it away from the table
                    theta = math.atan2(-nx * side, ny * side)
                    template = chair_meshes[chair_index % len(chair_meshes)]
                    obj = bpy.data.objects.new(f"Chair_Seat_{chair_index:03d}", template)
                    collection.objects.link(obj)
                    obj.location = (bx, by, 0.0)
                    obj.rotation_euler = (0.0, 0.0, -theta)
                    parent_to(obj, furn_group)
                    chair_index += 1

    # ---- signs (style + wayfinding) --------------------------------------
    signs_group = add_empty("Signs", collection, extras={"kind": "signs", "floor_id": FLOOR_ID})
    parent_to(signs_group, floor)

    def sign(name, text, plan, height, width, rotation_z, size=0.30):
        bx, by = to_blender(plan)
        holder = add_empty(
            f"Sign_{name}", collection, location=(bx, by, height), rotation_z=rotation_z,
            extras={"kind": "sign", "floor_id": FLOOR_ID, "text": text},
        )
        parent_to(holder, signs_group)
        panel_v, panel_f = [], []
        add_box(panel_v, panel_f, -width / 2, -0.02, width / 2, 0.02, -0.22, 0.22)
        panel = add_mesh_object(f"Sign_{name}_panel", panel_v, panel_f, sign_mat, collection)
        parent_to(panel, holder)
        txt = add_text_mesh(
            f"Sign_{name}_text", text, sign_text, collection,
            location=(0.0, -0.05, 0.0), rotation=(math.pi / 2, 0.0, 0.0), size=size,
        )
        parent_to(txt, holder)

    if FLOOR_ID == "5F":
        sign("lobby", "5F 阅览区", (24676, 49612), 2.35, 1.6, -math.pi / 2)
        sign("classic", "经典阅览室", (42666, 21800), 2.40, 2.6, 0.0, 0.34)
        sign("fiction", "英文小说", (36366, 72500), 1.55, 1.8, math.pi)
    elif FLOOR_ID == "3F":
        sign("floor", "3F", (25013, 49437), 2.30, 0.9, -math.pi / 2)
    elif not HALL:
        sign("floor", "2F", (43200, 18000), 2.30, 0.9, 0.0)

    scene.unit_settings.length_unit = "METERS"
    scene.view_settings.view_transform = "Standard"

    os.makedirs(os.path.dirname(os.path.abspath(ARGS.blend)), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(ARGS.blend))
    os.makedirs(os.path.dirname(os.path.abspath(ARGS.glb)), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=os.path.abspath(ARGS.glb),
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
    print("BUILT", FLOOR_ID, ARGS.blend, ARGS.glb)


def add_wedge_tread(verts, faces, a0, a1, z0, z1, ri, ro):
    def pt(r, a, z):
        return (r * math.cos(a), r * math.sin(a), z)

    base = len(verts)
    verts.extend([pt(ri, a0, z0), pt(ro, a0, z0), pt(ro, a1, z0), pt(ri, a1, z0)])
    verts.extend([pt(ri, a0, z1), pt(ro, a0, z1), pt(ro, a1, z1), pt(ri, a1, z1)])
    b, t = base, base + 4
    faces.append((t + 0, t + 1, t + 2, t + 3))
    faces.append((b + 3, b + 2, b + 1, b + 0))
    faces.append((b + 1, t + 1, t + 2, b + 2))
    faces.append((b + 0, b + 3, t + 3, t + 0))
    faces.append((b + 0, t + 0, t + 1, b + 1))
    faces.append((b + 2, t + 2, t + 3, b + 3))


def add_helical_stair(verts, faces, rise=2.1, ri=0.3, ro=1.5, turns=0.75, treads=13):
    total = turns * 2 * math.pi
    riser = rise / treads
    for k in range(treads):
        a0 = total * k / treads
        a1 = total * (k + 1) / treads
        add_wedge_tread(verts, faces, a0, a1, k * riser, (k + 1) * riser, ri, ro)
    a_top = total
    lx, ly = ro * math.cos(a_top), ro * math.sin(a_top)
    add_box(verts, faces, lx - 0.9, ly - 0.9, lx + 0.9, ly + 0.9, rise - 0.12, rise)


build()
