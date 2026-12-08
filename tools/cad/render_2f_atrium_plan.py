#!/usr/bin/env python3
"""Draw the 2F atrium study-hall plan directly from `floor-data.json`.

Reflects the 2026-12-08 round-2 layout: expanded floor, three equal stone
rings, ring 1/2 assemblies centred in their zones, ring 3 under the arcade
arches, and the continuous 5F-style outer wood ring with two north cuts.

Usage: python tools/cad/render_2f_atrium_plan.py
Output: cad/plans/floor-2f-atrium.png
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DATA = Path("assets/models/eit-library/cad-v1/floor-data.json")
OUT = Path("cad/plans/floor-2f-atrium.png")

SCALE = 0.042  # pixels per millimetre
MARGIN = 120


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "msyhbd.ttc" if bold else "msyh.ttc"
    for path in (Path("C:/Windows/Fonts") / name, Path("C:/Windows/Fonts/simhei.ttf")):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    floor = next(f for f in data["floors"] if f["floor_id"] == "2F")
    hall = floor["details"]["atrium_hall"]
    outer = hall["outer_ring"]
    cx, cy = hall["center"]
    floor_r = hall["floor_radius_mm"]
    radius = hall["radius_mm"]
    wall_t = hall["wall_thickness_mm"]
    span = 2 * floor_r + 2600
    size = int(span * SCALE)
    img = Image.new("RGB", (size + 2 * MARGIN, size + 2 * MARGIN), (247, 245, 240))
    draw = ImageDraw.Draw(img)
    ox = MARGIN + size / 2

    def px(x: float, y: float) -> tuple[float, float]:
        return (ox + (x - cx) * SCALE, ox + (y - cy) * SCALE)

    def circle(r: float, fill=None, outline=None, width=1):
        x0, y0 = px(cx - r, cy - r)
        x1, y1 = px(cx + r, cy + r)
        draw.ellipse([x0, y0, x1, y1], fill=fill, outline=outline, width=width)

    def arc_band(r: float, depth: float, a0: float, a1: float, fill, outline, width=1):
        steps = max(6, int(abs(a1 - a0) / 4))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append(px(cx + r * math.cos(a), cy + r * math.sin(a)))
        for i in range(steps, -1, -1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append(px(cx + (r - depth) * math.cos(a), cy + (r - depth) * math.sin(a)))
        draw.polygon(pts, fill=fill, outline=outline, width=width)

    # floor + arcade
    circle(floor_r, fill=(252, 250, 245), outline=(170, 170, 170), width=2)
    circle(radius + wall_t / 2, fill=None, outline=(150, 150, 150), width=int(wall_t * SCALE))
    for k in range(hall["bays"]):
        bearing = hall["pier_start_bearing_deg"] + 360 / hall["bays"] * k
        a = math.radians(bearing - 90)
        px_, py_ = px(cx + (radius + wall_t / 2) * math.cos(a), cy + (radius + wall_t / 2) * math.sin(a))
        rr = hall["pier_width_mm"] / 2 * SCALE
        draw.ellipse([px_ - rr, py_ - rr, px_ + rr, py_ + rr], fill=(175, 175, 175))

    # stone rings: three equal zones plus the two corridor-framing bands
    for r in hall.get("inlay_rings_mm", []):
        circle(r, outline=(140, 128, 112), width=2)
    for r in hall.get("extra_rings_mm", []):
        circle(r, outline=(120, 104, 86), width=4)

    # outer ring: wood wall + infill panels + shelves
    wall_in = outer["r_inner_mm"]
    wall_out = outer["r_outer_mm"]
    fill_front = outer["fill_front_mm"]

    def band(r0, r1, start, end, fill, outline, width=1):
        steps = max(6, int(abs(end - start) * 20))
        pts = []
        for i in range(steps + 1):
            a = start + (end - start) * i / steps
            pts.append(px(cx + r1 * math.cos(a), cy + r1 * math.sin(a)))
        for i in range(steps, -1, -1):
            a = start + (end - start) * i / steps
            pts.append(px(cx + r0 * math.cos(a), cy + r0 * math.sin(a)))
        draw.polygon(pts, fill=fill, outline=outline, width=width)

    for b in outer["bands"]:
        a0 = math.radians(b["start"] - 90)
        a1 = math.radians(b["start"] - 90 + b["span"])
        band(wall_in, wall_out, a0, a1, (176, 140, 104), (110, 80, 50), 2)
    for f in outer["fills"]:
        a0 = math.radians(f["start"] - 90)
        a1 = math.radians(f["start"] - 90 + f["span"])
        band(fill_front, wall_in, a0, a1, (206, 170, 128), (120, 88, 54), 1)

    # curved desks and seats
    for desk in floor["details"]["arc_desks"]:
        arc = desk["arc"]
        arc_band(arc["radius_m"] * 1000, desk["depth_m"] * 1000,
                 arc["start_deg"], arc["start_deg"] + arc["span_deg"],
                 (250, 242, 226), (150, 110, 70), 2)
        arc_band(arc["radius_m"] * 1000 - desk["depth_m"] * 1000 + 300, 240,
                 arc["start_deg"], arc["start_deg"] + arc["span_deg"],
                 (196, 162, 122), (120, 84, 52), 1)
        for k in range(desk["seats"]):
            a = math.radians(arc["start_deg"] + arc["span_deg"] * (k + 0.5) / desk["seats"])
            sx, sy = px(cx + (arc["radius_m"] * 1000 + 400) * math.cos(a),
                        cy + (arc["radius_m"] * 1000 + 400) * math.sin(a))
            draw.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], fill=(120, 86, 60))

    # shelves
    colors = {
        "arc-low": ((246, 224, 196), (150, 96, 48)),
        "arc-wall": ((226, 196, 162), (110, 70, 36)),
    }
    label_font = font(11)
    for shelf in floor["shelves"]:
        arc = shelf["arc"]
        fill, outline = colors.get(shelf["type"], ((220, 210, 190), (120, 100, 70)))
        arc_band(arc["radius_m"] * 1000, shelf["depth_m"] * 1000,
                 arc["start_deg"], arc["start_deg"] + arc["span_deg"], fill, outline, 2)
        mid = math.radians(arc["start_deg"] + arc["span_deg"] / 2)
        lx, ly = px(cx + (arc["radius_m"] * 1000 - shelf["depth_m"] * 500) * math.cos(mid),
                    cy + (arc["radius_m"] * 1000 - shelf["depth_m"] * 500) * math.sin(mid))
        draw.text((lx, ly), shelf["shelf_id"].replace("2F-", ""), font=label_font,
                  fill=(70, 45, 25), anchor="mm")

    # podium + boat + display books
    platform = hall["platform"]
    circle(platform["lower_radius_mm"], fill=(214, 185, 148), outline=(120, 80, 45), width=3)
    circle(platform["upper_radius_mm"], fill=(198, 168, 130), outline=(105, 70, 40), width=2)
    boat = hall["boat"]
    rot = math.radians(boat["bearing_deg"] - 90)
    pts = []
    for i in range(40):
        a = 2 * math.pi * i / 40
        bx = boat["loa_mm"] / 2 * math.cos(a)
        by = boat["beam_mm"] / 2 * math.sin(a)
        pts.append(px(cx + bx * math.cos(rot) - by * math.sin(rot),
                      cy + bx * math.sin(rot) + by * math.cos(rot)))
    draw.polygon(pts, fill=(58, 42, 32), outline=(25, 18, 14), width=2)
    for k in range(hall["open_books"]["count"]):
        b = hall["open_books"]["bearing_start_deg"] + 360 / hall["open_books"]["count"] * k
        a = math.radians(b - 90)
        bx, by = px(cx + hall["open_books"]["radius_mm"] * math.cos(a),
                    cy + hall["open_books"]["radius_mm"] * math.sin(a))
        draw.regular_polygon((bx, by, 7), 4, rotation=-b, fill=(250, 244, 230),
                             outline=(130, 120, 100))

    # north arrow + scale bar
    nx, ny = MARGIN + 40, MARGIN + 40
    draw.line([(nx, ny + 62), (nx, ny)], fill=(20, 20, 20), width=4)
    draw.polygon([(nx - 10, ny + 16), (nx, ny - 6), (nx + 10, ny + 16)], fill=(20, 20, 20))
    draw.text((nx, ny + 70), "N", font=font(20, True), fill=(20, 20, 20), anchor="ma")
    sx, sy = MARGIN + 40, size + MARGIN - 40
    draw.line([(sx, sy), (sx + 10000 * SCALE, sy)], fill=(20, 20, 20), width=4)
    for tick in (sx, sx + 10000 * SCALE):
        draw.line([(tick, sy - 7), (tick, sy + 7)], fill=(20, 20, 20), width=3)
    draw.text((sx + 5000 * SCALE, sy - 22), "10 m", font=font(16), fill=(20, 20, 20), anchor="ma")

    # legend
    legend = [
        ((246, 224, 196), (150, 96, 48), "微弧形古典书架（第一/二圈 3 行）"),
        ((246, 224, 196), (150, 96, 48), "拱券下第三圈书架（2 行 2 列，无书桌）"),
        ((226, 196, 162), (110, 70, 36), "贴墙 5F 构造书架（6 层，北侧 2 列）"),
        ((250, 242, 226), (150, 110, 70), "微弧形古典书桌 + 座椅（一/二圈每架一张）"),
        ((206, 170, 128), (120, 88, 54), "补齐用弧形木板（12 处）"),
        ((176, 140, 104), (110, 80, 50), "连续木环墙（北侧两处切除）"),
        ((214, 185, 148), (120, 80, 45), "圆台 / 宁波帆船"),
    ]
    lx, ly = size + MARGIN - 430, MARGIN + 8
    draw.rectangle([lx - 14, ly - 10, lx + 420, ly + 24 * len(legend) + 14],
                   fill=(255, 255, 252), outline=(180, 180, 180))
    for fill, outline, text in legend:
        draw.rectangle([lx, ly + 4, lx + 26, ly + 20], fill=fill, outline=outline, width=2)
        draw.text((lx + 34, ly + 12), text, font=font(12), fill=(40, 40, 40), anchor="lm")
        ly += 24
    draw.text((MARGIN + 40, MARGIN + 150), "二层中庭研习大厅平面（2026-12-08 第二轮手改后）",
              font=font(18, True), fill=(30, 30, 30))
    shelf_total = len(floor["shelves"])
    desk_total = len(floor["details"]["arc_desks"])
    draw.text((MARGIN + 40, MARGIN + 178),
              f"地坪 R14.35 · 石环 3.10/6.475/9.85 等距 · 20 拱券 · 一/二圈每架带桌 "
              f"· {shelf_total} 个书架 · {desk_total} 张书桌",
              font=font(13), fill=(90, 90, 90))
    img.save(OUT)
    print("wrote", OUT, img.size)


if __name__ == "__main__":
    main()
