"""Map interior photos to library floor-plan positions.

The current session model cannot view image pixels, so this tool locates each
photo from the position hints you provide (grid cell, shelf ID, room name or
explicit plan mm) plus any EXIF GPS/compass data, then reports the nearest
shelf / room / vertical-transport feature and draws an annotated plan with a
camera marker and view cone per photo.

Inputs (all optional except the photos themselves):
  photos/<floor>/*.jpg|png|...      the photos, organised by floor
  photos/manifest.csv               position hints (see photos/manifest.template.csv)

Outputs:
  cad/plans/floor-<id>-photos.png   annotated plan (markers + view cones)
  photos/resolved.csv               per-photo resolved position + nearest features
  photos/resolved.json              same, machine readable, incl. EXIF summary

Usage (from the repository root, requires Pillow):
  python tools/cad/map_photos.py                 # scan photos/ + manifest.csv
  python tools/cad/map_photos.py --manifest photos/manifest.csv --width 3000
"""

import argparse
import csv
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_plan import ROOT, FONT_PATH, FONT_BOLD_PATH, grid_spec, cell_center, render  # noqa: E402

FLOORS = ["2F", "3F", "5F"]
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".heif"}
COMPASS = {"N": 0, "NNE": 22.5, "NE": 45, "ENE": 67.5, "E": 90, "ESE": 112.5,
           "SE": 135, "SSE": 157.5, "S": 180, "SSW": 202.5, "SW": 225, "WSW": 247.5,
           "W": 270, "WNW": 292.5, "NW": 315, "NNW": 337.5}


def load_floors():
    with open(os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json"),
              encoding="utf-8") as fh:
        data = json.load(fh)
    return {f["floor_id"]: f for f in data["floors"]}


def _f(value):
    """Coerce an EXIF rational / tuple / IFDRational to float."""
    try:
        if isinstance(value, (tuple, list)):
            return [_f(v) for v in value]
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms(parts):
    if not parts or len(parts) < 3:
        return None
    d, m, s = (_f(p) for p in parts[:3])
    if d is None or m is None or s is None:
        return None
    return d + m / 60 + s / 3600


def scan_exif(path):
    """Return a small dict of useful EXIF fields, or {} when unreadable."""
    out = {"readable": True}
    try:
        im = Image.open(path)
        out["format"] = im.format
        out["size"] = list(im.size)
        ex = im.getexif()
    except Exception as exc:  # noqa: BLE001 - report any decode failure
        return {"readable": False, "error": str(exc)}
    if not ex:
        return out
    make, model = ex.get(0x010F), ex.get(0x0110)
    if make:
        out["make"] = str(make).strip()
    if model:
        out["model"] = str(model).strip()
    exif_ifd = ex.get_ifd(0x8769)
    dto = exif_ifd.get(0x9003) or ex.get(0x0132)
    if dto:
        out["datetime"] = str(dto)
    focal = exif_ifd.get(0x920A)
    if focal is not None:
        out["focal_mm"] = _f(focal)
    gps = ex.get_ifd(0x8825)
    if gps:
        lat, lon = _dms(gps.get(2)), _dms(gps.get(4))
        if lat is not None and gps.get(1) in ("S", "s"):
            lat = -lat
        if lon is not None and gps.get(3) in ("W", "w"):
            lon = -lon
        if lat is not None and lon is not None:
            out["gps"] = {"lat": round(lat, 7), "lon": round(lon, 7)}
        alt = _f(gps.get(6))
        if alt is not None:
            out["gps_alt_m"] = alt if gps.get(5) in (0, None) else -alt
        direction = _f(gps.get(17))
        if direction is not None:
            out["img_direction_deg"] = round(direction % 360, 1)
            out["img_direction_ref"] = gps.get(16)
    return out


def bearing_to_vec(deg):
    """Compass bearing (0=N,90=E) -> plan unit vector (+x east, +y south)."""
    r = math.radians(deg)
    return (math.sin(r), -math.cos(r))


def parse_facing(text):
    if not text:
        return None
    t = str(text).strip().upper()
    if t in COMPASS:
        return COMPASS[t]
    try:
        return float(t) % 360
    except ValueError:
        return None


def nearest(point, items, key="plan"):
    best, bd = None, float("inf")
    for it in items:
        p = it[key]
        d = math.hypot(p[0] - point[0], p[1] - point[1])
        if d < bd:
            bd, best = d, it
    return best, bd


def resolve_position(row, floor, spec):
    """Return (point_mm, source_label) using the strongest available hint."""
    if row.get("x_mm") and row.get("y_mm"):
        try:
            return (float(row["x_mm"]), float(row["y_mm"])), "explicit_mm"
        except ValueError:
            pass
    sid = (row.get("shelf_id") or "").strip()
    if sid:
        sh = next((s for s in floor["shelves"] if s["shelf_id"] == sid), None)
        if sh:
            return tuple(sh["plan"]), f"shelf:{sid}"
    cell = (row.get("cell") or "").strip()
    if cell:
        try:
            return cell_center(spec, cell), f"cell:{cell.upper()}"
        except (ValueError, IndexError):
            pass
    room = (row.get("room") or "").strip()
    if room:
        area = next((a for a in floor["areas"] if a["name"] == room), None)
        if area:
            return tuple(area["plan"]), f"room:{room}"
        best, bd = nearest_area_by_name(room, floor["areas"])
        if best:
            return tuple(best["plan"]), f"room~:{best['name']}"
    return None, "unlocated"


def nearest_area_by_name(name, areas):
    # exact substring match fallback
    for a in areas:
        if name in a["name"] or a["name"] in name:
            return a, 0
    return None, float("inf")


def find_photos(photos_dir):
    found = []
    for floor in FLOORS:
        d = os.path.join(photos_dir, floor)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if os.path.splitext(name)[1].lower() in PHOTO_EXTS:
                found.append({"filename": name, "floor": floor,
                              "path": os.path.join(d, name)})
    return found


def read_manifest(path):
    rows = {}
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            fn = (row.get("filename") or "").strip()
            if fn:
                rows[os.path.basename(fn)] = row
    return rows


def annotate(floor_id, floor, resolved, width, out_dir):
    base = render(floor_id, width, out_dir)
    im = Image.open(base).convert("RGB")
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = floor["source"]["plan_bbox_mm"]
    margin, band = 2200, 3200
    vx0, vy0, vx1 = x0 - margin, y0 - margin - band, x1 + margin
    s = im.size[0] / (vx1 - vx0)
    T = lambda x, y: ((x - vx0) * s, (y - vy0) * s)  # noqa: E731
    font = ImageFont.truetype(FONT_PATH, max(11, int(360 * s)))
    for r in resolved:
        if r["floor"] != floor_id or not r.get("point"):
            continue
        px, py = T(*r["point"])
        ok = r["source"] != "unlocated"
        color = "#1d7a3c" if ok else "#c0392b"
        rad = max(6, int(450 * s))
        if r.get("facing_deg") is not None:
            vx, vy = bearing_to_vec(r["facing_deg"])
            cone = 6000 * s
            half = math.radians(30)
            ang = math.atan2(vy, vx)
            p1 = (px + cone * math.cos(ang - half), py + cone * math.sin(ang - half))
            p2 = (px + cone * math.cos(ang + half), py + cone * math.sin(ang + half))
            d.polygon([(px, py), p1, p2], outline=color)
            d.line([(px, py), (px + vx * cone, py + vy * cone)], fill=color, width=max(1, int(80 * s)))
        d.ellipse([px - rad, py - rad, px + rad, py + rad], fill=color, outline="#ffffff",
                  width=max(1, int(60 * s)))
        label = os.path.splitext(r["filename"])[0]
        d.text((px + rad + 4, py - rad), label, font=font, fill=color)
    out_path = os.path.join(out_dir, f"floor-{floor_id.lower()}-photos.png")
    im.save(out_path, optimize=True)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", default=os.path.join(ROOT, "photos"))
    ap.add_argument("--manifest", default=os.path.join(ROOT, "photos", "manifest.csv"))
    ap.add_argument("--width", type=int, default=3000)
    ap.add_argument("--out", default=os.path.join(ROOT, "cad", "plans"))
    args = ap.parse_args()

    floors = load_floors()
    specs = {fid: grid_spec(f) for fid, f in floors.items()}
    photos = find_photos(args.photos)
    manifest = read_manifest(args.manifest)
    if not photos:
        print(f"no photos found under {args.photos}/<floor>/ ; create the folders and drop images in.")
        return

    resolved = []
    for ph in photos:
        row = manifest.get(ph["filename"], {})
        floor_id = (row.get("floor") or ph["floor"]).strip().upper()
        floor = floors.get(floor_id)
        exif = scan_exif(ph["path"])
        point, source = (None, "unlocated")
        if floor:
            point, source = resolve_position(row, floor, specs[floor_id])
        facing = parse_facing(row.get("facing"))
        if facing is None and exif.get("img_direction_deg") is not None:
            facing = exif["img_direction_deg"]
        entry = {"filename": ph["filename"], "floor": floor_id, "path": ph["path"],
                 "point": list(point) if point else None, "source": source,
                 "facing_deg": facing, "exif": exif, "notes": row.get("notes", "")}
        if floor and point:
            sh, shd = nearest(point, floor["shelves"])
            ar, ard = nearest(point, floor["areas"])
            cn, cnd = nearest(point, floor["connectors"])
            entry["nearest_shelf"] = {"id": sh["shelf_id"], "dist_m": round(shd / 1000, 2)} if sh else None
            entry["nearest_room"] = {"name": ar["name"], "dist_m": round(ard / 1000, 2)} if ar else None
            entry["nearest_connector"] = {"id": cn["connector_id"], "dist_m": round(cnd / 1000, 2)} if cn else None
        resolved.append(entry)

    os.makedirs(args.photos, exist_ok=True)
    with open(os.path.join(args.photos, "resolved.json"), "w", encoding="utf-8") as fh:
        json.dump(resolved, fh, ensure_ascii=False, indent=2)
    cols = ["filename", "floor", "source", "x_mm", "y_mm", "facing_deg",
            "nearest_shelf", "shelf_dist_m", "nearest_room", "room_dist_m",
            "nearest_connector", "connector_dist_m", "gps", "img_direction_deg", "datetime", "notes"]
    with open(os.path.join(args.photos, "resolved.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in resolved:
            p = r["point"] or [None, None]
            ns, nr, nc = r.get("nearest_shelf"), r.get("nearest_room"), r.get("nearest_connector")
            gps = r["exif"].get("gps")
            w.writerow([r["filename"], r["floor"], r["source"],
                        round(p[0]) if p[0] is not None else "", round(p[1]) if p[1] is not None else "",
                        r["facing_deg"],
                        ns["id"] if ns else "", ns["dist_m"] if ns else "",
                        nr["name"] if nr else "", nr["dist_m"] if nr else "",
                        nc["id"] if nc else "", nc["dist_m"] if nc else "",
                        f"{gps['lat']},{gps['lon']}" if gps else "",
                        r["exif"].get("img_direction_deg", ""), r["exif"].get("datetime", ""), r["notes"]])

    located = sum(1 for r in resolved if r["point"])
    withgps = sum(1 for r in resolved if r["exif"].get("gps"))
    withdir = sum(1 for r in resolved if r["exif"].get("img_direction_deg") is not None)
    unreadable = [r["filename"] for r in resolved if not r["exif"].get("readable")]
    for fid in FLOORS:
        if any(r["floor"] == fid for r in resolved):
            out = annotate(fid, floors[fid], resolved, args.width, args.out)
            print("annotated", out)
    print(f"photos={len(resolved)} located={located} exif_gps={withgps} exif_compass={withdir}")
    if unreadable:
        print("unreadable (convert HEIC/etc. to JPG/PNG):", ", ".join(unreadable))
    print("wrote photos/resolved.csv and photos/resolved.json")
    for r in resolved:
        ns = r.get("nearest_shelf")
        nr = r.get("nearest_room")
        tag = f"{ns['id']}@{ns['dist_m']}m" if ns else (f"{nr['name']}@{nr['dist_m']}m" if nr else "?")
        print(f"  {r['floor']} {r['filename']}: {r['source']} -> {tag}")


if __name__ == "__main__":
    main()
