"""Render flat orthographic top views of the 5F model for the grid comparison sheets.

    blender -b --python tools/cad/render_grid_base.py -- \
        --blend assets/models/eit-library/cad-v1/floor-5f.blend \
        --data assets/models/eit-library/cad-v1/floor-data.json \
        --out-dir cad/plans

Produces three un-annotated base renders (to be overlaid with grid + labels by
tools/cad/annotate_grid_plan.py):

  grid-base-main.png      whole floor, 69 x 69 m frame   @ 60 px/m
  grid-base-atrium.png    atrium shelf ring, 32 x 32 m   @ 110 px/m
  grid-base-classic.png   classic reading room, 39 x 12 m @ 95 px/m

The camera is a top orthographic camera with +Y (north) up, so the image axes
are the model axes. Rendering uses the Workbench engine with flat lighting,
material colours and no shadows/cavity/outline (no shadows, bloom or depth of
field). To make book-spine orientation readable from above, shelf top caps /
cornices / the ring countertop are stripped above a per-type cut height (a plan
section just below the top of each bookcase). Walls and room massing blocks
stay at full height.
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
ap.add_argument("--out-dir", required=True)
args = ap.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
with open(os.path.abspath(args.data), encoding="utf-8") as fh:
    data = json.load(fh)
floor = next(f for f in data["floors"] if f["floor_id"] == "5F")
origin = floor["transform"]["plan_origin"]
elevation = floor["elevation_m"]
atrium = floor["details"]["atrium"]

# --------------------------------------------------------------------------
# frames: (centre_x_mm, centre_y_mm, width_mm, height_mm, px_per_m)
# --------------------------------------------------------------------------
FRAMES = {
    "main": (43200.0, 49500.0, 69000.0, 69000.0, 60.0),
    "atrium": (float(atrium["center"][0]), float(atrium["center"][1]), 32000.0, 32000.0, 110.0),
    "classic": (43500.0, 20000.0, 41000.0, 12000.0, 90.0),
}

# --------------------------------------------------------------------------
# flat plan palette (sRGB display colours)
# --------------------------------------------------------------------------
PALETTE = {
    "Marble": (0.93, 0.93, 0.91),
    "HerringboneFloor": (0.80, 0.66, 0.48),
    "ParquetWood": (0.80, 0.66, 0.48),
    "StoneWall": (0.52, 0.52, 0.50),
    "Partition": (0.63, 0.63, 0.61),
    "Facade": (0.30, 0.30, 0.30),
    "GlassPartition": (0.62, 0.78, 0.82),
    "WoodPanel": (0.46, 0.31, 0.19),
    "WalnutDark": (0.31, 0.19, 0.11),
    "ShelfWood": (0.55, 0.38, 0.22),
    "ShelfBlack": (0.14, 0.14, 0.15),
    "ShelfCharcoal": (0.17, 0.17, 0.18),
    "ShelfEndGrey": (0.32, 0.32, 0.33),
    "RoomPlaster": (0.79, 0.78, 0.75),
    "StoneInlay": (0.24, 0.22, 0.19),
    "Ceiling": (0.92, 0.91, 0.88),
    "NookTableTop": (0.34, 0.34, 0.35),
    "NookChair": (0.70, 0.68, 0.64),
    "TableTop": (0.72, 0.57, 0.38),
    "SignPanel": (0.95, 0.94, 0.90),
    "SignText": (0.15, 0.15, 0.16),
}

# --------------------------------------------------------------------------
# flat unlit material override: every material becomes a pure emission shader
# so the render is a true flat colour plan (no shadows, bloom or depth of field)
# --------------------------------------------------------------------------
def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


flat_colors = {}
for mat in bpy.data.materials:
    base = mat.name.split(".")[0]
    if base.startswith("Book_"):
        color = tuple(mat.diffuse_color[:3])
    elif base in PALETTE:
        color = PALETTE[base]
    elif mat.diffuse_color[0] > 0.98 and mat.diffuse_color[1] > 0.98 and mat.diffuse_color[2] > 0.98:
        # textured floor material has no viewport colour set by the builder
        color = (0.80, 0.66, 0.48)
    else:
        color = tuple(mat.diffuse_color[:3])
    flat_colors[mat.name] = color
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (
        srgb_to_linear(color[0]),
        srgb_to_linear(color[1]),
        srgb_to_linear(color[2]),
        1.0,
    )
    emit.inputs["Strength"].default_value = 1.0
    links.new(emit.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = (*color, 1.0)


def plan_accent_material(name, color):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (
        srgb_to_linear(color[0]),
        srgb_to_linear(color[1]),
        srgb_to_linear(color[2]),
        1.0,
    )
    emit.inputs["Strength"].default_value = 1.0
    links.new(emit.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = (*color, 1.0)
    return mat


# accent colours for the two architectural boundary elements the sheets must
# show: the atrium railing (blue) and the interior wall linings (orange)
RAILING_COLOR = (0.12, 0.42, 0.72)
INTERIOR_WALL_COLOR = (0.88, 0.47, 0.16)
railing_mat = plan_accent_material("PlanRailing", RAILING_COLOR)
interior_wall_mat = plan_accent_material("PlanInteriorWall", INTERIOR_WALL_COLOR)
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    kind = obj.get("kind")
    accent = None
    if kind == "railing":
        accent = railing_mat
    elif kind == "interior_wall":
        accent = interior_wall_mat
    if accent is None or not obj.data.materials:
        continue
    for index in range(len(obj.data.materials)):
        obj.data.materials[index] = accent

# --------------------------------------------------------------------------
# plan section: remove shelf top caps / cornices / ring countertop so the
# book tops and the empty shelf boards show the book-spine side
# --------------------------------------------------------------------------
CUT_HEIGHT = {
    "no1": 2.27,
    "no2": 1.21,
    "no3": 2.31,
    "classic": 2.55,
    "classic-long": 2.55,
    "curved-classic": 2.50,
    "ring": 0.97,
}

import bmesh

cut_count = 0
for obj in bpy.data.objects:
    if obj.type != "MESH" or obj.parent is None or not obj.parent.name.startswith("5F-C"):
        continue
    stype = obj.parent.get("type")
    cut = CUT_HEIGHT.get(stype)
    if cut is None:
        continue
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    remove = [f for f in bm.faces if f.calc_center_median().z > cut]
    if remove:
        bmesh.ops.delete(bm, geom=remove, context="FACES")
        bm.to_mesh(obj.data)
        cut_count += 1
    bm.free()

# hide elements that are not part of the 5F interior plan (lower rotunda drum,
# wall signs hanging over the floor)
hidden = 0
for obj in bpy.data.objects:
    kind = obj.get("kind")
    if kind in ("atrium_level", "sign") or obj.name.startswith("Sign_"):
        obj.hide_render = True
        hidden += 1

# --------------------------------------------------------------------------
# scene / flat rendering setup
# --------------------------------------------------------------------------
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT"
scene.eevee.taa_render_samples = 16
scene.eevee.use_raytracing = False
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0

world = bpy.data.worlds.new("GridWhite")
world.use_nodes = True
bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
if bg:
    bg.inputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
    bg.inputs[1].default_value = 1.0
scene.world = world


def make_camera():
    cam_data = bpy.data.cameras.new("GridCam")
    cam = bpy.data.objects.new("GridCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.type = "ORTHO"
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    # default camera orientation looks down -Z with +Y up -> plan north is up
    cam.rotation_euler = (0.0, 0.0, 0.0)
    return cam, cam_data


os.makedirs(os.path.abspath(args.out_dir), exist_ok=True)
cam, cam_data = make_camera()

for name, (cx, cy, w_mm, h_mm, px_per_m) in FRAMES.items():
    width_px = int(round(w_mm / 1000.0 * px_per_m))
    height_px = int(round(h_mm / 1000.0 * px_per_m))
    cam.location = (
        (cx - origin[0]) / 1000.0,
        -(cy - origin[1]) / 1000.0,
        elevation + 60.0,
    )
    cam_data.ortho_scale = w_mm / 1000.0
    scene.render.resolution_x = width_px
    scene.render.resolution_y = height_px
    out = os.path.join(os.path.abspath(args.out_dir), f"grid-base-{name}.png")
    scene.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print(f"GRID BASE {name}: {width_px}x{height_px} @ {px_per_m} px/m -> {out}")

print(f"cut shelf caps: {cut_count}, hidden objects: {hidden}")
