#!/usr/bin/env python3
"""Annotate the 2F hand-edit top render with radius rings and bearings.

Usage:
  python tools/cad/annotate_2f_top.py [--image ...] [--out ...]

The render must come from `render_model.py --view hand_top` (orthographic,
33 m across, north up, camera above the hall centre).  Coordinates assume the
model origin is the atrium centre and 1 m = px_per_m pixels.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path("cad/plans/model-2f-handedit-top-annotated.png")
IMAGE = Path("cad/plans/model-2f-handedit-top.png")
ORTHO_M = 33.0

RINGS = [
    (4.70, "", (255, 220, 120)),
    (6.75, "", (255, 220, 120)),
    (8.75, "", (255, 220, 120)),
    (10.50, "", (120, 210, 255)),
    (10.95, "", (255, 255, 255)),
    (13.52, "", (255, 150, 120)),
    (13.80, "", (255, 110, 90)),
    (14.20, "", (255, 110, 90)),
]

IMPORTED_SHELVES = [
    ("C99", 30.0),
    ("C100", 64.0),
    ("C93", 116.0),
    ("C94", 154.0),
    ("C95", 206.0),
    ("C96", 244.0),
    ("C97", 296.0),
    ("C98", 330.0),
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for path in (Path("C:/Windows/Fonts/msyhbd.ttc"), Path("C:/Windows/Fonts/msyh.ttc")):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default=str(IMAGE))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--size", type=int, default=1500)
    args = ap.parse_args()
    base = Image.open(args.image).convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = base.size
    cx, cy = w / 2.0, h / 2.0
    ppm = w / ORTHO_M

    def pt(r: float, bearing_deg: float) -> tuple[float, float]:
        a = math.radians(bearing_deg)
        return (cx + r * math.sin(a) * ppm, cy - r * math.cos(a) * ppm)

    # bearing spokes
    for bearing, label in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
        x1, y1 = pt(0.0, bearing)
        x2, y2 = pt(16.4, bearing)
        draw.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 90), width=2)
        tx, ty = pt(15.9, bearing)
        draw.text((tx, ty), label, font=font(26), fill=(255, 255, 255, 235), anchor="mm")
    for bearing in (45, 135, 225, 315):
        x1, y1 = pt(0.0, bearing)
        x2, y2 = pt(16.4, bearing)
        draw.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 45), width=1)

    # radius rings
    for radius, label, color in RINGS:
        box = [cx - radius * ppm, cy - radius * ppm, cx + radius * ppm, cy + radius * ppm]
        draw.ellipse(box, outline=(*color, 220), width=2)

    # removed wall shelves (dashed 10.45 m ring)
    for k in range(72):
        a0 = 5.0 * k
        a1 = a0 + 3.0
        x1, y1 = pt(10.45, a0)
        x2, y2 = pt(10.45, a1)
        draw.line([(x1, y1), (x2, y2)], fill=(255, 80, 80, 210), width=3)


    # imported 5F shelves + 4 fills
    for name, bearing in IMPORTED_SHELVES:
        lx, ly = pt(13.5, bearing)
        draw.text((lx, ly), f"{name}\n4列" if name != "C98" else "C98\n2列", font=font(14),
                  fill=(255, 170, 140, 245), anchor="mm", align="center")
    for name, bearing in (("NE", 45), ("SE", 135), ("SW", 225), ("NW", 315)):
        lx, ly = pt(13.94, bearing)
        draw.text((lx, ly - 16), f"补{name}", font=font(13), fill=(255, 120, 100, 245), anchor="mm")

    # legend
    legend = [
        ((255, 220, 120), "2F 四圈书架背板：R1 4.70 / R2 6.75 / R3 8.75"),
        ((120, 210, 255), "2F 20 拱券内圈柱廊：R10.50（保留）"),
        ((255, 255, 255), "原 2F 楼板边：R10.95"),
        ((255, 80, 80), "已删：8 组贴墙书架 R10.45 + 外墙鼓墙 R10.95"),
        ((255, 110, 90), "新增：5F 环墙 R13.80–14.20（8 段 + 4 补块）"),
        ((255, 150, 120), "新增：8 组 5F 弧形书架 背板 R13.75 / 中心 R13.52"),
    ]
    box_w, box_h = 640, 34 * len(legend) + 24
    draw.rectangle([20, 20, 20 + box_w, 20 + box_h], fill=(20, 22, 26, 190), outline=(255, 255, 255, 90))
    for i, (color, text) in enumerate(legend):
        y = 34 + i * 34
        draw.rectangle([34, y + 6, 58, y + 22], fill=(*color, 230))
        draw.text((70, y + 14), text, font=font(16), fill=(240, 240, 240, 240), anchor="lm")
    draw.text((24, h - 40), "2F 手改后俯视 · 北朝上 · 33 m 视野", font=font(18),
              fill=(255, 255, 255, 220), anchor="ls")

    Image.alpha_composite(base, overlay).convert("RGB").save(args.out)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
