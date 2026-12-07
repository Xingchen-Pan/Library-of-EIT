"""Render the revised 5F increment evidence images."""
import argparse
import math
import os
import sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument("--blend", required=True)
p.add_argument("--out-dir", required=True)
p.add_argument("--view", required=True, choices=["top", "middle", "wall", "contact", "ring"])
p.add_argument("--width", type=int, default=1600)
p.add_argument("--height", type=int, default=1200)
p.add_argument("--samples", type=int, default=24)
args = p.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
scene.view_settings.exposure = 0.0

world = bpy.data.worlds.new("IncrementWorld")
world.use_nodes = True
bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
if bg:
    bg.inputs[0].default_value = (0.82, 0.86, 0.92, 1.0)
    bg.inputs[1].default_value = 0.65
scene.world = world

# neutral studio lights; no floor / wall / shelf is moved or hidden
for name, location, energy, size in (
    ("IncrementKey", (0.0, 0.0, 55.0), 4200.0, 32.0),
    ("IncrementFill", (-25.0, 10.0, 30.0), 1200.0, 18.0),
):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.size = size
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location

cam_data = bpy.data.cameras.new("IncrementCamera")
cam = bpy.data.objects.new("IncrementCamera", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.clip_start = 0.05
cam_data.clip_end = 300.0

if args.view == "top":
    cam.location = (0.0, 0.0, 80.0)
    target = Vector((0.0, 0.0, 18.0))
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 90.0
elif args.view == "middle":
    cam.location = (27.0, -35.0, 43.0)
    target = Vector((0.0, 0.0, 18.5))
    cam_data.lens = 43
elif args.view == "wall":
    cam.location = (-34.0, 13.0, 23.0)
    target = Vector((-28.275, 5.8, 19.0))
    cam_data.lens = 42
elif args.view == "contact":
    cam.location = (-28.275, 6.1, 42.0)
    target = Vector((-28.275, 5.8, 18.0))
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 13.0
else:
    # the north-west ring gap points toward the atrium centre
    cam.location = (-23.5, 9.5, 22.0)
    target = Vector((-29.2, 14.0, 18.55))
    cam_data.lens = 42

cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.render.filepath = os.path.join(os.path.abspath(args.out_dir), f"floor-5f-increment-{args.view}.png")
os.makedirs(os.path.dirname(scene.render.filepath), exist_ok=True)
bpy.ops.render.render(write_still=True)
print("RENDERED", scene.render.filepath)
