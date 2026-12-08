"""Measure angular coverage of the 2F hand-edit ring pieces.

Usage:
  blender -b --python tools/cad/measure_2f_ring.py -- \
      --blend assets/models/eit-library/cad-v1/floor-2f.blend --out tmp.json

For every mesh under the imported 5F atrium ring (ring walls, arc fills,
curved shelves) print the world-space radius range and compass-bearing range,
so the open gaps can be compared with the red/blue markup.
"""

import argparse
import json
import math
import sys

import bpy

argv = sys.argv
argv = argv[argv.index("--") + 1 :] if "--" in argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--blend", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args(argv)

bpy.ops.wm.open_mainfile(filepath=args.blend)

rows = []
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    name = obj.name
    if not (
        name.startswith(("Atrium_Ring_Wall", "WALL-ARC-FILL", "SHELF-CURVED"))
        or name.startswith(("2F-", "Arcade_", "Slab"))
    ):
        continue
    mw = obj.matrix_world
    rs = []
    angs = []
    for vertex in obj.data.vertices:
        p = mw @ vertex.co
        r = math.hypot(p.x, p.y)
        ang = (math.degrees(math.atan2(p.x, p.y))) % 360.0
        rs.append(r)
        angs.append(ang)
    # unwrap the bearing circle: choose the largest gap to start after
    order = sorted(range(len(angs)), key=lambda i: angs[i])
    sorted_angles = [angs[i] for i in order]
    gaps = [
        ((sorted_angles[(i + 1) % len(sorted_angles)] - sorted_angles[i]) % 360.0, i)
        for i in range(len(sorted_angles))
    ]
    gap, idx = max(gaps)
    start = (idx + 1) % len(sorted_angles)
    unwrapped = []
    base = sorted_angles[start]
    for k in range(len(sorted_angles)):
        a = sorted_angles[(start + k) % len(sorted_angles)]
        while a < base - 1e-9:
            a += 360.0
        base = a
        unwrapped.append(a)
    rows.append(
        {
            "name": name,
            "r_min": round(min(rs), 3),
            "r_max": round(max(rs), 3),
            "ang_start": round(unwrapped[0] % 360.0, 2),
            "ang_end": round(unwrapped[-1] % 360.0, 2),
            "span": round(unwrapped[-1] - unwrapped[0], 2),
            "z_min": round(min((mw @ v.co).z for v in obj.data.vertices), 3),
            "z_max": round(max((mw @ v.co).z for v in obj.data.vertices), 3),
        }
    )

rows.sort(key=lambda row: (row["r_min"], row["ang_start"]))
with open(args.out, "w", encoding="utf-8") as handle:
    json.dump(rows, handle, ensure_ascii=False, indent=1)
for row in rows:
    if row["r_min"] > 9:
        print(
            f"{row['name']:28s} r {row['r_min']:6.2f}-{row['r_max']:6.2f} "
            f"ang {row['ang_start']:7.2f}-{row['ang_end']:7.2f} span {row['span']:6.2f} "
            f"z {row['z_min']:.2f}-{row['z_max']:.2f}"
        )
print("WROTE", args.out)
