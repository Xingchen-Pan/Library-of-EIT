"""Render the library CAD floor plans to high-resolution PNG images.

Reads the world-space probe files produced by extract_dwg.mjs plus the derived
floor-data.json (slab outline, shelf rows, atrium) and draws a curated set of
drawing layers: walls, partitions, doors/windows, stairs/elevators, furniture,
sanitary fixtures, room labels, the atrium void and the derived shelf rows.

Usage (from the repository root, requires Pillow):
  python tools/cad/render_plan.py                 # all three floors
  python tools/cad/render_plan.py --floor 3F --width 4200

Output: cad/plans/floor-<id>-plan.png
"""

import argparse
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONT_PATH = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD_PATH = r"C:\Windows\Fonts\msyhbd.ttc"

FLOOR_TITLES = {"2F": "二层平面图", "3F": "三层平面图", "5F": "五层平面图"}

# shelf type -> (fill, outline) used by the plan renderings; keyed by the
# `type` field of derived shelves (5F), with a neutral fallback for 2F/3F.
SHELF_COLORS = {
    "no1": ("#cfdff2", "#36608f"),
    "no2": ("#d4edde", "#2f7d55"),
    "no3": ("#f2dfc0", "#8a5a2b"),
    "classic": ("#e8d2bc", "#7b4a2d"),
    "classic-long": ("#f2e0c4", "#9a6a3a"),
    "curved-classic": ("#ead8c6", "#a05a3a"),
    "ring": ("#e2d8f0", "#6a4b8a"),
}
SHELF_SHORT = {
    "no1": "1号",
    "no2": "2号",
    "no3": "3号",
    "classic": "古典",
    "classic-long": "古典",
    "curved-classic": "弧形",
    "ring": "环形",
}

# layer suffix -> (color, stroke width in mm). None means skip.
LAYER_STYLE = {
    "A—墙体": ("#3d3d3d", 240),
    "A-外包": ("#7d8a90", 160),
    "I—隔墙—砖墙": ("#5a5a5a", 120),
    "I—隔墙—石膏板墙（到顶）": ("#5a5a5a", 100),
    "I—隔墙—石膏板墙（不到顶）": ("#9a9a9a", 100),
    "I—隔墙—玻璃（到顶）": ("#5f93a8", 60),
    "I—隔墙—玻璃（不到顶）": ("#9cc0cf", 60),
    "I—隔墙—活动隔断": ("#8a8a8a", 80),
    "I—平面—门": ("#2b7bd6", 45),
    "DOOR_FIRE": ("#c0504d", 60),
    "I—平面—防火卷帘": ("#c0504d", 80),
    "WINDOW": ("#8fb8d8", 50),
    "A—楼梯、电梯、栏杆": ("#2ca02c", 45),
    "建-电梯": ("#2ca02c", 45),
    "I—平面—踏步": ("#2ca02c", 40),
    "I—平面—栏杆": ("#2ca02c", 40),
    "I—平面—洁具1": ("#8c4b99", 40),
    "I—平面—洁具2": ("#8c4b99", 40),
    "I—平面—卫生间隔断（到顶）": ("#8c4b99", 50),
    "I—平面—卫生间隔断（不到顶）": ("#b58cc0", 50),
    "I—平面—移动家具": ("#a07850", 40),
    "I—平面—固定家具(到顶)": ("#a07850", 45),
    "I—平面—固定家具(不到顶)": ("#b89470", 45),
    "0": ("#b09878", 35),
}
SKIP_LAYER_KEYWORDS = (
    "灯具", "防火分区", "尺寸标注", "轴线", "图框", "Defpoints", "非设计区域",
    "填充", "S-EQ1", "S-AXIS", "DIM_SYMB", "PUB_TEXT", "文字索引", "平顶",
    "地坪", "装饰—", "装饰面层", "RFR-STEEL", "窗帘", "配景", "墙面材料",
    "消防设施", "看线", "设备管丼", "1、设备", "平面—文字", "房间名称", "门编号",
    "WINDOW_TEXT", "DOOR_FIRE_TEXT", "A—填充", "立面轮廓", "2_看线",
)
TEXT_LAYERS = ("I—平面—文字 @ 150", "A-房间名称-初步")
SKIP_TEXT = (
    r"^\d+人$", r"空调", r"新风", r"排烟", r"排风", r"强电", r"弱电", r"风机",
    r"集风", r"正压", r"回风", r"^水$", r"^电$", r"^1%$", r"挂钩", r"纸盒",
    r"皂液", r"烘手", r"饮水", r"置物", r"电源", r"按钮", r"喷淋", r"烟感",
    r"广播", r"监控", r"插座", r"开关", r"给排水", r"^\d+$", r"^[0-9.]+$",
)


def suffix(layer):
    return layer.split("$0$")[-1]


def layer_style(layer):
    s = suffix(layer)
    if s in LAYER_STYLE:
        return LAYER_STYLE[s]
    for kw in SKIP_LAYER_KEYWORDS:
        if kw in s:
            return None
    return None


def bulge_points(p1, p2, bulge, max_chord=250.0):
    if not bulge:
        return [p1, p2]
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return [p1, p2]
    theta = 4 * math.atan(bulge)
    ux, uy = dx / length, dy / length
    offset = length * (1 - bulge * bulge) / (4 * bulge)
    cx = (p1[0] + p2[0]) / 2 - uy * offset
    cy = (p1[1] + p2[1]) / 2 + ux * offset
    r = math.hypot(p1[0] - cx, p1[1] - cy)
    a0 = math.atan2(p1[1] - cy, p1[0] - cx)
    steps = max(2, min(96, int(abs(theta) * r / max_chord) + 1))
    pts = []
    for i in range(1, steps + 1):
        a = a0 + theta * i / steps
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def entity_polylines(e):
    """Yield lists of plan-coordinate points for each stroke of an entity."""
    t = e["type"]
    if t == "LINE":
        yield [(e["a"]["x"], e["a"]["y"]), (e["b"]["x"], e["b"]["y"])]
    elif t in ("LWPOLYLINE", "POLYLINE2D", "POLYLINE3D", "HATCH_POLY"):
        vs = [(v["x"], v["y"]) for v in e.get("verts", [])]
        bulges = e.get("bulges") or []
        pts = [vs[0]] if vs else []
        for i in range(len(vs) - 1):
            b = bulges[i] if i < len(bulges) else 0
            pts.extend(bulge_points(vs[i], vs[i + 1], b)[1:])
        if e.get("closed") and len(vs) > 2:
            b = bulges[len(vs) - 1] if len(vs) - 1 < len(bulges) else 0
            pts.extend(bulge_points(vs[-1], vs[0], b)[1:])
        if len(pts) > 1:
            yield pts
    elif t == "ARC":
        c, r = e["center"], e["radius"]
        a0, a1 = e["startAngle"], e["endAngle"]
        while a1 <= a0:
            a1 += 2 * math.pi
        steps = max(3, min(120, int((a1 - a0) * r / 250) + 1))
        yield [
            (c["x"] + r * math.cos(a0 + (a1 - a0) * i / steps),
             c["y"] + r * math.sin(a0 + (a1 - a0) * i / steps))
            for i in range(steps + 1)
        ]
    elif t == "CIRCLE":
        c, r = e["center"], e["radius"]
        steps = max(8, min(120, int(2 * math.pi * r / 400) + 1))
        yield [
            (c["x"] + r * math.cos(2 * math.pi * i / steps),
             c["y"] + r * math.sin(2 * math.pi * i / steps))
            for i in range(steps + 1)
        ]
    elif t == "ELLIPSE":
        c = e["center"]
        major = e.get("major") or {}
        mx, my = major.get("x", 0.0), major.get("y", 0.0)
        ml = math.hypot(mx, my)
        if ml < 1e-6:
            return
        ratio = e.get("radius", 0.5)
        minor = ratio if ratio <= 1.0 else ratio / ml
        px, py = -my / ml, mx / ml
        steps = 48
        yield [
            (c["x"] + mx * math.cos(2 * math.pi * i / steps) + px * ml * minor * math.sin(2 * math.pi * i / steps),
             c["y"] + my * math.cos(2 * math.pi * i / steps) + py * ml * minor * math.sin(2 * math.pi * i / steps))
            for i in range(steps + 1)
        ]
    elif t in ("SOLID", "TRACE"):
        pts = [(p["x"], p["y"]) for p in e.get("pts", []) if p]
        if len(pts) >= 3:
            yield pts + [pts[0]]


def grid_spec(floor, cols=8, rows=8):
    """Deterministic reference grid over the plan bbox: columns A.. left->right
    (east), rows 1.. top->bottom (south). Shared with map_photos.py."""
    x0, y0, x1, y1 = floor["source"]["plan_bbox_mm"]
    return {"x0": x0, "y0": y0, "cw": (x1 - x0) / cols, "ch": (y1 - y0) / rows,
            "cols": cols, "rows": rows}


def cell_center(spec, cell):
    """'D5' -> plan mm centre of that grid cell."""
    cell = cell.strip().upper()
    col = ord(cell[0]) - ord("A")
    row = int(cell[1:]) - 1
    return (spec["x0"] + (col + 0.5) * spec["cw"], spec["y0"] + (row + 0.5) * spec["ch"])


def render(floor_id, width, out_dir, grid=False):
    probe_path = os.path.join(ROOT, "cad", f"probe-{floor_id}.json")
    data_path = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")
    with open(probe_path, encoding="utf-8") as fh:
        probe = json.load(fh)
    with open(data_path, encoding="utf-8") as fh:
        floor_data = json.load(fh)
    floor = next(f for f in floor_data["floors"] if f["floor_id"] == floor_id)

    x0, y0, x1, y1 = floor["source"]["plan_bbox_mm"]
    margin = 2200
    title_band = 3200
    vx0, vy0 = x0 - margin, y0 - margin - title_band
    vx1, vy1 = x1 + margin, y1 + margin
    scale = width / (vx1 - vx0)
    height = int((vy1 - vy0) * scale)

    img = Image.new("RGB", (width, height), "#ffffff")
    d = ImageDraw.Draw(img)

    def T(x, y):
        return ((x - vx0) * scale, (y - vy0) * scale)

    def stroke(pts, color, mm):
        w = max(1, int(round(mm * scale)))
        d.line([T(p[0], p[1]) for p in pts], fill=color, width=w, joint="curve")

    def in_view(pts):
        return any(vx0 <= p[0] <= vx1 and vy0 <= p[1] <= vy1 for p in pts)

    # slab background
    outline = floor["slab"]["outline"]
    d.polygon([T(p[0], p[1]) for p in outline], fill="#fdfcf8", outline="#c8c8c8")

    # atrium void
    atrium = floor.get("details", {}).get("atrium")
    if atrium:
        cx, cy = atrium["center"]
        r = atrium["radius_mm"]
        d.ellipse([T(cx - r, cy - r), T(cx + r, cy + r)], fill="#eef3f6", outline="#7aa6b8",
                  width=max(2, int(120 * scale)))

    # drawing layers, light detail first then heavy structure on top
    order = {"0": 0, "I—平面—移动家具": 1, "I—平面—固定家具(到顶)": 1, "I—平面—固定家具(不到顶)": 1,
             "I—平面—洁具1": 2, "I—平面—洁具2": 2, "I—平面—卫生间隔断（到顶）": 2,
             "I—平面—卫生间隔断（不到顶）": 2, "A—楼梯、电梯、栏杆": 3, "建-电梯": 3,
             "I—平面—踏步": 3, "I—平面—栏杆": 3, "I—平面—门": 4, "DOOR_FIRE": 4,
             "I—平面—防火卷帘": 4, "WINDOW": 4, "I—隔墙—玻璃（到顶）": 5, "I—隔墙—玻璃（不到顶）": 5,
             "I—隔墙—活动隔断": 5, "I—隔墙—石膏板墙（到顶）": 6, "I—隔墙—石膏板墙（不到顶）": 6,
             "I—隔墙—砖墙": 6, "A-外包": 7, "A—墙体": 8}
    styled = []
    for e in probe["worldEntities"]:
        st = layer_style(e["layer"])
        if st is None:
            continue
        s = suffix(e["layer"])
        styled.append((order.get(s, 5), e, st))
    styled.sort(key=lambda item: item[0])
    for _, e, (color, mm) in styled:
        for pts in entity_polylines(e):
            if in_view(pts):
                stroke(pts, color, mm)

    # derived shelf rows tinted by catalogue type; IDs stay in the SVG/manifest
    shelf_font = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                                    max(12, int(360 * scale)))
    type_counts = {}
    type_order = []

    def draw_shelf_shape(shelf):
        shelf_type = shelf.get("type") or "generic"
        fill, line = SHELF_COLORS.get(shelf_type, ("#e8c9a0", "#8a5a2b"))
        length = shelf["length_m"] * 1000
        depth = shelf["depth_m"] * 1000
        cx, cy = shelf["plan"]
        arc = shelf.get("arc")
        if arc and arc.get("kind") == "arc":
            r = arc["radius_m"] * 1000
            acx, acy = arc["center"]
            a0 = arc["start_deg"]
            a1 = a0 + arc["span_deg"]
            steps = max(8, int(abs(arc["span_deg"]) / 3))
            outer = [
                T(
                    acx + (r + depth / 2) * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                    acy + (r + depth / 2) * math.sin(math.radians(a0 + (a1 - a0) * i / steps)),
                )
                for i in range(steps + 1)
            ]
            inner = [
                T(
                    acx + (r - depth / 2) * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
                    acy + (r - depth / 2) * math.sin(math.radians(a0 + (a1 - a0) * i / steps)),
                )
                for i in range(steps, -1, -1)
            ]
            d.polygon(outer + inner, fill=fill, outline=line)
            return fill, line, (cx, cy)
        if arc and arc.get("kind") == "ring":
            r = arc["radius_m"] * 1000
            steps = 72
            outer = [
                T(cx + (r + depth / 2) * math.cos(2 * math.pi * i / steps),
                  cy + (r + depth / 2) * math.sin(2 * math.pi * i / steps))
                for i in range(steps + 1)
            ]
            inner = [
                T(cx + (r - depth / 2) * math.cos(2 * math.pi * i / steps),
                  cy + (r - depth / 2) * math.sin(2 * math.pi * i / steps))
                for i in range(steps, -1, -1)
            ]
            d.polygon(outer + inner, fill=fill, outline=line)
            return fill, line, (cx, cy)
        ang = math.radians(shelf["rotation_deg"])
        ux, uy = math.cos(ang), math.sin(ang)
        nx, ny = -uy, ux
        corners = [
            (cx + ux * length / 2 + nx * depth / 2, cy + uy * length / 2 + ny * depth / 2),
            (cx + ux * length / 2 - nx * depth / 2, cy + uy * length / 2 - ny * depth / 2),
            (cx - ux * length / 2 - nx * depth / 2, cy - uy * length / 2 - ny * depth / 2),
            (cx - ux * length / 2 + nx * depth / 2, cy - uy * length / 2 + ny * depth / 2),
        ]
        d.polygon([T(px, py) for px, py in corners], fill=fill, outline=line)
        return fill, line, (cx - ux * (length / 2 + 320), cy - uy * (length / 2 + 320))

    for shelf in floor["shelves"]:
        shelf_type = shelf.get("type") or "generic"
        if shelf_type not in type_counts:
            type_counts[shelf_type] = {"name": shelf.get("type_name") or "书架", "count": 0}
            type_order.append(shelf_type)
        type_counts[shelf_type]["count"] += 1
        _, _, label_plan = draw_shelf_shape(shelf)
        text = SHELF_SHORT.get(shelf_type) or shelf["shelf_id"]
        tb = d.textbbox((0, 0), text, font=shelf_font)
        lx, ly = T(*label_plan)
        d.text((lx - (tb[2] - tb[0]) / 2, ly - (tb[3] - tb[1]) / 2 - tb[1]), text,
               font=shelf_font, fill="#3a2a1a",
               stroke_width=max(1, int(60 * scale)), stroke_fill="#fdfcf8")

    # legend: shelf catalogue types with counts (drawn in the title band below)
    legend_entries = []
    legend_icon = max(10, int(280 * scale))
    legend_gap = max(10, int(380 * scale))
    legend_font = ImageFont.truetype(FONT_PATH, max(11, int(430 * scale)))
    legend_bold = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                                     max(12, int(520 * scale)))

    # room labels (deduplicated across annotation scales)
    import re
    skip_res = [re.compile(p) for p in SKIP_TEXT]
    name_font = ImageFont.truetype(FONT_PATH, max(12, int(420 * scale)))
    area_font = ImageFont.truetype(FONT_PATH, max(10, int(320 * scale)))
    seen = set()
    labels = []
    for t in probe["texts"]:
        s = suffix(t["layer"])
        if s not in TEXT_LAYERS:
            continue
        text = (t.get("text") or "").strip()
        if not text or text.startswith("[object"):
            continue
        if not (vx0 <= t["x"] <= vx1 and vy0 <= t["y"] <= vy1):
            continue
        if any(r.search(text) for r in skip_res):
            continue
        key = (text, round(t["x"] / 150), round(t["y"] / 150))
        if key in seen:
            continue
        seen.add(key)
        labels.append((text, t["x"], t["y"]))
    for text, x, y in labels:
        is_area = "㎡" in text
        font = area_font if is_area else name_font
        color = "#777777" if is_area else "#1a1a1a"
        tb = d.textbbox((0, 0), text, font=font)
        tw = tb[2] - tb[0]
        px, py = T(x, y)
        d.text((px - tw / 2, py - (tb[3] - tb[1]) / 2 - tb[1]), text, font=font, fill=color)

    # atrium label
    if atrium:
        af = ImageFont.truetype(FONT_PATH, max(12, int(450 * scale)))
        text = "中庭上空"
        tb = d.textbbox((0, 0), text, font=af)
        px, py = T(atrium["center"][0], atrium["center"][1])
        d.text((px - (tb[2] - tb[0]) / 2, py - (tb[3] - tb[1]) / 2 - tb[1]), text, font=af, fill="#5b7f90")

    # reference grid overlay (columns A.. east, rows 1.. south)
    if grid:
        spec = grid_spec(floor)
        gx0, gy0 = spec["x0"], spec["y0"]
        gw, gh = spec["cw"] * spec["cols"], spec["ch"] * spec["rows"]
        glw = max(1, int(60 * scale))
        for i in range(spec["cols"] + 1):
            x = gx0 + i * spec["cw"]
            d.line([T(x, gy0), T(x, gy0 + gh)], fill="#d9822b", width=glw)
        for j in range(spec["rows"] + 1):
            y = gy0 + j * spec["ch"]
            d.line([T(gx0, y), T(gx0 + gw, y)], fill="#d9822b", width=glw)
        gf = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                                max(12, int(550 * scale)))
        for i in range(spec["cols"]):
            letter = chr(ord("A") + i)
            px, py = T(gx0 + (i + 0.5) * spec["cw"], gy0 - 700)
            tb = d.textbbox((0, 0), letter, font=gf)
            d.text((px - (tb[2] - tb[0]) / 2, py - (tb[3] - tb[1]) / 2 - tb[1]), letter, font=gf, fill="#b5651d")
        for j in range(spec["rows"]):
            num = str(j + 1)
            px, py = T(gx0 - 700, gy0 + (j + 0.5) * spec["ch"])
            tb = d.textbbox((0, 0), num, font=gf)
            d.text((px - (tb[2] - tb[0]) / 2, py - (tb[3] - tb[1]) / 2 - tb[1]), num, font=gf, fill="#b5651d")

    # title block
    title_font = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                                    max(16, int(900 * scale)))
    sub_font = ImageFont.truetype(FONT_PATH, max(11, int(420 * scale)))
    # clear the header band so long CAD lines do not run through the text
    band_bottom = int(T(vx0, y0 - margin)[1])
    d.rectangle([0, 0, width, band_bottom], fill="#ffffff")
    d.line([(0, band_bottom), (width, band_bottom)], fill="#dddddd", width=2)
    tx, ty = T(vx0 + 800, y0 - margin - title_band + 700)
    d.text((tx, ty), f"东方理工大学图书馆 · {FLOOR_TITLES[floor_id]}（{floor_id}）",
           font=title_font, fill="#111111")
    d.text((tx, ty + 1100 * scale),
           f"源图纸：{floor['source']['dwg']}　|　单位：mm　|　上北下南　|　由 CAD 图纸渲染，书架编号为导览清单 ID",
           font=sub_font, fill="#666666")
    # shelf type legend: swatch + name + count, right of the subtitle
    if type_counts:
        d.text((width * 0.455, ty + max(2, int(80 * scale))), "书架类型",
               font=legend_bold, fill="#111111")
        cursor_x = width * 0.535
        legend_y = ty + max(2, int(60 * scale))
        for key in type_order:
            fill, line = SHELF_COLORS.get(key, ("#e8c9a0", "#8a5a2b"))
            d.rectangle([cursor_x, legend_y, cursor_x + legend_icon, legend_y + legend_icon],
                        fill=fill, outline=line, width=max(1, int(25 * scale)))
            text = f"{type_counts[key]['name']}×{type_counts[key]['count']}"
            d.text((cursor_x + legend_icon + max(4, int(130 * scale)), legend_y - max(1, int(40 * scale))),
                   text, font=legend_font, fill="#222222")
            tb = d.textbbox((0, 0), text, font=legend_font)
            cursor_x += legend_icon + max(4, int(130 * scale)) + (tb[2] - tb[0]) + legend_gap

    # north arrow (top right)
    nx, ny = T(vx1 - 1800, y0 - margin - title_band + 1600)
    alen = 1400 * scale
    d.line([(nx, ny + alen), (nx, ny - alen)], fill="#111111", width=max(2, int(120 * scale)))
    d.polygon([(nx, ny - alen), (nx - 0.35 * alen, ny - 0.3 * alen), (nx + 0.35 * alen, ny - 0.3 * alen)],
              fill="#111111")
    nf = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                            max(12, int(500 * scale)))
    d.text((nx - 0.2 * alen, ny - alen - 700 * scale), "N", font=nf, fill="#111111")

    # scale bar (bottom left, 10 m)
    sx, sy = T(vx0 + 800, vy1 - 1200)
    bar = 10000 * scale
    bw = max(2, int(140 * scale))
    d.line([(sx, sy), (sx + bar, sy)], fill="#111111", width=bw)
    for xx in (sx, sx + bar / 2, sx + bar):
        d.line([(xx, sy - 350 * scale), (xx, sy + 350 * scale)], fill="#111111", width=bw)
    sf = ImageFont.truetype(FONT_PATH, max(11, int(420 * scale)))
    d.text((sx + bar / 2 - 500 * scale, sy + 500 * scale), "10 m", font=sf, fill="#111111")

    os.makedirs(out_dir, exist_ok=True)
    suffix_name = "grid" if grid else "plan"
    out_path = os.path.join(out_dir, f"floor-{floor_id.lower()}-{suffix_name}.png")
    img.save(out_path, optimize=True)
    print(f"saved {out_path} {img.size[0]}x{img.size[1]} entities={len(styled)} labels={len(labels)}")
    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--floor", choices=["2F", "3F", "5F"], default=None)
    parser.add_argument("--width", type=int, default=4200)
    parser.add_argument("--grid", action="store_true", help="overlay an A.. / 1.. reference grid")
    parser.add_argument("--out", default=os.path.join(ROOT, "cad", "plans"))
    args = parser.parse_args()
    floors = [args.floor] if args.floor else ["2F", "3F", "5F"]
    for f in floors:
        render(f, args.width, args.out, grid=args.grid)


if __name__ == "__main__":
    main()
