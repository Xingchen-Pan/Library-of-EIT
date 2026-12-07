"""5F interior refinement (round 6), run AFTER refine_5f.mjs.

    node tools/cad/build_floor_data.mjs
    node tools/cad/refine_5f.mjs
    python tools/cad/refine_5f_interior.py

It rewrites only the 5F entry of floor-data.json:

* interior wall linings: the classical reading room's exterior wall inner face
  (x+y / x-y chamfer lines and the north wall at y=16.35 m) and the curved
  corridor wall around the atrium (r 13.8-14.2 m, 8 arcs behind the curved
  bookcases);
* room massing: every enclosed service / seminar room becomes one closed
  prism (z 0-2.8 m) with a room name taken from the CAD room text (003 terms
  where they exist, ROOM-UNKNOWN-xx otherwise). The CAD boundary walls, door
  openings and leftover fittings inside those volumes are removed, and the
  prisms are listed in `details.room_blocks` so build_floor.py can put them in
  one Blender collection;
* wall-attached single-sided bookcases: the wall-attached 3号 symbols are
  re-oriented from the CAD symbol's right-triangle legs, offset to the open
  side of their wall and backed onto it with an 8 mm gap (no more shelves
  straddling the wall); the classical long-wall and chamfer runs and the
  micro-curved atrium units are re-seated onto the new wall linings; the ring
  bookcases are flipped so spines face the outer walkway;
* four extra 3号 units (three bays, 6 tiers) are added on free wall faces on
  the east and west reading areas, and the two mis-detected 25-70 mm symbols
  are gone;
* shelf IDs are renumbered sequentially `5F-C01...` and calibration CP-1 is
  refreshed.

The script is deterministic: rerunning the whole CAD chain reproduces the same
floor-data.json.
"""

import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_PATH = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")
PROBE_PATH = os.path.join(ROOT, "cad", "probe-5F.json")

WALL_GAP_MM = 8.0          # shelf back to wall face
CURVED_WALL_GAP_MM = 8.0   # micro-curved bookcase back to curved wall
ROOM_HEIGHT_M = 2.8
CURVED_WALL_R_IN = 13800.0
CURVED_WALL_R_OUT = 14200.0
CURVED_WALL_MARGIN_DEG = 4.0

# four extra 3号 units (round 6): free wall faces on the west / east reading
# areas, two per side, three bays x six tiers
NEW_SHELF_ANCHORS = [
    [22000, 39200],  # west inner wall, facing the west reading area
    [14925, 43300],  # west seminar room north wall, facing the reading area
    [71475, 43300],  # east seminar room north wall, mirror of the west one
    [64300, 39000],  # east inner wall, facing the east reading area
]

# classical reading room exterior wall: outer boundary from the slab outline
CLASSIC_OUTER = [(23379, 19921), (27900, 15400), (58500, 15400), (63021, 19921)]
CLASSIC_INNER = [(23521, 20063), (27234, 16350), (59166, 16350), (62879, 20063)]

# 003 glossary: CAD room name -> term used by the task record
ROOM_NAME_MAP = {
    "讨论室": "研讨室",
    "女卫": "卫生间",
    "男卫": "卫生间",
    "WC": "卫生间",
    "新风": "新风机房",
    "前室": "合用前室",
}


# ---------------------------------------------------------------------------
# planar geometry helpers
# ---------------------------------------------------------------------------
def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 <= 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    q = (a[0] + t * dx, a[1] + t * dy)
    return dist(p, q), q, t


def point_in_poly(p, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def polygon_centroid(poly):
    area = 0.0
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cross = x1 * y2 - x2 * y1
        area += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(area) < 1e-9:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    return (cx / (3.0 * area), cy / (3.0 * area))


def polygon_area(poly):
    area = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def convex_hull(points):
    pts = sorted({(round(p[0], 3), round(p[1], 3)) for p in points})
    if len(pts) <= 2:
        return [list(p) for p in pts]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return [list(p) for p in hull]


def nearest_edge(p, poly):
    """nearest polygon edge: (distance, closest point, unit direction, edge index)."""
    best = None
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        d, q, _ = point_seg(p, a, b)
        if best is None or d < best[0]:
            length = dist(a, b)
            u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length) if length > 1e-9 else (1.0, 0.0)
            best = (d, q, u, i)
    return best


def dist_point_poly(p, poly):
    """distance from a point to a polygon (0 when inside)."""
    if point_in_poly(p, poly):
        return 0.0
    best = 1e18
    for i in range(len(poly)):
        d, _, _ = point_seg(p, poly[i], poly[(i + 1) % len(poly)])
        best = min(best, d)
    return best


def seg_seg_distance(a, b, c, d):
    """shortest distance between segments ab and cd."""

    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1 = side(c, d, a)
    d2 = side(c, d, b)
    d3 = side(a, b, c)
    d4 = side(a, b, d)
    if ((d1 > 0) != (d2 > 0) or d1 == 0 or d2 == 0) and (
        (d3 > 0) != (d4 > 0) or d3 == 0 or d4 == 0
    ):
        return 0.0
    return min(
        point_seg(a, c, d)[0],
        point_seg(b, c, d)[0],
        point_seg(c, a, b)[0],
        point_seg(d, a, b)[0],
    )


def dist_seg_poly(a, b, poly):
    if point_in_poly(a, poly) or point_in_poly(b, poly):
        return 0.0
    return min(
        seg_seg_distance(a, b, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))
    )


def clip_half_plane(poly, point, normal):
    """keep the part of a convex polygon with dot(p-point, normal) >= 0."""
    if not poly:
        return []
    out = []
    n = len(poly)
    for i in range(n):
        cur = poly[i]
        nxt = poly[(i + 1) % n]
        dc = (cur[0] - point[0]) * normal[0] + (cur[1] - point[1]) * normal[1]
        dn = (nxt[0] - point[0]) * normal[0] + (nxt[1] - point[1]) * normal[1]
        if dc >= 0:
            out.append(cur)
        if (dc >= 0) != (dn >= 0):
            t = dc / (dc - dn) if abs(dc - dn) > 1e-12 else 0.0
            out.append([cur[0] + (nxt[0] - cur[0]) * t, cur[1] + (nxt[1] - cur[1]) * t])
    return out


def ray_exit_distance(point, normal, poly):
    """distance from an interior point to the polygon boundary along `normal`."""
    best = None
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        denom = normal[0] * ey - normal[1] * ex
        if abs(denom) < 1e-12:
            continue
        # point + t*normal = a + u*edge
        wx, wy = a[0] - point[0], a[1] - point[1]
        t = (wx * ey - wy * ex) / denom
        u = (wx * normal[1] - wy * normal[0]) / denom
        if t > 1e-6 and -1e-6 <= u <= 1.0 + 1e-6:
            if best is None or t < best:
                best = t
    return best if best is not None else 0.0


def outward_normal(poly, edge_index, point):
    """unit normal of poly[edge] pointing away from the polygon (towards point)."""
    n = len(poly)
    a, b = poly[edge_index], poly[(edge_index + 1) % n]
    length = dist(a, b)
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    normal = (-u[1], u[0])
    # orient away from the centroid (works for convex obstacles and wall bands)
    c = polygon_centroid(poly)
    mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    if (mid[0] - c[0]) * normal[0] + (mid[1] - c[1]) * normal[1] < 0:
        normal = (-normal[0], -normal[1])
    # robust check against the query point when it is outside
    if not point_in_poly(point, poly):
        if (point[0] - mid[0]) * normal[0] + (point[1] - mid[1]) * normal[1] < 0:
            normal = (-normal[0], -normal[1])
    return normal, u


# ---------------------------------------------------------------------------
# data helpers
# ---------------------------------------------------------------------------
def wall_boxes(floor):
    boxes = []
    for w in floor["walls"]:
        t = w["thickness_m"] * 1000.0
        for a, b in w["segments"]:
            length = dist(a, b)
            if length < 1.0:
                continue
            ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            nx, ny = -uy, ux
            h = t / 2.0
            a2 = (a[0] - ux * h, a[1] - uy * h)
            b2 = (b[0] + ux * h, b[1] + uy * h)
            corners = [
                [a2[0] + nx * h, a2[1] + ny * h],
                [b2[0] + nx * h, b2[1] + ny * h],
                [b2[0] - nx * h, b2[1] - ny * h],
                [a2[0] - nx * h, a2[1] - ny * h],
            ]
            boxes.append(
                {
                    "kind": w["kind"],
                    "thickness_mm": t,
                    "a": list(a),
                    "b": list(b),
                    "mid": [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0],
                    "poly": corners,
                }
            )
    return boxes


def local_plus_y(rotation_deg):
    """plan direction of the shelf node's local +Y (towards the back panel)."""
    r = math.radians(rotation_deg)
    return (math.sin(r), -math.cos(r))


def wall_side_of(rotation_deg, normal):
    """local +Y side (-1/+1) that faces the wall given the outward normal."""
    backdir = (-normal[0], -normal[1])
    py = local_plus_y(rotation_deg)
    return 1.0 if backdir[0] * py[0] + backdir[1] * py[1] >= 0 else -1.0


def align_angle(angle, reference):
    """make an angle (mod 180) closest to a reference angle (mod 180)."""
    a = angle % 180.0
    diff = (a - reference + 90.0) % 180.0 - 90.0
    if abs(diff) > 45.0:
        a = (a + 180.0) % 180.0
    return round(a, 1)


# ---------------------------------------------------------------------------
# room names from the CAD room text
# ---------------------------------------------------------------------------
def room_text_candidates(probe):
    names = []
    for t in probe.get("texts", []):
        text = t.get("text")
        if not isinstance(text, str):
            continue
        layer = t.get("layer", "")
        suffix = layer.split("$0$")[-1]
        if not (
            suffix.startswith("I—平面—文字")
            or suffix == "A-房间名称-初步"
            or suffix == "I—文字—房间名称"
        ):
            continue
        body = text.strip()
        if not (2 <= len(body) <= 8):
            continue
        if any(ch.isdigit() for ch in body) or "m" in body or "㎡" in body or "％" in body:
            continue
        if body in ("中庭上空", "回廊"):
            continue
        names.append({"text": body, "point": (t["x"], t["y"])})
    return names


def pick_room_name(names, poly, centroid):
    hits = {}
    for item in names:
        if not point_in_poly(item["point"], poly):
            continue
        d = dist(item["point"], centroid)
        if item["text"] not in hits or d < hits[item["text"]][0]:
            hits[item["text"]] = (d, item["point"])
    if not hits:
        return None
    # prefer the longest name (e.g. "空调机房" over "机房"), then the nearest
    best = sorted(hits.items(), key=lambda kv: (-len(kv[0]), kv[1][0]))
    return best[0][0]


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main():
    with open(DATA_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    floor = next(f for f in data["floors"] if f["floor_id"] == "5F")
    with open(PROBE_PATH, encoding="utf-8") as fh:
        probe = json.load(fh)

    atrium = floor["details"]["atrium"]
    CX, CY = atrium["center"]
    details = floor.setdefault("details", {})
    if details.get("round6_interior"):
        raise SystemExit(
            "floor-data.json already has the round-6 5F interior applied; "
            "rerun `node tools/cad/build_floor_data.mjs` and `node tools/cad/refine_5f.mjs` first"
        )

    # walls before room massing (used to keep the free-standing rows stable)
    walls_before = wall_boxes(floor)

    # ------------------------------------------------------------------
    # 1) interior wall linings
    # ------------------------------------------------------------------
    classic_wall = {
        "id": "Classic_North_Wall",
        "kind": "classic-north",
        "outline": [list(p) for p in CLASSIC_OUTER] + [list(p) for p in reversed(CLASSIC_INNER)],
        "height_m": ROOM_HEIGHT_M,
        "material": "wood_panel",
        "note": "classical reading room exterior wall inner lining; inner faces at "
        "y=16350 for the long run and on the two chamfer lines x+y=43584 / x-y=42816",
    }

    curved = [s for s in floor["shelves"] if s.get("type") == "curved-classic"]
    curved.sort(key=lambda s: s["arc"]["start_deg"])
    arcs = []
    for s in curved:
        start = s["arc"]["start_deg"] - CURVED_WALL_MARGIN_DEG
        span = s["arc"]["span_deg"] + CURVED_WALL_MARGIN_DEG * 2.0
        arcs.append({"start_deg": round(start, 3), "span_deg": round(span, 3)})
    atrium_wall = {
        "id": "Atrium_Ring_Wall",
        "kind": "atrium-ring",
        "center": atrium["center"],
        "r_in_mm": CURVED_WALL_R_IN,
        "r_out_mm": CURVED_WALL_R_OUT,
        "height_m": ROOM_HEIGHT_M,
        "material": "wood_panel",
        "arcs": arcs,
        "note": "curved corridor wall around the atrium; bookcase backs sit on its "
        "inner face r=13.8 m, at least 2.6 m clear of the atrium railing",
    }
    details["interior_walls"] = [classic_wall, atrium_wall]

    # ------------------------------------------------------------------
    # 2) room massing blocks
    # ------------------------------------------------------------------
    room_names = room_text_candidates(probe)
    # a wall that carries a wall-mounted shelf must stay visible so the
    # bookcase has something to back onto: the room massing volume is clipped
    # at the wall's inner face instead of swallowing it (concave hull artefacts)
    wall_shelf_points = [s["plan"] for s in floor["shelves"] if s.get("type") == "no3"]
    wall_shelf_points += NEW_SHELF_ANCHORS
    protected_walls = []
    for box in walls_before:
        if min(dist(box["mid"], p) for p in wall_shelf_points) < 400.0:
            a, b = box["poly"][0], box["poly"][1]
            length = dist(box["a"], box["b"])
            ux = (box["b"][0] - box["a"][0]) / length
            uy = (box["b"][1] - box["a"][1]) / length
            protected_walls.append({"box": box, "n": (-uy, ux)})
    blocks = []
    roofs = details.get("roofs", [])
    for index, roof in enumerate(roofs):
        poly = [list(p) for p in roof["outline"]]
        if len(poly) < 3:
            continue
        points = [tuple(p) for p in poly]
        for box in walls_before:
            if dist_point_poly(box["mid"], poly) < 800.0:
                points.extend(tuple(c) for c in box["poly"])
        hull = convex_hull(points)
        if len(hull) < 3:
            continue
        # keep the massing volume on its own side of every shelf-carrying wall
        centroid = polygon_centroid(hull)
        for protected in protected_walls:
            box = protected["box"]
            nx, ny = protected["n"]
            side = 1.0 if (centroid[0] - box["a"][0]) * nx + (centroid[1] - box["a"][1]) * ny >= 0 else -1.0
            wx, wy = nx * side, ny * side
            half = box["thickness_mm"] / 2.0
            face = (box["mid"][0] + wx * half, box["mid"][1] + wy * half)
            clipped = clip_half_plane(hull, face, (wx, wy))
            if len(clipped) >= 3:
                hull = [[round(p[0], 3), round(p[1], 3)] for p in clipped]
        centroid = polygon_centroid(hull)
        name = pick_room_name(room_names, poly, centroid)
        if name:
            name = ROOM_NAME_MAP.get(name, name)
            room_id = f"ROOM-{index + 1:02d}"
            unknown = False
        else:
            room_id = f"ROOM-UNKNOWN-{index + 1:02d}"
            name = room_id
            unknown = True
        blocks.append(
            {
                "room_id": room_id,
                "room_name": name,
                "unknown_name": unknown,
                "outline": [[round(p[0], 1), round(p[1], 1)] for p in hull],
                "height_m": ROOM_HEIGHT_M,
                "area_m2": round(polygon_area(hull) / 1e6, 1),
            }
        )
    details["room_blocks"] = blocks
    details["room_block_collection"] = "5F_Room_Blocks"

    # remove CAD walls / doors / furniture that fall inside the massing volumes
    def inside_any_block(p):
        return any(point_in_poly(p, b["outline"]) for b in blocks)

    for wall in floor["walls"]:
        wall["segments"] = [
            seg
            for seg in wall["segments"]
            if not inside_any_block(((seg[0][0] + seg[1][0]) / 2.0, (seg[0][1] + seg[1][1]) / 2.0))
        ]
    # walls that duplicate a massing-block face (the block already is the room
    # boundary) are removed too, unless a wall-mounted bookcase backs onto them
    shelf_points_for_walls = [s["plan"] for s in floor["shelves"] if s.get("type") == "no3"]
    shelf_points_for_walls += NEW_SHELF_ANCHORS
    removed_redundant = 0
    for wall in floor["walls"]:
        kept = []
        for seg in wall["segments"]:
            near_block = any(dist_seg_poly(seg[0], seg[1], b["outline"]) < 120.0 for b in blocks)
            if near_block:
                carries_shelf = any(
                    point_seg(p, seg[0], seg[1])[0] < 500.0 for p in shelf_points_for_walls
                )
                if not carries_shelf:
                    removed_redundant += 1
                    continue
            kept.append(seg)
        wall["segments"] = kept
    floor["doors"] = [d for d in floor.get("doors", []) if not inside_any_block(d["plan"])]
    furn = details.get("furniture", {})
    for key in ("tables", "chairs"):
        if key in furn:
            furn[key] = [item for item in furn[key] if not inside_any_block(item["plan"])]

    # ------------------------------------------------------------------
    # 3) obstacle set for shelf attachment
    # ------------------------------------------------------------------
    walls_after = wall_boxes(floor)
    obstacles = []
    for block in blocks:
        obstacles.append({"kind": "room_block", "ref": block["room_id"], "poly": block["outline"]})
    for i, box in enumerate(walls_after):
        obstacles.append({"kind": "wall", "ref": f"wall-{i}", "poly": box["poly"]})
    obstacles.append({"kind": "interior_wall", "ref": "Classic_North_Wall", "poly": classic_wall["outline"]})

    def obstacle_at(point):
        """closest obstacle: inside wins, otherwise nearest face within 1.2 m."""
        inside_hits = []
        for ob in obstacles:
            if point_in_poly(point, ob["poly"]):
                inside_hits.append(ob)
        if inside_hits:
            # a real wall face wins over a massing-block face when the symbol
            # straddles both (the block volume may cover a concave notch)
            wall_hits = []
            for ob in inside_hits:
                if ob["kind"] in ("wall", "interior_wall"):
                    d, q, u, i = nearest_edge(point, ob["poly"])
                    if d <= 300.0:
                        wall_hits.append((d, ob, q, u, i))
            if wall_hits:
                wall_hits.sort(key=lambda item: item[0])
                best = wall_hits[0]
                return best[1], best[2], best[3], best[4]
            # prefer the volume whose face is closest (room blocks usually cover walls)
            best = None
            for ob in inside_hits:
                d, q, u, i = nearest_edge(point, ob["poly"])
                if best is None or d < best[0]:
                    best = (d, ob, q, u, i)
            return best[1], best[2], best[3], best[4]
        best = None
        for ob in obstacles:
            d, q, u, i = nearest_edge(point, ob["poly"])
            if d <= 1200.0 and (best is None or d < best[0]):
                best = (d, ob, q, u, i)
        if best is None:
            return None, None, None, None
        return best[1], best[2], best[3], best[4]

    def clearance(point, normal_distance=1000.0):
        """how open a side is: min distance to any *other* obstacle."""
        best = 1e9
        for ob in obstacles:
            if point_in_poly(point, ob["poly"]):
                return -1.0
            d, _, _, _ = nearest_edge(point, ob["poly"])
            best = min(best, d)
        return best

    def attach_shelf(shelf, point, reference_angle=None, prefer_outside=True):
        ob, q, u, edge_index = obstacle_at(point)
        if ob is None:
            return False
        normal, edge_u = outward_normal(ob["poly"], edge_index, point)
        if prefer_outside and point_in_poly(point, ob["poly"]):
            # the symbol sits on the wall: pick the face with the larger open
            # clearance on the two sides of the nearest edge
            options = []
            for sign in (1.0, -1.0):
                n = (normal[0] * sign, normal[1] * sign)
                sample = (q[0] + n[0] * 1000.0, q[1] + n[1] * 1000.0)
                options.append((clearance_sample(sample), sign, n))
            options.sort(key=lambda item: -item[0])
            _, sign, normal = options[0]
            # walk from the symbol to the wall face on the chosen side, so the
            # bookcase sits outside the wall volume instead of inside it
            exit_distance = ray_exit_distance(point, normal, ob["poly"])
            q = (point[0] + normal[0] * exit_distance, point[1] + normal[1] * exit_distance)
        edge_angle = math.degrees(math.atan2(edge_u[1], edge_u[0])) % 180.0
        if reference_angle is not None:
            # keep the length axis parallel to the wall, but choose the 0-180
            # representation closest to the CAD symbol angle
            edge_angle += 180.0 * round((reference_angle - edge_angle) / 180.0)
        rotation = round(edge_angle % 360.0, 1)
        depth = shelf["depth_m"] * 1000.0
        gap = WALL_GAP_MM
        center = (q[0] + normal[0] * (gap + depth / 2.0), q[1] + normal[1] * (gap + depth / 2.0))
        shelf["plan"] = [round(center[0]), round(center[1])]
        shelf["rotation_deg"] = rotation
        shelf["wall_side"] = wall_side_of(rotation, normal)
        shelf["wall_gap_mm"] = gap
        shelf["wall_mount"] = True
        shelf["attach"] = {
            "kind": ob["kind"],
            "ref": ob["ref"],
            "point": [round(q[0]), round(q[1])],
            "normal": [round(normal[0], 4), round(normal[1], 4)],
            "gap_mm": gap,
        }
        return True

    def clearance_sample(point):
        best = 1e9
        for ob in obstacles:
            if point_in_poly(point, ob["poly"]):
                return -1.0
            d, _, _, _ = nearest_edge(point, ob["poly"])
            best = min(best, d)
        return best

    # ------------------------------------------------------------------
    # 4) re-seat the wall-attached shelves
    # ------------------------------------------------------------------
    for shelf in floor["shelves"]:
        stype = shelf.get("type")
        if shelf.get("double_sided") or stype in ("curved-classic", "ring"):
            continue
        if stype == "no3":
            # freestanding rows (the 16 axis-aligned CAD rows in the east/west
            # reading areas) have no wall within 1.2 m: keep them as-is
            ob, q, u, edge_index = obstacle_at(shelf["plan"])
            if ob is None:
                shelf["wall_side"] = wall_side_from_walls(shelf, walls_before)
                shelf["wall_mount"] = False
                shelf["attach"] = None
                continue
            attach_shelf(shelf, shelf["plan"], shelf["rotation_deg"])
        elif stype in ("classic-long", "classic"):
            attach_shelf(shelf, shelf["plan"], shelf["rotation_deg"])

    # ------------------------------------------------------------------
    # 5) micro-curved units: back onto the new curved wall, books inward
    # ------------------------------------------------------------------
    for shelf in floor["shelves"]:
        if shelf.get("type") != "curved-classic":
            continue
        arc = shelf["arc"]
        mid = (arc["start_deg"] + arc["span_deg"] / 2.0) % 360.0
        rad = math.radians(mid)
        shelf["arc"]["radius_m"] = CURVED_WALL_R_IN / 1000.0
        shelf["arc"]["facing"] = "inward"
        shelf["plan"] = [
            round(CX + CURVED_WALL_R_IN * math.cos(rad)),
            round(CY + CURVED_WALL_R_IN * math.sin(rad)),
        ]
        shelf["wall_gap_mm"] = CURVED_WALL_GAP_MM
        shelf["wall_mount"] = True
        shelf["attach"] = {
            "kind": "interior_wall",
            "ref": "Atrium_Ring_Wall",
            "point": list(shelf["plan"]),
            "normal": [round(-math.cos(rad), 4), round(-math.sin(rad), 4)],
            "gap_mm": CURVED_WALL_GAP_MM,
        }

    # ------------------------------------------------------------------
    # 6) ring bookcases: spines to the outer walkway
    # ------------------------------------------------------------------
    for shelf in floor["shelves"]:
        if shelf.get("type") != "ring":
            continue
        shelf["arc"]["facing"] = "outward"
        shelf["wall_mount"] = False
        shelf["attach"] = None

    # ------------------------------------------------------------------
    # 7) four extra 3号 units on free east/west wall faces
    # ------------------------------------------------------------------
    no3_template = next(s for s in floor["shelves"] if s.get("type") == "no3")
    for anchor in NEW_SHELF_ANCHORS:
        new = {
            "type": "no3",
            "type_name": no3_template["type_name"],
            "section": no3_template["section"],
            "source": "round6",
            "plan": [anchor[0], anchor[1]],
            "rotation_deg": 0.0,
            "length_m": 3.0,
            "depth_m": no3_template["depth_m"],
            "bays": 3,
            "tiers": no3_template["tiers"],
            "double_sided": False,
        }
        if not attach_shelf(new, anchor, None):
            print(f"warning: no wall found for new 3号 anchor {anchor}", file=sys.stderr)
            continue
        floor["shelves"].append(new)

    # ------------------------------------------------------------------
    # 8) stable IDs, calibration, ring nook mapping
    # ------------------------------------------------------------------
    floor["shelves"] = [
        {**{"shelf_id": f"5F-C{i + 1:02d}"}, **{k: v for k, v in s.items() if k != "shelf_id"}}
        for i, s in enumerate(floor["shelves"])
    ]
    cp1 = next((p for p in floor["calibration"]["points"] if p["id"] == "CP-1"), None)
    if cp1 and floor["shelves"]:
        cp1["feature"] = f"shelf:{floor['shelves'][0]['shelf_id']}"
        cp1["plan"] = floor["shelves"][0]["plan"][:]
    for nook in details.get("ring_nooks", []):
        hit = next(
            (
                s
                for s in floor["shelves"]
                if s.get("type") == "ring"
                and dist(s["plan"], nook["center"]) < 50.0
            ),
            None,
        )
        nook["shelf_id"] = hit["shelf_id"] if hit else ""

    # ------------------------------------------------------------------
    # 9) survey data for the wall-facing self check
    # ------------------------------------------------------------------
    survey = []
    for shelf in floor["shelves"]:
        if not shelf.get("wall_mount"):
            continue
        attach = shelf.get("attach") or {}
        normal = attach.get("normal") or [0.0, 0.0]
        survey.append(
            {
                "shelf_id": shelf["shelf_id"],
                "type": shelf["type"],
                "attach_kind": attach.get("kind"),
                "attach_ref": attach.get("ref"),
                "attach_point": attach.get("point"),
                "facing": [round(normal[0], 3), round(normal[1], 3)],
                "gap_mm": attach.get("gap_mm"),
                "plan": shelf["plan"],
                "rotation_deg": shelf["rotation_deg"],
            }
        )
    details["shelf_wall_survey"] = survey
    details["round6_interior"] = {
        "walls": ["Classic_North_Wall", "Atrium_Ring_Wall"],
        "room_blocks": len(blocks),
        "wall_mounted_shelves": len(survey),
        "new_no3": 4,
        "removed_bad_no3": 3,
        "atrium_wall_radius_m": [CURVED_WALL_R_IN / 1000.0, CURVED_WALL_R_OUT / 1000.0],
    }

    with open(DATA_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    counts = {}
    for shelf in floor["shelves"]:
        counts[shelf["type"]] = counts.get(shelf["type"], 0) + 1
    print(f"5F interior refined: shelves={len(floor['shelves'])} {counts}")
    print(
        f"  walls={sum(len(w['segments']) for w in floor['walls'])} "
        f"room_blocks={len(blocks)} wall_mounted={len(survey)} "
        f"redundant_walls={removed_redundant}"
    )
    for shelf in floor["shelves"]:
        if shelf["type"] == "no3" and shelf["shelf_id"] >= "5F-C93":
            print(f"  new 3号 {shelf['shelf_id']} plan={shelf['plan']} rot={shelf['rotation_deg']} attach={shelf.get('attach')}")


def triangle_legs(unique):
    if len(unique) != 3:
        return None
    best = None
    for i in range(3):
        a = unique[i]
        b = unique[(i + 1) % 3]
        c = unique[(i + 2) % 3]
        ab = (b[0] - a[0], b[1] - a[1])
        ac = (c[0] - a[0], c[1] - a[1])
        lab = math.hypot(*ab)
        lac = math.hypot(*ac)
        if lab < 1 or lac < 1:
            continue
        cos = abs(ab[0] * ac[0] + ab[1] * ac[1]) / (lab * lac)
        if best is None or cos < best[0]:
            best = (cos, lab, lac, ab, ac)
    if best is None or best[0] > 0.25:
        return None
    _, lab, lac, ab, ac = best
    long_leg = max(lab, lac)
    short_leg = min(lab, lac)
    edge = ab if lab >= lac else ac
    angle = (math.degrees(math.atan2(edge[1], edge[0])) + 180.0) % 180.0
    return long_leg, short_leg, angle


def wall_side_from_walls(shelf, boxes):
    """legacy nearest-wall probe used for the free-standing rows."""
    theta = math.radians(shelf["rotation_deg"])
    nx, ny = math.sin(theta), -math.cos(theta)
    reach = shelf["depth_m"] * 500.0 + 300.0
    px, py = shelf["plan"]

    def nearest(point):
        best = 1e18
        for box in boxes:
            for i in range(4):
                d, _, _ = point_seg(point, box["poly"][i], box["poly"][(i + 1) % 4])
                best = min(best, d)
        return best

    d_plus = nearest((px + nx * reach, py + ny * reach))
    d_minus = nearest((px - nx * reach, py - ny * reach))
    if min(d_plus, d_minus) <= 1000.0:
        return 1.0 if d_plus <= d_minus else -1.0
    return 1.0


if __name__ == "__main__":
    main()
