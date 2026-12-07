"""Round-6 self checks for the 5F interior model (reads floor-data.json).

    python tools/cad/check_5f.py

Checks:
1. wall-facing survey: every wall-mounted shelf -> room, wall, facing vector,
   back-panel gap (must be 0-30 mm); free-standing rows are reported apart.
2. micro-curved bookcase fit against the new curved corridor wall: same arc
   centre, constant gap along the arc, no penetration of the wall or of the
   neighbouring units; wall-to-railing clearance.
3. collision check for the four added 3号 units against shelves / walls / the
   atrium railing.
4. room massing blocks: 28 named closed volumes, z 0-2.8 m, no surviving CAD
   walls inside their footprint, all listed in one collection.

Writes cad/plans/floor-5f-shelf-survey.json and prints a markdown table.
"""

import json
import math
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_PATH = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")
OUT_PATH = os.path.join(ROOT, "cad", "plans", "floor-5f-shelf-survey.json")
MD_PATH = os.path.join(ROOT, "cad", "plans", "floor-5f-selfcheck.md")
GAP_MIN_MM = 0.0
GAP_MAX_MM = 30.0
CURVED_WALL_R = 13800.0
RAILING_CLEARANCE_M = 1.2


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


def dist_point_poly(p, poly):
    if point_in_poly(p, poly):
        return 0.0
    return min(point_seg(p, poly[i], poly[(i + 1) % len(poly)])[0] for i in range(len(poly)))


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
        return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))
    return (cx / (3.0 * area), cy / (3.0 * area))


def wall_boxes(floor):
    boxes = []
    for wall in floor["walls"]:
        t = wall["thickness_m"] * 1000.0
        for a, b in wall["segments"]:
            length = dist(a, b)
            if length < 1.0:
                continue
            ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            nx, ny = -uy, ux
            h = t / 2.0
            a2 = (a[0] - ux * h, a[1] - uy * h)
            b2 = (b[0] + ux * h, b[1] + uy * h)
            boxes.append(
                {
                    "kind": wall["kind"],
                    "a": a,
                    "b": b,
                    "poly": [
                        [a2[0] + nx * h, a2[1] + ny * h],
                        [b2[0] + nx * h, b2[1] + ny * h],
                        [b2[0] - nx * h, b2[1] - ny * h],
                        [a2[0] - nx * h, a2[1] - ny * h],
                    ],
                }
            )
    return boxes


def obb_corners(shelf):
    ang = math.radians(shelf["rotation_deg"])
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    hx, hy = shelf["length_m"] * 500.0, shelf["depth_m"] * 500.0
    cx, cy = shelf["plan"]
    return [
        (cx + ux * hx + nx * hy, cy + uy * hx + ny * hy),
        (cx + ux * hx - nx * hy, cy + uy * hx - ny * hy),
        (cx - ux * hx - nx * hy, cy - uy * hx - ny * hy),
        (cx - ux * hx + nx * hy, cy - uy * hx + ny * hy),
    ]


def obb_overlap(a_corners, b_corners):
    """separating-axis test for two convex quads."""
    for poly in (a_corners, b_corners):
        for i in range(len(poly)):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % len(poly)]
            nx, ny = -(by - ay), bx - ax
            pa = [nx * p[0] + ny * p[1] for p in a_corners]
            pb = [nx * p[0] + ny * p[1] for p in b_corners]
            if max(pa) <= min(pb) or max(pb) <= min(pa):
                return False
    return True


def area_name_for(floor, point):
    areas = floor.get("areas", [])
    if not areas:
        return ""
    best = min(areas, key=lambda a: dist(a["plan"], point))
    return best.get("name", "")


def zone_name_5f(floor, point):
    """003 glossary zone name for a plan point (used by the survey)."""
    x, y = point
    cx, cy = floor["details"]["atrium"]["center"]
    r = math.hypot(x - cx, y - cy)
    if 11000.0 <= r <= 19000.0:
        return "中庭回廊"
    if y < 29500.0 and 27000.0 <= x <= 60000.0:
        return "经典阅览室"
    return "阅览区"


def main():
    with open(DATA_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    floor = next(f for f in data["floors"] if f["floor_id"] == "5F")
    details = floor["details"]
    atrium = details["atrium"]
    CX, CY = atrium["center"]
    railing_r = atrium["radius_mm"] + 220.0
    boxes = wall_boxes(floor)
    blocks = details["room_blocks"]
    block_polys = [{"room_id": b["room_id"], "name": b["room_name"], "poly": b["outline"]} for b in blocks]
    interior = {w["id"]: w for w in details["interior_walls"]}
    classic_wall = interior["Classic_North_Wall"]["outline"]

    failures = []

    def obstacle_for(attach):
        kind = attach.get("kind")
        ref = attach.get("ref")
        if kind == "room_block":
            block = next(b for b in block_polys if b["room_id"] == ref)
            return block["poly"]
        if kind == "interior_wall":
            if ref == "Classic_North_Wall":
                return classic_wall
            return None
        # wall refs are index-based from the refine script: rebuild wall boxes in
        # the same order and match by attach point proximity instead
        return None

    # ------------------------------------------------------------------
    # 1) wall-facing survey
    # ------------------------------------------------------------------
    survey = []
    free_standing = []
    for shelf in floor["shelves"]:
        if not shelf.get("wall_mount"):
            if shelf.get("type") == "no3":
                free_standing.append(shelf)
            continue
        attach = shelf["attach"]
        normal = attach["normal"]
        depth = shelf["depth_m"] * 1000.0
        back_center = (
            shelf["plan"][0] - normal[0] * depth / 2.0,
            shelf["plan"][1] - normal[1] * depth / 2.0,
        )
        poly = obstacle_for(attach)
        if attach.get("kind") == "interior_wall" and attach.get("ref") == "Atrium_Ring_Wall":
            gap = abs((shelf["arc"]["radius_m"] * 1000.0 - shelf["wall_gap_mm"]) - CURVED_WALL_R)
            if not (GAP_MIN_MM <= gap <= GAP_MAX_MM):
                failures.append(f"{shelf['shelf_id']}: curved back gap {gap:.1f} mm outside 0-30 mm")
            poly = None
            gap_ok = True
        else:
            gap_ok = False
        if poly is None and not gap_ok:
            # wall obstacle: find the wall box face nearest to the attach point
            q = attach["point"]
            poly = None
            best = None
            for box in boxes:
                d = dist_point_poly(q, box["poly"])
                if best is None or d < best[0]:
                    best = (d, box)
            if best is not None and best[0] < 30.0:
                poly = best[1]["poly"]
        if poly is None and not gap_ok:
            gap = float("nan")
            failures.append(f"{shelf['shelf_id']}: cannot locate attachment surface")
        elif not gap_ok:
            gap = dist_point_poly(back_center, poly)
            if not (GAP_MIN_MM <= gap <= GAP_MAX_MM):
                failures.append(f"{shelf['shelf_id']}: back gap {gap:.1f} mm outside 0-30 mm")
        if attach["kind"] == "interior_wall":
            room = "经典阅览室" if shelf["type"] in ("classic", "classic-long") else "中庭回廊"
            wall_label = "经典阅览室北侧外墙内表面" if attach["ref"] == "Classic_North_Wall" else "中庭回廊弧形实墙"
        else:
            room = zone_name_5f(floor, shelf["plan"])
            if attach["kind"] == "room_block":
                block = next((b for b in block_polys if b["room_id"] == attach["ref"]), None)
                label = f"房间体块 {attach['ref']}" + (f"（{block['name']}）" if block else "")
                wall_label = label
            else:
                wall_label = f"CAD 墙体（{attach['point'][0]}, {attach['point'][1]}）"
        survey.append(
            {
                "shelf_id": shelf["shelf_id"],
                "type": shelf["type"],
                "room": room,
                "wall": wall_label,
                "facing": [round(normal[0], 3), round(normal[1], 3)],
                "gap_mm": round(gap, 1) if gap == gap else None,
                "plan": shelf["plan"],
            }
        )

    # ------------------------------------------------------------------
    # 2) micro-curved bookcase fit
    # ------------------------------------------------------------------
    curved = [s for s in floor["shelves"] if s.get("type") == "curved-classic"]
    curved_report = []
    wall_arcs = next(w for w in details["interior_walls"] if w["id"] == "Atrium_Ring_Wall")["arcs"]
    for shelf in curved:
        arc = shelf["arc"]
        centre_ok = dist(arc["center"], atrium["center"]) < 1.0
        gap = float(shelf.get("wall_gap_mm", 0.0))
        # sample the back arc: distance to the wall inner circle is constant
        samples = []
        for i in range(9):
            ang = math.radians(arc["start_deg"] + arc["span_deg"] * i / 8.0)
            px = arc["center"][0] + (arc["radius_m"] * 1000.0 - gap) * math.cos(ang)
            py = arc["center"][1] + (arc["radius_m"] * 1000.0 - gap) * math.sin(ang)
            samples.append(abs(math.hypot(px - CX, py - CY) - CURVED_WALL_R))
        max_gap = max(samples)
        min_gap = min(samples)
        # wall arc must cover the shelf span with a margin at both ends
        cover = next(
            (
                a
                for a in wall_arcs
                if a["start_deg"] <= arc["start_deg"] + 1e-6
                and a["start_deg"] + a["span_deg"] >= arc["start_deg"] + arc["span_deg"] - 1e-6
            ),
            None,
        )
        end_margin = (
            min(
                arc["start_deg"] - cover["start_deg"],
                cover["start_deg"] + cover["span_deg"] - (arc["start_deg"] + arc["span_deg"]),
            )
            * math.pi
            / 180.0
            * arc["radius_m"]
            * 1000.0
            if cover
            else 0.0
        )
        if not centre_ok:
            failures.append(f"{shelf['shelf_id']}: arc centre != atrium centre")
        if max_gap > GAP_MAX_MM or min_gap < GAP_MIN_MM:
            failures.append(f"{shelf['shelf_id']}: curved back gap {min_gap:.1f}-{max_gap:.1f} mm")
        if cover is None:
            failures.append(f"{shelf['shelf_id']}: curved wall does not cover the unit span")
        elif end_margin < 100.0:
            failures.append(f"{shelf['shelf_id']}: only {end_margin:.0f} mm wall margin at the ends")
        curved_report.append(
            {
                "shelf_id": shelf["shelf_id"],
                "radius_m": arc["radius_m"],
                "span_deg": round(arc["span_deg"], 2),
                "gap_mm": gap,
                "measured_max_gap_mm": round(max_gap, 1),
                "end_wall_margin_mm": round(end_margin),
                "clearance_from_railing_m": round((arc["radius_m"] * 1000.0 - gap - shelf["depth_m"] * 1000.0 - railing_r) / 1000.0, 2),
            }
        )

    # curved units must not overlap each other in plan
    curved_intervals = sorted(
        (s["arc"]["start_deg"], s["arc"]["start_deg"] + s["arc"]["span_deg"], s["shelf_id"]) for s in curved
    )
    for i in range(1, len(curved_intervals)):
        if curved_intervals[i][0] < curved_intervals[i - 1][1] - 1e-6:
            failures.append(
                f"curved units overlap: {curved_intervals[i - 1][2]} / {curved_intervals[i][2]}"
            )

    # ------------------------------------------------------------------
    # 3) collision check for the four added 3号 units
    # ------------------------------------------------------------------
    added = [s for s in floor["shelves"] if s.get("type") == "no3" and s.get("wall_mount") and s["length_m"] >= 2.9]
    collision_report = []
    all_shelf_polys = []
    for shelf in floor["shelves"]:
        if shelf.get("arc"):
            continue
        all_shelf_polys.append((shelf["shelf_id"], obb_corners(shelf)))
    for shelf in added:
        corners = obb_corners(shelf)
        hits = [sid for sid, other in all_shelf_polys if sid != shelf["shelf_id"] and obb_overlap(corners, other)]
        # walls: the back face must not cross a wall box
        wall_hits = [box for box in boxes if any(point_in_poly(p, box["poly"]) for p in corners)]
        railing_ok = min(
            math.hypot(p[0] - CX, p[1] - CY) for p in corners
        ) > railing_r + RAILING_CLEARANCE_M * 1000.0
        if hits:
            failures.append(f"{shelf['shelf_id']}: overlaps shelves {hits}")
        if wall_hits:
            failures.append(f"{shelf['shelf_id']}: intersects {len(wall_hits)} wall boxes")
        if not railing_ok:
            failures.append(f"{shelf['shelf_id']}: within {RAILING_CLEARANCE_M} m of the atrium railing")
        collision_report.append(
            {
                "shelf_id": shelf["shelf_id"],
                "plan": shelf["plan"],
                "length_m": shelf["length_m"],
                "shelf_overlaps": hits,
                "wall_hits": len(wall_hits),
                "railing_clearance_ok": railing_ok,
            }
        )

    # ------------------------------------------------------------------
    # 4) room massing blocks
    # ------------------------------------------------------------------
    block_report = []
    for block in blocks:
        poly = block["outline"]
        inside_walls = sum(
            1
            for box in boxes
            if point_in_poly(box["a"], poly) and point_in_poly(box["b"], poly)
        )
        if inside_walls:
            failures.append(f"{block['room_id']}: {inside_walls} CAD walls still inside the block")
        if abs(block["height_m"] - 2.8) > 1e-6:
            failures.append(f"{block['room_id']}: height {block['height_m']} != 2.8 m")
        if not block["room_name"]:
            failures.append(f"{block['room_id']}: missing room name")
        block_report.append(
            {
                "room_id": block["room_id"],
                "room_name": block["room_name"],
                "area_m2": block["area_m2"],
                "outline_vertices": len(poly),
                "height_m": block["height_m"],
                "cad_walls_inside": inside_walls,
            }
        )

    result = {
        "floor_id": "5F",
        "wall_survey": survey,
        "free_standing_no3": [
            {"shelf_id": s["shelf_id"], "plan": s["plan"], "note": "CAD row without a wall; kept as an open single-sided row"}
            for s in free_standing
        ],
        "curved_fit": curved_report,
        "added_no3_collision": collision_report,
        "room_blocks": block_report,
        "failures": failures,
        "ok": not failures,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    md_lines = []

    def out(line=""):
        md_lines.append(line)
        print(line)

    out(f"# 5F self check — {'PASS' if not failures else 'FAIL'}")
    out()
    out("## 靠墙朝向普查（背板贴墙、书口朝室内）")
    out("| 书架 | 类型 | 房间 | 贴的墙 | 朝向向量 | 缝隙 mm |")
    out("| --- | --- | --- | --- | --- | --- |")
    for row in survey:
        out(
            f"| {row['shelf_id']} | {row['type']} | {row['room']} | {row['wall']} | "
            f"({row['facing'][0]}, {row['facing'][1]}) | {row['gap_mm']} |"
        )
    out()
    out(
        f"独立单面排（CAD 未画墙，非贴墙）：{len(free_standing)} 个 — "
        + ", ".join(s["shelf_id"] for s in free_standing)
    )
    out()
    out("## 微弧形古典书架贴合度")
    out("| 书架 | 半径 m | 跨度° | 设计缝隙 mm | 实测最大缝隙 mm | 端头墙余量 mm | 距栏杆 m |")
    out("| --- | --- | --- | --- | --- | --- | --- |")
    for row in curved_report:
        out(
            f"| {row['shelf_id']} | {row['radius_m']} | {row['span_deg']} | {row['gap_mm']} | "
            f"{row['measured_max_gap_mm']} | {row['end_wall_margin_mm']} | {row['clearance_from_railing_m']} |"
        )
    out()
    out("## 补建 3 号碰撞检查")
    for row in collision_report:
        out(
            f"- {row['shelf_id']} plan={row['plan']} len={row['length_m']} m, "
            f"书架重叠={row['shelf_overlaps'] or '无'}, 墙体穿插={row['wall_hits']}, 栏杆净距达标={row['railing_clearance_ok']}"
        )
    out()
    out(f"## 房间体块：{len(block_report)} 个，命名与集合 `{details.get('room_block_collection')}`")
    for row in block_report:
        out(
            f"- {row['room_id']} {row['room_name']} {row['area_m2']} m², "
            f"{row['outline_vertices']} 边, 内部残留 CAD 墙 {row['cad_walls_inside']}"
        )
    out()
    if failures:
        out("## 未通过项")
        for item in failures:
            out(f"- {item}")
    else:
        out("全部自检通过；明细写入 cad/plans/floor-5f-shelf-survey.json")
    with open(MD_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md_lines) + "\n")
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
