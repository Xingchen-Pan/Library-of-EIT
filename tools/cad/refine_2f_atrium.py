#!/usr/bin/env python3
"""Rebuild the 2F entry of `floor-data.json` as the atrium study hall only.

Layout (2026-12-08, round 2 of the hand-edit pass):

* floor disc R = 14.35 m, three stone inlay rings equally spaced at
  R = 3.10 / 6.475 / 9.85 m;
* ring 1: four 6-bay arc cases + four arc desks (6 seats), shelf+desk+
  chairs centred in the first ring zone (3.10-6.475 m);
* ring 2: eight 4-bay arc cases in four pairs, each with its own arc desk
  (4 seats), centred in the second ring zone (6.475-9.85 m);
* ring 3: twelve 2-bay low cases with **no** desks, set inside twelve of the
  20 arcade niches (r_back = 10.85 m) under the arches;
* outermost ring: the 5F construction at R 13.79-14.20 m - eight arc
  bookcases (two northern ones only 2 bays), a continuous wood back wall
  with panels filling every gap, and the two red-marked north wall pieces
  cut out (north opening 337.4-23.7 deg).

Usage: python tools/cad/refine_2f_atrium.py [--check]
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

DATA = Path("assets/models/eit-library/cad-v1/floor-data.json")

CENTER = (43200.0, 49500.0)
ARCADE_RADIUS_MM = 10500.0
ARCADE_WALL_MM = 450.0
WALL_HEIGHT_M = 2.8
BAYS = 20
PIER_START_BEARING = 9.0
PIER_WIDTH_MM = 750.0

FLOOR_RADIUS_MM = 14350.0
INLAY_RINGS_MM = [3100.0, 6475.0, 9850.0]
# two extra bands framing the corridor, per the hall photographs:
# just outside the ring-3 cases and just inside the ring-4 wall cases
EXTRA_RINGS_MM = [11250.0, 12960.0]
EXTRA_RING_WIDTH_MM = 160.0
OUTER_WALL_IN_MM = 13790.0
OUTER_WALL_OUT_MM = 14200.0
OUTER_SHELF_R_BACK_MM = 13790.0
OUTER_SHELF_DEPTH_M = 0.45
OUTER_FILL_FRONT_MM = 13650.0  # thin panel (0.14 m) butted to the wall at 13.79

PLATFORM_LOWER_RADIUS_MM = 2400.0
PLATFORM_LOWER_HEIGHT_M = 0.95
PLATFORM_UPPER_RADIUS_MM = 1400.0
PLATFORM_UPPER_HEIGHT_M = 1.20

BOAT_LOA_MM = 3600.0
BOAT_BEARING_DEG = 45.0

BAY_WIDTH_M = 0.95

# ring-1 / ring-2 assembly: shelf 0.45 + 0.01 gap + desk 0.60 + 0.12 gap
# + chair 0.44 => 1.62 m; the shelf back sits 0.36 m inside the zone centre.
ASSEMBLY_SHELF_BACK_OFFSET_M = 0.36
DESK_DEPTH_M = 0.60
DESK_GAP_M = 0.01

RING1_R_BACK_M = (INLAY_RINGS_MM[0] + INLAY_RINGS_MM[1]) / 2e3 - ASSEMBLY_SHELF_BACK_OFFSET_M
RING2_R_BACK_M = (INLAY_RINGS_MM[1] + INLAY_RINGS_MM[2]) / 2e3 - ASSEMBLY_SHELF_BACK_OFFSET_M
RING3_R_BACK_M = (ARCADE_RADIUS_MM + 350.0) / 1000.0  # niche back face (niche depth 0.35)

# ring 3: 20 arch bays centred every 18 deg; shelved bays 3/4/5, 7/8/9,
# 13/14/15, 17/18/19 (bay 1 centred on due north)
RING3_BEARINGS = [36.0, 54.0, 72.0, 126.0, 144.0, 162.0, 216.0, 234.0, 252.0, 288.0, 306.0, 324.0]

OUTER_SHELVES = [
    # (bearing deg, bays)
    (30.36, 2),
    (64.00, 4),
    (116.00, 4),
    (154.00, 4),
    (206.00, 4),
    (244.00, 4),
    (296.00, 4),
    (329.64, 2),
]

# continuous outer bands after the two north cuts
OUTER_BANDS = [(23.70, 76.90), (103.50, 166.80), (193.20, 256.60), (283.20, 337.40)]
OUTER_SHELF_SPAN_PER_BAY_DEG = (1.05 / 13.79) * 180.0 / math.pi  # 4.36 deg


def bearing_point(bearing_deg: float, radius_mm: float) -> list[float]:
    a = math.radians(bearing_deg)
    return [CENTER[0] + radius_mm * math.sin(a), CENTER[1] - radius_mm * math.cos(a)]


def plan_angle(bearing_deg: float) -> float:
    return (bearing_deg - 90.0) % 360.0


def arc_shelf(
    shelf_id: str,
    bearing: float,
    back_radius_m: float,
    bays: int,
    tiers: int,
    depth_m: float,
    height_m: float,
    stype: str,
    type_name: str,
    section: str,
    length_override: float | None = None,
) -> dict:
    length = length_override if length_override is not None else bays * BAY_WIDTH_M
    span = math.degrees(length / back_radius_m)
    theta = plan_angle(bearing)
    start = (theta - span / 2.0) % 360.0
    plan = bearing_point(bearing, back_radius_m * 1000.0)
    return {
        "shelf_id": shelf_id,
        "type": stype,
        "type_name": type_name,
        "section": section,
        "plan": [round(plan[0], 1), round(plan[1], 1)],
        "rotation_deg": round(theta, 4),
        "length_m": round(length, 3),
        "depth_m": depth_m,
        "height_m": height_m,
        "bays": bays,
        "tiers": tiers,
        "double_sided": False,
        "columns": True,
        "arc": {
            "kind": "arc",
            "center": [CENTER[0], CENTER[1]],
            "radius_m": round(back_radius_m, 4),
            "start_deg": round(start, 4),
            "span_deg": round(span, 4),
            "facing": "inward",
        },
    }


def arc_desk(desk_id: str, bearing: float, outer_radius_m: float, length_m: float, seats: int) -> dict:
    span = math.degrees(length_m / outer_radius_m)
    theta = plan_angle(bearing)
    plan = bearing_point(bearing, outer_radius_m * 1000.0)
    return {
        "desk_id": desk_id,
        "kind": "arc-desk",
        "section": "中庭研习大厅 · 微弧形古典书桌",
        "plan": [round(plan[0], 1), round(plan[1], 1)],
        "rotation_deg": round(theta, 4),
        "length_m": round(length_m, 3),
        "depth_m": DESK_DEPTH_M,
        "seats": seats,
        "arc": {
            "kind": "arc",
            "center": [CENTER[0], CENTER[1]],
            "radius_m": round(outer_radius_m, 4),
            "start_deg": round((theta - span / 2.0) % 360.0, 4),
            "span_deg": round(span, 4),
        },
    }


def ring2_bearings() -> list[float]:
    """Eight 2nd-ring cases: four pairs straddling the diagonals."""
    span = math.degrees(3.80 / RING2_R_BACK_M)
    offset = span / 2.0 + 1.5
    bearings: list[float] = []
    for diagonal in (45.0, 135.0, 225.0, 315.0):
        bearings.extend((diagonal - offset, diagonal + offset))
    return bearings


def build_shelves() -> list[dict]:
    shelves: list[dict] = []

    # ring 1: four 6-bay cases on the diagonals
    for index, bearing in enumerate((45.0, 135.0, 225.0, 315.0), start=1):
        shelves.append(
            arc_shelf(
                f"2F-R1-{index:02d}",
                bearing,
                RING1_R_BACK_M,
                bays=6,
                tiers=3,
                depth_m=0.45,
                height_m=1.15,
                stype="arc-low",
                type_name="微弧形古典书架（3行6列）",
                section="中庭研习大厅 · 第一圈书架",
            )
        )

    # ring 2: eight 4-bay cases, one desk behind each
    for counter, bearing in enumerate(ring2_bearings(), start=1):
        shelves.append(
            arc_shelf(
                f"2F-R2-{counter:02d}",
                bearing,
                RING2_R_BACK_M,
                bays=4,
                tiers=3,
                depth_m=0.45,
                height_m=1.15,
                stype="arc-low",
                type_name="微弧形古典书架（3行4列）",
                section="中庭研习大厅 · 第二圈书架",
            )
        )

    # ring 3: twelve 2-bay cases inside the arcade niches, under the arches
    # (20 bays; shelved bays 3/4/5, 7/8/9, 13/14/15, 17/18/19 -> 18*k bearings)
    for counter, bearing in enumerate(RING3_BEARINGS, start=1):
        shelves.append(
            arc_shelf(
                f"2F-R3-{counter:02d}",
                bearing,
                RING3_R_BACK_M,
                bays=2,
                tiers=2,
                depth_m=0.40,
                height_m=0.95,
                stype="arc-low",
                type_name="微弧形古典书架（2行2列）",
                section="中庭研习大厅 · 第三圈书架（拱券下）",
            )
        )

    # outermost ring: eight 5F-style wall cases, two northern ones 2 bays
    counter = 1
    for bearing, bays in OUTER_SHELVES:
        narrow = bays == 2
        shelves.append(
            arc_shelf(
                f"2F-W1-{counter:02d}",
                bearing,
                OUTER_SHELF_R_BACK_MM / 1000.0,
                bays=bays,
                tiers=6,
                depth_m=OUTER_SHELF_DEPTH_M,
                height_m=2.70,
                stype="arc-wall",
                type_name="贴墙微弧形古典书架（6层2列）" if narrow else "贴墙微弧形古典书架（6层4列）",
                section="中庭研习大厅 · 贴墙书架",
                length_override=bays * 1.05,
            )
        )
        counter += 1
    return shelves


def build_desks() -> list[dict]:
    desks: list[dict] = []
    # ring 1: one long desk behind each of the four cases, six seats each
    for index, bearing in enumerate((45.0, 135.0, 225.0, 315.0), start=1):
        desks.append(
            arc_desk(f"2F-D1-{index:02d}", bearing, RING1_R_BACK_M + 0.61, length_m=5.6, seats=6)
        )
    # ring 2: one desk behind each of the eight cases, four seats each
    for index, bearing in enumerate(ring2_bearings(), start=1):
        desks.append(
            arc_desk(f"2F-D2-{index:02d}", bearing, RING2_R_BACK_M + 0.61, length_m=3.8, seats=4)
        )
    return desks


def outer_ring() -> dict:
    shelf_ranges = []
    for bearing, bays in OUTER_SHELVES:
        span = bays * OUTER_SHELF_SPAN_PER_BAY_DEG
        shelf_ranges.append(
            {"start": round((bearing - span / 2.0) % 360.0, 3), "span": round(span, 3)}
        )
    fills = []
    for band_start, band_end in OUTER_BANDS:
        cursor = band_start
        inside = sorted(
            (
                (r["start"] % 360.0, (r["start"] + r["span"]) % 360.0)
                for r in shelf_ranges
                if band_start <= (r["start"] % 360.0) and (r["start"] + r["span"]) <= band_end
            ),
            key=lambda item: item[0],
        )
        for start, end in inside:
            if start - cursor > 0.02:
                fills.append({"start": round(cursor, 3), "span": round(start - cursor, 3)})
            cursor = end
        if band_end - cursor > 0.02:
            fills.append({"start": round(cursor, 3), "span": round(band_end - cursor, 3)})
    return {
        "kind": "outer-ring",
        "r_inner_mm": OUTER_WALL_IN_MM,
        "r_outer_mm": OUTER_WALL_OUT_MM,
        "height_m": WALL_HEIGHT_M,
        "shelf_r_back_mm": OUTER_SHELF_R_BACK_MM,
        "shelf_height_m": 2.70,
        "fill_front_mm": OUTER_FILL_FRONT_MM,
        "bands": [{"start": a, "span": b - a} for a, b in OUTER_BANDS],
        "fills": fills,
        "shelf_ranges": shelf_ranges,
        "cuts": [
            {"note": "红笔切除：北侧环墙+书架背板", "start": 337.40, "span": 9.50},
            {"note": "红笔切除：北侧环墙+书架背板", "start": 13.20, "span": 10.50},
        ],
    }


def disc_outline(radius_mm: float, segments: int = 96) -> list[list[float]]:
    points = []
    for i in range(segments):
        a = 2.0 * math.pi * i / segments
        points.append(
            [
                round(CENTER[0] + radius_mm * math.cos(a), 2),
                round(CENTER[1] + radius_mm * math.sin(a), 2),
            ]
        )
    return points


def atrium_hall() -> dict:
    return {
        "kind": "atrium-hall",
        "center": [CENTER[0], CENTER[1]],
        "radius_mm": ARCADE_RADIUS_MM,
        "wall_thickness_mm": ARCADE_WALL_MM,
        "wall_height_m": WALL_HEIGHT_M,
        "bays": BAYS,
        "pier_start_bearing_deg": PIER_START_BEARING,
        "pier_width_mm": PIER_WIDTH_MM,
        "arch_spring_m": 1.00,
        "floor_radius_mm": FLOOR_RADIUS_MM,
        "inlay_rings_mm": INLAY_RINGS_MM,
        "extra_rings_mm": EXTRA_RINGS_MM,
        "extra_ring_width_mm": EXTRA_RING_WIDTH_MM,
        "platform": {
            "lower_radius_mm": PLATFORM_LOWER_RADIUS_MM,
            "lower_height_m": PLATFORM_LOWER_HEIGHT_M,
            "upper_radius_mm": PLATFORM_UPPER_RADIUS_MM,
            "upper_height_m": PLATFORM_UPPER_HEIGHT_M,
        },
        "boat": {
            "loa_mm": BOAT_LOA_MM,
            "beam_mm": 840.0,
            "depth_mm": 560.0,
            "bearing_deg": BOAT_BEARING_DEG,
            "deck_mast_fore_m": 2.30,
            "deck_mast_main_m": 3.50,
            "deck_mast_mizzen_m": 2.45,
        },
        "open_books": {"count": 8, "bearing_start_deg": 0.0, "radius_mm": 2050.0},
        "podium_sign": False,  # 2026-12-08: user removed the do-not-touch plaque
        # hand edit 2026-12-08 21:17: user removed the solid drum behind the
        # arcade (arches stay open through-holes) and the radial floor joints
        "show_arcade_backing": False,
        "show_floor_joints": False,
        "outer_ring": outer_ring(),
    }


def build() -> dict:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    floors = data["floors"]
    floor = next(f for f in floors if f["floor_id"] == "2F")

    shelves = build_shelves()
    desks = build_desks()
    by_id = {s["shelf_id"]: s for s in shelves}
    calibration = [
        {"id": "CP1", "feature": "shelf:2F-R1-01", "plan": by_id["2F-R1-01"]["plan"]},
        {"id": "CP2", "feature": "shelf:2F-R2-05", "plan": by_id["2F-R2-05"]["plan"]},
        {"id": "CP3", "feature": "shelf:2F-W1-07", "plan": by_id["2F-W1-07"]["plan"]},
    ]
    points = [c["plan"] for c in calibration]
    area_m2 = abs(
        (points[1][0] - points[0][0]) * (points[2][1] - points[0][1])
        - (points[1][1] - points[0][1]) * (points[2][0] - points[0][0])
    ) / 2.0 / 1e6
    if area_m2 < 1.0:
        raise SystemExit(f"calibration triangle too small: {area_m2:.3f} m2")

    floor.update(
        {
            "name": "二层中庭研习大厅",
            "plan": {"width_mm": 29900, "height_mm": 29900},
            "slab": {"outline": disc_outline(FLOOR_RADIUS_MM), "thickness_m": 0.2},
            "walls": [],
            "shelves": shelves,
            "entrances": [],
            "connectors": [],
            "areas": [
                {
                    "name": "中庭研习大厅",
                    "plan": [CENTER[0], CENTER[1]],
                    "area_m2": round(math.pi * (FLOOR_RADIUS_MM / 1000.0) ** 2, 1),
                }
            ],
            "doors": [],
            "details": {
                "atrium_hall": atrium_hall(),
                "arc_desks": desks,
                "furniture": {"tables": [], "chairs": []},
                "stairs": [],
                "show_doors": False,
                "show_dome": False,
                "show_plants": False,
            },
            "calibration": {
                "tolerance_m": 0.05,
                "method": (
                    "三个书架的成品 GLB 节点回算三维位置，与二维底图变换比较；"
                    "实馆现场复核待外部条件。"
                ),
                "points": calibration,
            },
        }
    )
    floor["source"] = dict(floor["source"])
    floor["source"]["atrium"] = (
        "2F 中庭按 2026-12-08 实馆照片与用户手绘标注重建："
        "R10.5 拱券柱廊、三道等距石环（3.10/6.475/9.85）、"
        "外圈 5F 构造环墙 R13.8–14.2 与 8 组弧形书架"
    )
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="report counts, do not write")
    args = parser.parse_args()
    data = build()
    floor = next(f for f in data["floors"] if f["floor_id"] == "2F")
    types: dict[str, int] = {}
    for shelf in floor["shelves"]:
        types[shelf["type"]] = types.get(shelf["type"], 0) + 1
    ring_counts = {
        prefix: sum(1 for s in floor["shelves"] if s["shelf_id"].startswith(prefix))
        for prefix in ("2F-R1-", "2F-R2-", "2F-R3-", "2F-W1-")
    }
    seat_total = {}
    for desk in floor["details"]["arc_desks"]:
        seat_total[desk["desk_id"][:5]] = seat_total.get(desk["desk_id"][:5], 0) + desk["seats"]
    print(
        f"2F shelves={len(floor['shelves'])} types={types} rings={ring_counts} "
        f"desks={len(floor['details']['arc_desks'])} seats={seat_total} "
        f"R1={RING1_R_BACK_M:.3f} R2={RING2_R_BACK_M:.3f} R3={RING3_R_BACK_M:.3f}"
    )
    print(
        "outer fills:",
        len(floor["details"]["atrium_hall"]["outer_ring"]["fills"]),
        "bands:",
        floor["details"]["atrium_hall"]["outer_ring"]["bands"],
    )
    if args.check:
        return
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {DATA}")


if __name__ == "__main__":
    main()
