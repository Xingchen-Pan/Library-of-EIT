"""Dump a .blend's objects, transforms and materials to JSON for diffing.

Usage:
  blender -b --python tools/cad/inspect_blend.py -- \
      --blend assets/models/eit-library/cad-v1/floor-2f.blend --out tmp.json

The dump is read-only: it opens the file, records what is in the scene and
quits without saving.
"""

import argparse
import json
import sys

import bpy

argv = sys.argv
argv = argv[argv.index("--") + 1 :] if "--" in argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--blend", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=args.blend)
scene = bpy.context.scene

objects = {}
for obj in bpy.data.objects:
    entry = {
        "type": obj.type,
        "parent": obj.parent.name if obj.parent else None,
        "collections": sorted(c.name for c in obj.users_collection),
        "location": [round(v, 6) for v in obj.location],
        "rotation_euler": [round(v, 6) for v in obj.rotation_euler],
        "scale": [round(v, 6) for v in obj.scale],
        "matrix_world": [round(v, 6) for row in obj.matrix_world for v in row],
        "dimensions": [round(v, 6) for v in obj.dimensions],
        "hide_render": bool(obj.hide_render),
        "hide_viewport": bool(obj.hide_viewport),
        "extras": {
            k: obj[k]
            for k in obj.keys()
            if k not in {"_RNA_UI"}
        },
    }
    if obj.type == "MESH":
        corners = [obj.matrix_world @ __import__("mathutils").Vector(c) for c in obj.bound_box]
        entry["bbox_world"] = [
            [round(min(c[i] for c in corners), 6) for i in range(3)],
            [round(max(c[i] for c in corners), 6) for i in range(3)],
        ]
    if obj.type == "MESH" and obj.data is not None:
        entry["verts"] = len(obj.data.vertices)
        entry["faces"] = len(obj.data.polygons)
        entry["materials"] = [m.name if m else None for m in obj.data.materials]
    objects[obj.name] = entry

# location/rotation may contain non-serialisable values (IDProperty arrays are fine,
# but nested dicts can hold Vectors); coerce with a default=str fallback.
dump = {
    "file": args.blend,
    "scene": scene.name,
    "unit_settings": {
        "system": scene.unit_settings.system,
        "length_unit": scene.unit_settings.length_unit,
        "scale_length": scene.unit_settings.scale_length,
    },
    "collections": sorted(c.name for c in bpy.data.collections),
    "object_count": len(bpy.data.objects),
    "mesh_count": len(bpy.data.meshes),
    "material_count": len(bpy.data.materials),
    "materials": sorted(m.name for m in bpy.data.materials),
    "objects": objects,
}
with open(args.out, "w", encoding="utf-8") as handle:
    json.dump(dump, handle, ensure_ascii=False, indent=1, default=str)
print("DUMPED", args.out, len(objects), "objects")
