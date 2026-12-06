"""Plan <-> annotated-screenshot mapping for the hand-annotated 5F plan.

The user returned a screenshot of `cad/plans/floor-5f-plan.png` (2008x2087 webp)
with blue-ink annotations. FFT cross-correlation (tools/cad/align_annotation.py)
gives: ann_px = plan_px * SCALE + (DX, DY) with plan_px from the 4200-wide
render. This module exposes the conversion plus crop helpers used to read the
handwriting, and a CLI that lists the blue-ink clusters with their plan-mm
positions and the nearest shelves.

Usage:
  python tools/cad/annotated_plan.py clusters
  python tools/cad/annotated_plan.py crop x0 y0 x1 y1 out.png [zoom]
"""

from __future__ import annotations

import json
import os
import sys
from collections import deque

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# The hand-annotated screenshot lives outside the repo (chat attachment). Point
# ANNOTATED_PLAN at it, e.g. ANNOTATED_PLAN=D:\tmp\floor-5f-annotated.webp
ANNOTATED = os.environ.get(
    "ANNOTATED_PLAN",
    os.path.join(
        os.path.expanduser("~"),
        r".dsh\attachments\v1\objects\c4\c4a5d990d74b054256c0a6e3e40fc4d53469aa2007a03b0aa2e0d6ae4c9c5297",
    ),
)
PLAN_PNG = os.path.join(ROOT, "cad", "plans", "floor-5f-plan.png")
FLOOR_DATA = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")

SCALE = 0.4768
DX, DY = 2, 0
RENDER_WIDTH = 4200
MARGIN = 2200
TITLE_BAND = 3200

_cache: dict = {}


def floor() -> dict:
    if "floor" not in _cache:
        data = json.load(open(FLOOR_DATA, encoding="utf-8"))
        _cache["floor"] = next(f for f in data["floors"] if f["floor_id"] == "5F")
    return _cache["floor"]


def view() -> tuple[float, float, float, float, float]:
    """(vx0, vy0, scale0) of the 4200-wide plan render."""
    if "view" not in _cache:
        x0, y0, x1, y1 = floor()["source"]["plan_bbox_mm"]
        vx0, vy0 = x0 - MARGIN, y0 - MARGIN - TITLE_BAND
        vx1 = x1 + MARGIN
        _cache["view"] = (vx0, vy0, RENDER_WIDTH / (vx1 - vx0))
    return _cache["view"]


def plan_to_ann(px: float, py: float) -> tuple[float, float]:
    vx0, vy0, s0 = view()
    return ((px - vx0) * s0) * SCALE + DX, ((py - vy0) * s0) * SCALE + DY


def ann_to_plan(ax: float, ay: float) -> tuple[float, float]:
    vx0, vy0, s0 = view()
    return (ax - DX) / SCALE / s0 + vx0, (ay - DY) / SCALE / s0 + vy0


def annotated() -> Image.Image:
    if "ann" not in _cache:
        _cache["ann"] = Image.open(ANNOTATED).convert("RGB")
    return _cache["ann"]


def blue_mask() -> np.ndarray:
    if "blue" not in _cache:
        a = np.array(annotated()).astype(np.int32)
        r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
        _cache["blue"] = (b - r > 40) & (b - g > 10) & (b > 90)
    return _cache["blue"]


def dilate(mask: np.ndarray, n: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(n):
        grown = out.copy()
        grown[1:, :] |= out[:-1, :]
        grown[:-1, :] |= out[1:, :]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def components(mask: np.ndarray, min_px: int):
    lab = np.zeros(mask.shape, np.int32)
    h, w = mask.shape
    comps = []
    cur = 0
    for y in range(h):
        xs = np.nonzero(mask[y] & (lab[y] == 0))[0]
        for x in xs:
            if lab[y, x]:
                continue
            cur += 1
            q = deque([(y, x)])
            lab[y, x] = cur
            xs_l, ys_l, n = [], [], 0
            while q:
                cy, cx = q.popleft()
                n += 1
                xs_l.append(cx)
                ys_l.append(cy)
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not lab[ny, nx]:
                        lab[ny, nx] = cur
                        q.append((ny, nx))
            if n >= min_px:
                comps.append(
                    dict(
                        px=n,
                        bbox=[min(xs_l), min(ys_l), max(xs_l), max(ys_l)],
                        center=[round(sum(xs_l) / n, 1), round(sum(ys_l) / n, 1)],
                    )
                )
    return comps


def clusters(min_px: int = 120):
    if "comps" not in _cache:
        m = dilate(blue_mask(), 3)
        raw = components(m, min_px)
        for c in raw:
            x0, y0, x1, y1 = c["bbox"]
            c["plan_bbox"] = [
                round(v, 0) for v in (*ann_to_plan(x0, y0), *ann_to_plan(x1, y1))
            ]
            cx, cy = c["center"]
            c["plan_center"] = [round(v, 0) for v in ann_to_plan(cx, cy)]
            c["nearest"] = nearest_shelves(c["plan_center"], k=3)
        raw.sort(key=lambda c: c["plan_center"][1])
        _cache["comps"] = raw
    return _cache["comps"]


def nearest_shelves(point, k: int = 3):
    out = []
    for s in floor()["shelves"]:
        dx = s["plan"][0] - point[0]
        dy = s["plan"][1] - point[1]
        out.append((round((dx * dx + dy * dy) ** 0.5), s["shelf_id"]))
    out.sort()
    return [dict(shelf_id=i, distance_mm=d) for d, i in out[:k]]


def crop_plan_box(x0, y0, x1, y1, out_path, zoom=2.0, label=None):
    ax0, ay0 = plan_to_ann(x0, y0)
    ax1, ay1 = plan_to_ann(x1, y1)
    pad = 4
    box = (int(ax0) - pad, int(ay0) - pad, int(ax1) + pad, int(ay1) + pad)
    box = (max(0, box[0]), max(0, box[1]), min(annotated().width, box[2]), min(annotated().height, box[3]))
    img = annotated().crop(box)
    img = img.resize((int(img.width * zoom), int(img.height * zoom)), Image.LANCZOS)
    if label:
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 20)
        except OSError:
            font = None
        d.rectangle([0, 0, img.width - 1, img.height - 1], outline="#cc0000", width=2)
        d.text((6, 4), label, fill="#cc0000", font=font)
    img.save(out_path)
    print(f"saved {out_path} {img.size} from ann box {box}")
    return img


def overlay_crop(x0, y0, x1, y1, out_path, zoom=2.0, shelves=True, label=None, rows_path=None):
    """Crop the annotated plan and overlay derived shelf outlines + IDs in red."""
    ax0, ay0 = plan_to_ann(x0, y0)
    ax1, ay1 = plan_to_ann(x1, y1)
    pad = 3
    box = (int(ax0) - pad, int(ay0) - pad, int(ax1) + pad, int(ay1) + pad)
    box = (max(0, box[0]), max(0, box[1]), min(annotated().width, box[2]), min(annotated().height, box[3]))
    img = annotated().crop(box).resize(
        (int((box[2] - box[0]) * zoom), int((box[3] - box[1]) * zoom)), Image.LANCZOS
    )
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", max(12, int(11 * zoom)))
    for s in floor()["shelves"] if shelves else []:
        length = s["length_m"] * 1000
        depth = s["depth_m"] * 1000
        vertical = s["rotation_deg"] % 180 != 0
        w, h = (depth, length) if vertical else (length, depth)
        cx, cy = s["plan"]
        p0 = plan_to_ann(cx - w / 2, cy - h / 2)
        p1 = plan_to_ann(cx + w / 2, cy + h / 2)
        q0 = ((p0[0] - box[0]) * zoom, (p0[1] - box[1]) * zoom)
        q1 = ((p1[0] - box[0]) * zoom, (p1[1] - box[1]) * zoom)
        if q1[0] < -40 or q1[1] < -40 or q0[0] > img.width + 40 or q0[1] > img.height + 40:
            continue
        d.rectangle([min(q0[0], q1[0]), min(q0[1], q1[1]), max(q0[0], q1[0]), max(q0[1], q1[1])],
                    outline="#e00000", width=2)
        d.text((min(q0[0], q1[0]), min(q0[1], q1[1]) - 14 * zoom / 2), s["shelf_id"], fill="#e00000", font=font)
    if rows_path:
        import math

        rows = json.load(open(rows_path, encoding="utf-8"))
        for i, r in enumerate(rows):
            ang = math.radians(r["ang"])
            ux, uy = math.cos(ang), math.sin(ang)
            half = 1500.0
            dep = 225.0
            corners = []
            for (a, b) in ((half, dep), (-half, dep), (-half, -dep), (half, -dep)):
                corners.append((r["cx"] + a * ux - b * uy, r["cy"] + a * uy + b * ux))
            pts = [plan_to_ann(px, py) for px, py in corners]
            pts = [((px - box[0]) * zoom, (py - box[1]) * zoom) for px, py in pts]
            d.line(pts + [pts[0]], fill="#e00000", width=2)
            d.text((pts[2][0], pts[2][1]), f"R{i:02d}", fill="#e00000", font=font)
    if label:
        d.rectangle([0, 0, img.width - 1, img.height - 1], outline="#0000cc", width=2)
        d.text((6, 4), label, fill="#0000cc", font=font)
    img.save(out_path)
    print(f"saved {out_path} {img.size} from ann box {box}")
    return img



REGIONS = [
    ("nw", 11000, 18000, 40000, 47000),
    ("ne", 40000, 18000, 70000, 47000),
    ("sw", 11000, 45000, 40000, 81000),
    ("se", 40000, 45000, 70000, 81000),
    ("centre", 29000, 37000, 56000, 64000),
    ("south", 26000, 66000, 61000, 81000),
]


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "clusters"
    out_dir = os.path.join(ROOT, "cad", "plans")
    if cmd == "clusters":
        for i, c in enumerate(clusters()):
            print(
                i,
                "px", c["px"],
                "plan_center", c["plan_center"],
                "plan_bbox", c["plan_bbox"],
                "near", ", ".join(f"{n['shelf_id']}({n['distance_mm']})" for n in c["nearest"]),
            )
    elif cmd == "crop":
        x0, y0, x1, y1 = (float(v) for v in sys.argv[2:6])
        out = sys.argv[6]
        zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 2.0
        crop_plan_box(x0, y0, x1, y1, out, zoom)
    elif cmd == "overlay":
        x0, y0, x1, y1 = (float(v) for v in sys.argv[2:6])
        out = sys.argv[6]
        zoom = float(sys.argv[7]) if len(sys.argv) > 7 else 2.0
        overlay_crop(x0, y0, x1, y1, out, zoom, label=os.path.basename(out))
    elif cmd == "regions":
        zoom = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
        for name, x0, y0, x1, y1 in REGIONS:
            overlay_crop(x0, y0, x1, y1, os.path.join(out_dir, f"anno-{name}.png"), zoom, label=name)
    else:
        raise SystemExit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
