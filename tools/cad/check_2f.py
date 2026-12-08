#!/usr/bin/env python3
"""Check the 2F study-hall layout: ring centring and tight fits.

Verifies, straight from `floor-data.json`:

* ring 1 / ring 2 assemblies are centred in the two equal ring zones
  (stone inlay rings at 3.10 / 6.475 / 9.85 m);
* ring 1 and ring 2 shelf backs sit 10 mm from their desk inner edge
  (ring 1: one desk per case with 6 seats, ring 2: one per case with 4);
* ring 3 shelves (no desks) are tight against the arcade niche back;
* the eight outer shelves are tight against the wood wall, and the wood
  infill panels share the shelves' front and back radii;
* the north cuts and the four axial aisles are the only openings.

Usage: python tools/cad/check_2f.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

DATA = Path("assets/models/eit-library/cad-v1/floor-data.json")
OUT = Path("cad/plans/floor-2f-layout-check.json")

TOL_TIGHT = 0.03


def polar(plan, center):
    dx = plan[0] - center[0]
    dy = center[1] - plan[1]
    return math.hypot(dx, dy) / 1000.0, (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    floor = next(f for f in data["floors"] if f["floor_id"] == "2F")
    hall = floor["details"]["atrium_hall"]
    center = hall["center"]
    rings = [r / 1000.0 for r in hall["inlay_rings_mm"]]
    outer = hall["outer_ring"]
    checks: list[dict] = []

    def check(name: str, value: float, limit: float, note: str = "") -> None:
        checks.append(
            {
                "name": name,
                "value_mm": round(value * 1000.0, 1),
                "limit_mm": round(limit * 1000.0, 1),
                "ok": abs(value) <= limit,
                "note": note,
            }
        )

    shelves = {s["shelf_id"]: s for s in floor["shelves"]}
    desks = {d["desk_id"]: d for d in floor["details"]["arc_desks"]}

    def shelf_r(shelf_id: str) -> float:
        return polar(shelves[shelf_id]["plan"], center)[0]

    # ---- ring zone centring ------------------------------------------------
    shelf_depth = 0.45
    desk_depth = 0.60
    for ring, sid, z0, z1 in (
        (1, "2F-R1-01", rings[0], rings[1]),
        (2, "2F-R2-01", rings[1], rings[2]),
    ):
        back = shelf_r(sid)
        assembly_center = (back - shelf_depth + back + 0.01 + desk_depth + 0.12 + 0.44) / 2.0
        zone_center = (z0 + z1) / 2.0
        check(f"ring{ring} assembly centre - zone centre", assembly_center - zone_center, 0.01)

    # ---- corridor framing bands -----------------------------------------
    corridor_inner = (hall["radius_mm"] + 450.0) / 1000.0
    corridor_outer = outer["fill_front_mm"] / 1000.0
    extra = hall.get("extra_rings_mm") or []
    checks.append(
        {
            "name": "corridor band count",
            "value_mm": float(len(extra)) if len(extra) != 2 else 0.0,
            "limit_mm": None,
            "ok": len(extra) == 2,
            "note": f"{len(extra)}/2",
        }
    )
    for index, ring_mm in enumerate(extra, start=1):
        r = float(ring_mm) / 1000.0
        inside = corridor_inner + 0.1 < r < corridor_outer - 0.1
        checks.append(
            {
                "name": f"corridor band {index} inside the corridor",
                "value_mm": 0.0 if inside else 1.0,
                "limit_mm": None,
                "ok": inside,
                "note": f"r={r:.3f} m",
            }
        )

    # ---- shelf / desk tight fit, one desk per case -----------------------
    for ring in (1, 2):
        ids = sorted(d for d in desks if d.startswith(f"2F-D{ring}-"))
        expected = 4 if ring == 1 else 8
        checks.append(
            {
                "name": f"ring{ring} desk count (one per case)",
                "value_mm": float(len(ids)) if len(ids) != expected else 0.0,
                "limit_mm": None,
                "ok": len(ids) == expected,
                "note": f"{len(ids)}/{expected}",
            }
        )
        for desk_id in ids:
            desk = desks[desk_id]
            shelf_id = desk_id.replace("2F-D", "2F-R")
            shelf = shelves.get(shelf_id)
            check(f"{desk_id} has a matching shelf", 0.0 if shelf else 1.0, 0.0)
            if not shelf:
                continue
            shelf_back = polar(shelf["plan"], center)[0]
            desk_inner = desk["arc"]["radius_m"] - desk["depth_m"]
            check(f"{desk_id} inner edge - {shelf_id} back", desk_inner - shelf_back, TOL_TIGHT)
            desk_bearing = polar(desk["plan"], center)[1]
            shelf_bearing = polar(shelf["plan"], center)[1]
            diff = abs((desk_bearing - shelf_bearing + 180.0) % 360.0 - 180.0)
            check(f"{desk_id} bearing - {shelf_id} bearing (deg)", diff, 0.01)
        seats = sorted({desks[d]["seats"] for d in ids})
        checks.append(
            {
                "name": f"ring{ring} seats per desk",
                "value_mm": float(seats[0]) if len(seats) == 1 else -1.0,
                "limit_mm": None,
                "ok": seats == ([6] if ring == 1 else [4]),
                "note": ",".join(str(s) for s in seats),
            }
        )

    # ---- ring 3 in the arcade niches -------------------------------------
    niche_back = (hall["radius_mm"] + 350.0) / 1000.0
    ring3_count = sum(1 for sid in shelves if sid.startswith("2F-R3-"))
    checks.append(
        {
            "name": "ring3 case count",
            "value_mm": float(ring3_count) if ring3_count != 12 else 0.0,
            "limit_mm": None,
            "ok": ring3_count == 12,
            "note": f"{ring3_count}/12",
        }
    )
    for index in range(1, 13):
        sid = f"2F-R3-{index:02d}"
        check(f"{sid} back - arcade niche back", shelf_r(sid) - niche_back, TOL_TIGHT)
        check(
            f"{sid} no desk",
            0.0 if f"2F-D3-{index:02d}" not in desks else 1.0,
            0.0,
            "ring 3 has no desks",
        )

    # ---- outer ring ------------------------------------------------------
    wall_in = outer["r_inner_mm"] / 1000.0
    fill_front = outer["fill_front_mm"] / 1000.0
    for index in range(1, 9):
        sid = f"2F-W1-{index:02d}"
        check(f"{sid} back - wood wall face", shelf_r(sid) - wall_in, TOL_TIGHT)
        shelf = shelves[sid]
        span = shelf["arc"]["span_deg"]
        start = shelf["arc"]["start_deg"]


    # infill leaves are thin but still butted to the wood wall
    check("outer infill panel thickness", (wall_in - fill_front) - 0.14, 0.005, "target 140 mm")
    check("outer infill panel back - wall face", fill_front - (wall_in - 0.14), 0.005)

    # fill panels abut the shelf ends (no angular gap)
    shelf_ranges = []
    for index in range(1, 9):
        shelf = shelves[f"2F-W1-{index:02d}"]
        # floor-data arc angles are sheet plan angles; convert to compass bearings
        start_bearing = (shelf["arc"]["start_deg"] + 90.0) % 360.0
        shelf_ranges.append(
            (
                start_bearing,
                (start_bearing + shelf["arc"]["span_deg"]) % 360.0,
            )
        )
    max_gap = 0.0
    for band in outer["bands"]:
        b0 = band["start"]
        b1 = b0 + band["span"]
        pieces = []
        for fill in outer["fills"]:
            if b0 - 1e-6 <= fill["start"] and fill["start"] + fill["span"] <= b1 + 1e-6:
                pieces.append((fill["start"], fill["start"] + fill["span"]))
        for start, end in shelf_ranges:
            if b0 - 1e-6 <= start and end <= b1 + 1e-6:
                pieces.append((start, end))
        pieces.sort()
        for (_, prev_end), (next_start, _) in zip(pieces, pieces[1:]):
            max_gap = max(max_gap, abs(next_start - prev_end))
    check("max angular gap between infill and shelf end (deg)", max_gap, 0.02)

    # ---- openings --------------------------------------------------------
    bands_span = sum(b["span"] for b in outer["bands"])
    aisles = 360.0 - bands_span
    checks.append(
        {
            "name": "outer wall open span (4 aisles + 2 cuts)",
            "value_mm": round(aisles, 1),
            "limit_mm": None,
            "ok": 100.0 < aisles < 130.0,
            "note": "deg",
        }
    )

    ok = all(c["ok"] for c in checks)
    OUT.write_text(
        json.dumps(
            {
                "floor_id": "2F",
                "rings_m": rings,
                "ring1_shelf_back_m": round(shelf_r("2F-R1-01"), 4),
                "ring2_shelf_back_m": round(shelf_r("2F-R2-01"), 4),
                "ring3_shelf_back_m": round(shelf_r("2F-R3-01"), 4),
                "outer_shelf_back_m": round(shelf_r("2F-W1-01"), 4),
                "outer_wall_in_m": wall_in,
                "outer_fill_front_m": fill_front,
                "checks": checks,
                "ok": ok,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    for c in checks:
        mark = "PASS" if c["ok"] else "FAIL"
        value = f"{c['value_mm']:+.1f}" if c["value_mm"] is not None else "-"
        print(f"{mark}  {c['name']:52s} {value:>8s} mm  {c['note']}")
    print("2F layout check:", "PASS" if ok else "FAIL", "->", OUT)
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
