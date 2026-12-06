"""Infer photo positions along a declared shooting route on a floor plan.

The session model cannot view photos, so this tool does not inspect pixels. It
uses ONLY: (a) the declared route (inner ring then outer ring, both CCW from the
east elevator lobby), (b) time-ordered filenames, (c) optional GPS cluster
changes as phase boundaries. Photos are distributed along the route geometry by
order, and each one is labelled with the nearest room/shelf.

Everything it writes is explicitly PROVISIONAL; pass --anchors to pin specific
photo numbers to plan points and interpolate the rest exactly.

Usage (from the repository root):
  python tools/cad/route_map.py --floor 5F --inner-count 22
  python tools/cad/route_map.py --floor 5F --inner-count 22 \
      --anchors "1=60700,45300;7=42666,21000;23=67550,49500"
"""

import argparse
import csv
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_plan import ROOT, FONT_PATH, FONT_BOLD_PATH, render  # noqa: E402


def load_floor(floor_id):
    path = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return next((f for f in data["floors"] if f["floor_id"] == floor_id), None)


def load_photos(photos_dir, floor_id):
    path = os.path.join(ROOT, "photos", "resolved.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rows = json.load(fh)
        rows = [r for r in rows if r.get("floor") == floor_id]
    else:
        rows = []
        d = os.path.join(photos_dir, floor_id)
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if os.path.splitext(name)[1].lower() in (".jpg", ".jpeg", ".png"):
                rows.append({"filename": name})
    rows.sort(key=lambda r: r["filename"])
    return rows


def circle_path(center, radius, start_deg, steps, ccw=True):
    """Visual CCW = decreasing angle in plan coords (plan +y points south)."""
    sign = -1.0 if ccw else 1.0
    pts = []
    for i in range(steps + 1):
        a = math.radians(start_deg) + sign * 2 * math.pi * i / steps
        pts.append((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)))
    return pts


def polyline_path(vertices, steps, closed=True):
    pts = vertices + ([vertices[0]] if closed else [])
    segs = []
    total = 0.0
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        d = math.hypot(x1 - x0, y1 - y0)
        segs.append((total, d, x0, y0, x1, y1))
        total += d
    out = []
    for k in range(steps + 1):
        t = total * k / steps
        for start, d, x0, y0, x1, y1 in segs:
            if t <= start + d or (start, d) == segs[-1][:2]:
                f = 0.0 if d == 0 else (t - start) / d
                f = min(1.0, max(0.0, f))
                out.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
                break
    return out


def sample(points, f):
    if len(points) == 1:
        return points[0]
    x = f * (len(points) - 1)
    i = min(len(points) - 2, int(x))
    t = x - i
    (x0, y0), (x1, y1) = points[i], points[i + 1]
    return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)


def parse_anchors(text):
    anchors = {}
    if not text:
        return anchors
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        seq, xy = part.split("=")
        x, y = xy.split(",")
        anchors[int(seq)] = (float(x), float(y))
    return anchors


def nearest(items, point, key="plan"):
    best, bd = None, float("inf")
    for it in items:
        p = it[key]
        d = math.hypot(p[0] - point[0], p[1] - point[1])
        if d < bd:
            bd, best = d, it
    return best, bd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--floor", default="5F")
    ap.add_argument("--inner-count", type=int, default=22,
                    help="number of photos taken on the inner ring")
    ap.add_argument("--anchors", default="", help="seq=x_mm,y_mm;... pinned photos")
    ap.add_argument("--photos", default=os.path.join(ROOT, "photos"))
    ap.add_argument("--out", default=os.path.join(ROOT, "cad", "plans"))
    ap.add_argument("--width", type=int, default=3000)
    args = ap.parse_args()

    floor = load_floor(args.floor)
    if floor is None:
        raise SystemExit(f"floor {args.floor} not in floor-data.json")
    photos = load_photos(args.photos, args.floor)
    if not photos:
        raise SystemExit(f"no photos under photos/{args.floor}")
    n_inner = min(args.inner_count, len(photos))
    n_outer = len(photos) - n_inner

    atrium = floor.get("details", {}).get("atrium")
    center = atrium["center"] if atrium else [43200, 49500]
    r_inner = (atrium["radius_mm"] if atrium else 10500) + 1200
    # start at the east elevator lobby: angle from atrium centre
    lobby = next((c for c in floor["connectors"] if c["connector_id"].endswith("DT3")),
                 None)
    start_xy = lobby["plan"] if lobby else [center[0] + r_inner, center[1]]
    start_deg = math.degrees(math.atan2(start_xy[1] - center[1], start_xy[0] - center[0]))
    inner = circle_path(center, r_inner, start_deg, n_inner, ccw=True) if n_inner else []

    # outer ring: east shelves -> north reading room -> west shelves -> south reading area
    zones = {}
    for sid, xy in (("C03", (67550, 49500)), ("N", (42666, 21000)),
                    ("C02", (18850, 49500)), ("S", (42677, 74500))):
        zones[sid] = xy
    outer = polyline_path([zones["C03"], zones["N"], zones["C02"], zones["S"]],
                          n_outer, closed=True) if n_outer else []

    anchors = parse_anchors(args.anchors)
    # compass bearing 0 = north, 90 = east (plan +y points south)
    sectors = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]

    def sector_of(point):
        dx, dy = point[0] - center[0], point[1] - center[1]
        deg = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
        return sectors[int((deg + 22.5) // 45) % 8]

    # coarse GPS clusters (indoor fixes snap to a few positions); used only as
    # supporting evidence for phase boundaries, never as a precise position
    cluster_of = {}
    labels = "ABCDEFGH"
    fixed = []
    for i, ph in enumerate(photos, 1):
        exif = ph.get("exif") if isinstance(ph.get("exif"), dict) else {}
        gps = exif.get("gps")
        key = (round(gps["lat"], 4), round(gps["lon"], 4)) if gps else None
        if key not in fixed:
            fixed.append(key)
        cluster_of[i] = labels[fixed.index(key)] if key is not None else "-"

    rows = []
    for i, ph in enumerate(photos, 1):
        if i <= n_inner:
            phase, f = "内圈", (i - 1) / max(1, n_inner - 1)
            base = sample(inner, f) if inner else (center[0], center[1])
        else:
            phase, f = "外圈", (i - n_inner - 1) / max(1, n_outer - 1)
            base = sample(outer, f) if outer else (center[0], center[1])
        point = anchors.get(i, base)
        conn, cd = nearest(floor["connectors"], point)
        shelf, sd = nearest(floor["shelves"], point)
        rows.append({
            "seq": i,
            "filename": ph["filename"],
            "time": ph["filename"][13:19] if len(ph["filename"]) > 19 else "",
            "phase": phase,
            "sector": sector_of(point),
            "gps_cluster": cluster_of.get(i, "-"),
            "x_mm": round(point[0]),
            "y_mm": round(point[1]),
            "nearest_connector": conn["connector_id"] if conn else "",
            "connector_dist_m": round(cd / 1000, 2) if conn else "",
            "nearest_shelf": shelf["shelf_id"] if shelf else "",
            "shelf_dist_m": round(sd / 1000, 2) if shelf else "",
            "confidence": "锚点" if i in anchors else "低（仅按路线顺序推断）",
        })

    out_csv = os.path.join(args.photos, f"route-{args.floor.lower()}-provisional.csv")
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    base_png = render(args.floor, args.width, args.out)
    im = Image.open(base_png).convert("RGB")
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = floor["source"]["plan_bbox_mm"]
    m, band = 2200, 3200
    vx0, vy0, vx1 = x0 - m, y0 - m - band, x1 + m
    s = im.size[0] / (vx1 - vx0)
    T = lambda x, y: ((x - vx0) * s, (y - vy0) * s)
    wf = ImageFont.truetype(FONT_BOLD_PATH if os.path.exists(FONT_BOLD_PATH) else FONT_PATH,
                            max(11, int(360 * s)))
    pf = ImageFont.truetype(FONT_PATH, max(9, int(260 * s)))
    for path, color, label in ((inner, "#1d7a3c", "内圈 CCW"), (outer, "#b5651d", "外圈 CCW")):
        if not path:
            continue
        d.line([T(*p) for p in path], fill=color, width=max(2, int(110 * s)))
        px, py = T(*path[0])
        d.text((px + 6, py - 18), label, font=wf, fill=color, stroke_width=2, stroke_fill="#fff")
    for r in rows:
        px, py = T(r["x_mm"], r["y_mm"])
        col = "#c0392b" if r["phase"] == "内圈" else "#8e44ad"
        d.ellipse([px - 9, py - 9, px + 9, py + 9], fill=col, outline="#fff", width=2)
        d.text((px - 6, py - 7), str(r["seq"]), font=pf, fill="#fff")
    out_png = os.path.join(args.out, f"floor-{args.floor.lower()}-route.png")
    im.save(out_png, optimize=True)

    # human-reviewable summary grouped by phase + sector
    md = [f"# {args.floor} 照片位置（路线推断，待确认）", "",
          f"- 照片：{len(rows)} 张；内圈 {n_inner} 张、外圈 {n_outer} 张。",
          "- 依据：你声明的「内圈逆时针（东电梯厅起）→ 外圈逆时针」+ 拍摄时间顺序 + GPS 分段；"
          "工具不读画面像素，因此全部为**位置推断**，需你抽样核对。",
          "- 核对方式：直接回复「编号 = 实际区域」，例如 `1-4=东电梯厅, 9=西电梯厅, 23=东侧书架`，我会用锚点重新插值。", ""]
    for phase in ("内圈", "外圈"):
        md.append(f"## {phase}")
        md.append("")
        md.append("| # | 时间 | 方位 | GPS | 推测站位 | 最近竖向交通 | 最近书架 |")
        md.append("| --- | --- | --- | --- | --- | --- | --- |")
        for r in rows:
            if r["phase"] != phase:
                continue
            md.append(f"| {r['seq']} | {r['time']} | {r['sector']} | {r['gps_cluster']} | "
                      f"({r['x_mm']}, {r['y_mm']}) mm | {r['nearest_connector']} "
                      f"{r['connector_dist_m']} m | {r['nearest_shelf']} {r['shelf_dist_m']} m |")
        md.append("")
    out_md = os.path.join(args.photos, f"route-{args.floor.lower()}-review.md")
    with open(out_md, "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    print("wrote", out_csv)
    print("wrote", out_png)
    print("wrote", out_md)
    print(f"inner={n_inner} outer={n_outer} start_deg={start_deg:.1f}")
    for r in rows:
        print(f"  {r['seq']:2d} {r['time']} {r['phase']}-{r['sector']} "
              f"conn={r['nearest_connector']}({r['connector_dist_m']}m) "
              f"shelf={r['nearest_shelf']}({r['shelf_dist_m']}m)")


if __name__ == "__main__":
    main()
