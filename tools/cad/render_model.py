"""Render quick preview images of a built floor .blend for visual QA.

Usage:
  blender -b --python tools/cad/render_model.py -- \
      --blend assets/models/eit-library/cad-v1/floor-5f.blend \
      --out cad/plans/model-5f-overview.png --view overview

Views: overview | atrium | reading
"""

import argparse
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv
argv = argv[argv.index("--") + 1 :] if "--" in argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--blend", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--view", default="overview")
ap.add_argument("--width", type=int, default=1100)
ap.add_argument("--height", type=int, default=700)
ap.add_argument("--samples", type=int, default=20)
ap.add_argument("--eye", default="", help="camera location x,y,z (metres, world)")
ap.add_argument("--target", default="", help="look-at point x,y,z (metres, world)")
args = ap.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=args.blend)
scene = bpy.context.scene

floor_y = 0.0
slab = bpy.data.objects.get("Slab")
if slab is not None:
    floor_y = slab.matrix_world.translation.z
else:
    for obj in scene.objects:
        if obj.type == "EMPTY" and obj.get("kind") == "floor":
            floor_y = obj.matrix_world.translation.z
            break
print("PREVIEW floor_y", floor_y)

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.resolution_percentage = 100
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.view_settings.view_transform = "Standard"

world = bpy.data.worlds.new("PreviewWorld")
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.86, 0.87, 0.88, 1.0)
    bg.inputs[1].default_value = 0.8
scene.world = world

sun_data = bpy.data.lights.new("PreviewSun", "SUN")
sun_data.energy = 3.0
sun_data.angle = math.radians(8)
sun = bpy.data.objects.new("PreviewSun", sun_data)
scene.collection.objects.link(sun)
sun.rotation_euler = (math.radians(52), math.radians(8), math.radians(-35))

for name, loc, energy in (
    ("FillA", (18, -20, floor_y + 9), 800),
    ("FillB", (-20, 12, floor_y + 8), 600),
):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.size = 12
    lo = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(lo)
    lo.location = loc

cam_data = bpy.data.cameras.new("PreviewCam")
cam = bpy.data.objects.new("PreviewCam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.lens = 28

if args.eye and args.target:
    ex, ey, ez = (float(v) for v in args.eye.split(","))
    tx, ty, tz = (float(v) for v in args.target.split(","))
    cam.location = (ex, ey, ez)
    target = Vector((tx, ty, tz))
elif args.view == "overview":
    cam.location = (30, -34, floor_y + 32)
    target = Vector((0, 0, floor_y + 1.0))
elif args.view == "atrium":
    cam.location = (0.0, -13.5, floor_y + 1.65)
    target = Vector((0.0, 1.5, floor_y + 2.2))
    cam_data.lens = 24
elif args.view == "reading":
    cam.location = (-0.5, -31.0, floor_y + 1.65)
    target = Vector((0.5, -8.0, floor_y + 1.35))
    cam_data.lens = 24
elif args.view == "north":
    # stand in the classical reading room and look north at the wall bookcases
    cam.location = (0.0, 29.5, floor_y + 1.65)
    target = Vector((0.0, 33.2, floor_y + 1.30))
    cam_data.lens = 24
elif args.view == "top":
    cam.location = (0.0, 0.0, floor_y + 60.0)
    target = Vector((0.0, 0.0, floor_y))
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 78
elif args.view == "classic_top":
    # orthographic top view over the classical reading room (round 6)
    cam.location = (0.0, 28.6, floor_y + 40.0)
    target = Vector((0.0, 28.6, floor_y))
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 36
elif args.view == "classic_wide":
    # stand at the south edge of the classical reading room and look north
    cam.location = (0.0, 25.5, floor_y + 1.65)
    target = Vector((0.0, 33.0, floor_y + 1.30))
    cam_data.lens = 24
elif args.view == "ring":
    # close-up of the north-west ring bookcase (plan 14000,35500)
    cam.location = (-25.3, 16.8, floor_y + 1.65)
    target = Vector((-29.2, 14.0, floor_y + 0.8))
    cam_data.lens = 26
elif args.view == "tabletop":
    cam.location = (-10.5, -28.5, floor_y + 4.8)
    target = Vector((-10.5, -28.5, floor_y + 0.8))
    cam_data.lens = 24
else:
    raise SystemExit("unknown view")

direction = target - cam.location
cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
scene.render.filepath = args.out
bpy.ops.render.render(write_still=True)
print("RENDERED", args.out)
