"""Render round-9 evidence images without modifying the delivered blend."""
import argparse
import os
import sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument("--blend", required=True)
p.add_argument("--out-dir", required=True)
p.add_argument("--view", required=True, choices=["top", "ring-left", "ring-right", "middle", "classic"])
p.add_argument("--width", type=int, default=1600)
p.add_argument("--height", type=int, default=1200)
p.add_argument("--samples", type=int, default=24)
args = p.parse_args(argv)
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
world = bpy.data.worlds.new("Round9World")
world.use_nodes = True
bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
if bg:
    bg.inputs[0].default_value = (0.82, 0.86, 0.92, 1.0)
    bg.inputs[1].default_value = 0.65
scene.world = world
for name, location, energy, size in (("Round9Key", (0, 0, 55), 4200, 32), ("Round9Fill", (-25, 10, 30), 1200, 18)):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.size = energy, size
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
cam_data = bpy.data.cameras.new("Round9Camera")
cam = bpy.data.objects.new("Round9Camera", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
cam_data.clip_start, cam_data.clip_end = 0.05, 300.0
if args.view == "top":
    cam.location = (0, 0, 80)
    target = Vector((0, 0, 18))
    cam_data.type, cam_data.ortho_scale = "ORTHO", 90.0
elif args.view == "ring-left":
    cam.location = (-23.5, 9.5, 22.0)
    target = Vector((-29.2, 14.0, 18.55))
    cam_data.lens = 42
elif args.view == "ring-right":
    cam.location = (23.5, 9.5, 22.0)
    target = Vector((29.2, 14.0, 18.55))
    cam_data.lens = 42
elif args.view == "middle":
    cam.location = (27.0, -35.0, 43.0)
    target = Vector((0, 0, 18.5))
    cam_data.lens = 43
else:
    cam.location = (0.0, 10.0, 22.0)
    target = Vector((0.0, 26.0, 19.0))
    cam_data.lens = 16
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.render.filepath = os.path.join(os.path.abspath(args.out_dir), f"floor-5f-round9-{args.view}.png")
os.makedirs(os.path.dirname(scene.render.filepath), exist_ok=True)
bpy.ops.render.render(write_still=True)
print("RENDERED", scene.render.filepath)
