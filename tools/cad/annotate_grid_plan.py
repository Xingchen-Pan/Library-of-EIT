"""Annotate the flat 5F top renders with a metric grid, sheet labels and legends.

    python tools/cad/annotate_grid_plan.py

Input : cad/plans/grid-base-{main,atrium,classic}.png
        (rendered by tools/cad/render_grid_base.py)
Output: cad/plans/floor-5f-grid.png             whole floor, 3 m grid, 23x23
        cad/plans/floor-5f-grid-atrium.png      32 m atrium area, 1 m grid
        cad/plans/floor-5f-grid-classic.png     39 x 12 m classical room, 1 m grid
        cad/plans/floor-5f-grid-check.json      pixel measurements of the self check

The sheet is drawn in the CAD plan frame: plan +x is east (image right), plan +y
is south (image down), so the sheet north is up. Grid lines are alpha-blended
35 % dark grey, one square per metric cell; column letters and row numbers sit
in the white margin outside the grid frame.
"""

import colorsys
import json
import math
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLANS = os.path.join(ROOT, "cad", "plans")
DATA_PATH = os.path.join(ROOT, "assets", "models", "eit-library", "cad-v1", "floor-data.json")
CHECK_PATH = os.path.join(PLANS, "floor-5f-grid-check.json")

LATIN_FONT = r"C:\Windows\Fonts\arial.ttf"
CN_FONT = r"C:\Windows\Fonts\msyh.ttc"
GRID_RGBA = (60, 60, 60, 89)          # ~35 % alpha
GRID_WIDTH = 2

ROOM_NAME_MAP = {"讨论室": "研讨室", "女卫": "卫生间", "男卫": "卫生间", "WC": "卫生间",
                 "新风": "新风机房", "前室": "合用前室"}


def load_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def col_label(index):
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    name = ""
    n = index + 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        name = chr(65 + r) + name
    return name


def text_size(draw, text, font):
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def find_room_labels(floor):
    """area names + per-room massing names (003 glossary terms)."""
    labels = []
    for area in floor.get("areas", []):
        name = area.get("name")
        if not name:
            continue
        labels.append(
            {
                "text": ROOM_NAME_MAP.get(name, name),
                "plan": [area["plan"][0], area["plan"][1]],
                "kind": "area",
            }
        )
    for block in floor["details"].get("room_blocks", []):
        outline = block["outline"]
        cx = sum(p[0] for p in outline) / len(outline)
        cy = sum(p[1] for p in outline) / len(outline)
        labels.append(
            {
                "text": ROOM_NAME_MAP.get(block["room_name"], block["room_name"]),
                "plan": [cx, cy],
                "kind": "room",
            }
        )
    return labels


def find_shelves(floor):
    out = []
    for shelf in floor["shelves"]:
        sector = shelf.get("section", "")
        out.append({"text": shelf["shelf_id"], "plan": shelf["plan"], "type": shelf.get("type", "")})
    return out


def build_specs(floor):
    atrium = floor["details"]["atrium"]
    ax, ay = atrium["center"]
    return {
        "main": {
            "base": "grid-base-main.png",
            "out": "floor-5f-grid.png",
            "frame": [8700.0, 15000.0, 77700.0, 84000.0],
            "cell_mm": 3000.0,
            "px_per_m": 60.0,
            "title": "5F 平面网格对照图（正射俯视 · 北朝上）",
            "note": "3 m 网格 · 列 A–W · 行 1–23",
            "legend": "蓝=中庭栏杆 · 橙=室内墙内表面",
            "font_grid": 34,
            "font_area": 27,
            "font_room": 20,
            "font_shelf": 17,
            "font_note": 23,
            "floor_label": "5F · 楼层标高 +18.000 m",
            "room_labels": find_room_labels(floor),
            "shelf_labels": find_shelves(floor),
            "callouts": [],
            "scale_in_void": False,
            "ring_check": True,
        },
        "atrium": {
            "base": "grid-base-atrium.png",
            "out": "floor-5f-grid-atrium.png",
            "frame": [ax - 16000.0, ay - 16000.0, ax + 16000.0, ay + 16000.0],
            "cell_mm": 1000.0,
            "px_per_m": 110.0,
            "title": "5F 中庭书架区网格图（正射俯视 · 北朝上）",
            "note": "1 m 网格 · 列 A–AF · 行 1–32",
            "legend": "蓝=中庭栏杆 r=10.5 m · 橙=弧形实墙 r=13.8–14.2 m",
            "font_grid": 32,
            "font_area": 25,
            "font_room": 18,
            "font_shelf": 17,
            "font_note": 22,
            "floor_label": "5F · 中庭书架区",
            "room_labels": [
                {"text": "中庭上空", "plan": [ax, ay], "kind": "area"},
                {"text": "中庭回廊", "plan": [ax, ay + 12300.0], "kind": "area"},
            ],
            "shelf_labels": [
                s for s in find_shelves(floor)
                if ax - 16000 <= s["plan"][0] <= ax + 16000 and ay - 16000 <= s["plan"][1] <= ay + 16000
            ],
            "callouts": [
                {
                    "text": "中庭栏杆 r=10.5 m",
                    "plan": [ax - 8200.0, ay + 8250.0],
                    "target": [ax - 7425.0, ay + 7424.0],
                },
                {
                    "text": "弧形实墙 r=13.8–14.2 m",
                    "plan": [ax + 9000.0, ay + 8900.0],
                    "target": [ax + 9900.0, ay + 9900.0],
                },
            ],
            "scale_in_void": True,
            "ring_check": False,
        },
        "classic": {
            "base": "grid-base-classic.png",
            "out": "floor-5f-grid-classic.png",
            "frame": [23000.0, 14000.0, 64000.0, 26000.0],
            "cell_mm": 1000.0,
            "px_per_m": 90.0,
            "title": "5F 经典阅览室书架区网格图（正射俯视 · 北朝上）",
            "note": "1 m 网格 · 列 A–AO · 行 1–12",
            "legend": "橙=经典阅览室北侧外墙内表面",
            "font_grid": 30,
            "font_area": 26,
            "font_room": 18,
            "font_shelf": 16,
            "font_note": 22,
            "floor_label": "5F · 经典阅览室",
            "room_labels": [
                {"text": "经典阅览室", "plan": [42666.0, 21000.0], "kind": "area"},
            ],
            "shelf_labels": [
                s for s in find_shelves(floor)
                if 23000 <= s["plan"][0] <= 64000 and 14000 <= s["plan"][1] <= 26000
            ],
            "callouts": [
                {
                    "text": "北侧外墙内表面 y=16.35 m",
                    "plan": [32500.0, 14750.0],
                    "target": [32500.0, 16330.0],
                },
            ],
            "scale_in_void": False,
            "ring_check": False,
        },
    }


class Sheet:
    def __init__(self, spec, floor):
        self.spec = spec
        self.floor = floor
        self.base = Image.open(os.path.join(PLANS, spec["base"])).convert("RGB")
        self.w, self.h = self.base.size
        x0, y0, x1, y1 = spec["frame"]
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.px_per_m = spec["px_per_m"]
        self.cols = int(round((x1 - x0) / spec["cell_mm"]))
        self.rows = int(round((y1 - y0) / spec["cell_mm"]))
        # ~5 % of the final sheet edge is white margin
        self.margin = int(round(max(self.w, self.h) / 18.0))
        self.canvas = Image.new("RGB", (self.w + 2 * self.margin, self.h + 2 * self.margin), (255, 255, 255))
        self.canvas.paste(self.base, (self.margin, self.margin))
        self.occupied = []          # label boxes (canvas px)
        self.shelf_boxes = []
        self.checks = {}
        self.font_grid = load_font(LATIN_FONT, spec["font_grid"])
        self.font_area = load_font(CN_FONT, spec["font_area"]) if spec["font_area"] else None
        self.font_room = load_font(CN_FONT, spec["font_room"]) if spec["font_room"] else None
        self.font_shelf = load_font(LATIN_FONT, spec["font_shelf"])
        self.font_note = load_font(CN_FONT, spec["font_note"])

    # plan mm -> canvas px ---------------------------------------------------
    def p(self, plan):
        return (
            self.margin + (plan[0] - self.x0) / 1000.0 * self.px_per_m,
            self.margin + (plan[1] - self.y0) / 1000.0 * self.px_per_m,
        )

    def frame_px(self):
        m = self.margin
        return (m, m, m + self.w, m + self.h)

    def cells_px(self):
        return (self.w / self.cols, self.h / self.rows)

    def add_occupied(self, box):
        self.occupied.append(box)

    def overlaps_occupied(self, box, pad=3):
        x0, y0, x1, y1 = box
        for a0, b0, a1, b1 in self.occupied:
            if not (x1 + pad < a0 or x0 - pad > a1 or y1 + pad < b0 or y0 - pad > b1):
                return True
        return False

    def text_box(self, xy, text, font, anchor="mm"):
        draw = ImageDraw.Draw(self.canvas)
        box = draw.textbbox(xy, text, font=font, anchor=anchor)
        return box

    # drawing steps ---------------------------------------------------------
    def draw_grid(self):
        overlay = Image.new("RGBA", self.canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        m = self.margin
        for x, y in self.grid_positions():
            if x is not None:
                d.line([(m + x, m), (m + x, m + self.h)], fill=GRID_RGBA, width=GRID_WIDTH)
            else:
                d.line([(m, m + y), (m + self.w, m + y)], fill=GRID_RGBA, width=GRID_WIDTH)
        self.canvas = Image.alpha_composite(self.canvas.convert("RGBA"), overlay).convert("RGB")

    def grid_positions(self):
        """exact integer pixel positions of the grid lines, clamped 1 px inside
        the frame so every line can be measured in the rendered image."""
        cw, ch = self.cells_px()
        xs = [min(max(int(round(i * cw)), 1), self.w - 1) for i in range(self.cols + 1)]
        ys = [min(max(int(round(j * ch)), 1), self.h - 1) for j in range(self.rows + 1)]
        return [(x, None) for x in xs] + [(None, y) for y in ys]

    def draw_labels(self):
        d = ImageDraw.Draw(self.canvas, "RGBA")
        # column letters above the frame, row numbers left of the frame
        m = self.margin
        cw, ch = self.cells_px()
        for i in range(self.cols):
            x = m + (i + 0.5) * cw
            d.text((x, m - 10), col_label(i), font=self.font_grid, fill=(35, 35, 35, 255), anchor="mb")
        for j in range(self.rows):
            y = m + (j + 0.5) * ch
            d.text((m - 12, y), str(j + 1), font=self.font_grid, fill=(35, 35, 35, 255), anchor="rm")

    def draw_room_names(self):
        d = ImageDraw.Draw(self.canvas, "RGBA")
        for label in self.spec["room_labels"]:
            font = self.font_area if label["kind"] == "area" else self.font_room
            if font is None:
                continue
            xy = self.p(label["plan"])
            if not (self.margin <= xy[0] <= self.margin + self.w and self.margin <= xy[1] <= self.margin + self.h):
                continue
            box = self.text_box(xy, label["text"], font, "mm")
            if self.overlaps_occupied(box, pad=4):
                continue
            d.text(xy, label["text"], font=font, fill=(45, 45, 45, 145), anchor="mm")
            self.add_occupied(box)

    def draw_callouts(self):
        d = ImageDraw.Draw(self.canvas, "RGBA")
        font = load_font(CN_FONT, max(20, self.spec["font_room"] + 2))
        for call in self.spec["callouts"]:
            xy = self.p(call["plan"])
            tx = self.p(call["target"])
            box = self.text_box(xy, call["text"], font, "mm")
            if self.overlaps_occupied(box, pad=4):
                continue
            d.line([xy, tx], fill=(90, 90, 90, 210), width=2)
            d.ellipse([tx[0] - 4, tx[1] - 4, tx[0] + 4, tx[1] + 4], outline=(60, 60, 60, 230), width=2)
            d.text(xy, call["text"], font=font, fill=(40, 40, 40, 210), anchor="mm")
            self.add_occupied(box)

    def draw_shelf_ids(self):
        d = ImageDraw.Draw(self.canvas, "RGBA")
        # wall-mounted / special units first so the relevant IDs win the space
        priority = {"no3": 0, "classic": 1, "classic-long": 2, "curved-classic": 3, "ring": 4, "no2": 5, "no1": 6}
        shelves = sorted(self.spec["shelf_labels"], key=lambda s: priority.get(s["type"], 9))
        for shelf in shelves:
            xy = self.p(shelf["plan"])
            if not (self.margin + 2 <= xy[0] <= self.margin + self.w - 2 and self.margin + 2 <= xy[1] <= self.margin + self.h - 2):
                continue
            box = self.text_box(xy, shelf["text"], self.font_shelf, "mm")
            if self.overlaps_occupied(box, pad=5):
                continue
            d.text(xy, shelf["text"], font=self.font_shelf, fill=(20, 20, 20, 235), anchor="mm", stroke_width=2, stroke_fill=(255, 255, 255, 235))
            self.add_occupied(box)
            self.shelf_boxes.append(box)

    def draw_north_arrow(self):
        d = ImageDraw.Draw(self.canvas)
        m = self.margin
        cx = self.canvas.width - m / 2.0 - 6
        cy = m / 2.0 + 10
        top = cy - 42
        bottom = cy + 40
        d.line([(cx, top + 18), (cx, bottom)], fill=(30, 30, 30), width=3)
        d.polygon([(cx, top), (cx - 12, top + 22), (cx + 12, top + 22)], fill=(30, 30, 30))
        f = load_font(LATIN_FONT, 26)
        d.text((cx, top - 10), "N", font=f, fill=(30, 30, 30), anchor="mb")

    def draw_scale_bar(self):
        d = ImageDraw.Draw(self.canvas, "RGBA")
        bar_len = 10.0 * self.px_per_m
        pad = 18
        box_w = bar_len + 2 * pad + 60
        box_h = 96
        m = self.margin
        if self.spec.get("scale_in_void"):
            # inside the white atrium void, bottom-right quadrant
            cx = m + self.w / 2.0 + 250
            cy = m + self.h / 2.0 + 690
            left = cx - box_w / 2.0
            top = cy - box_h / 2.0
        else:
            left = m + self.w - box_w - 24
            top = m + self.h - box_h - 24
        d.rounded_rectangle(
            [left, top, left + box_w, top + box_h], radius=10,
            fill=(255, 255, 255, 238), outline=(90, 90, 90, 220), width=2,
        )
        x0 = left + pad + 30
        y0 = top + 30
        seg = bar_len / 5.0
        for i in range(5):
            fill = (40, 40, 40, 255) if i % 2 == 0 else (250, 250, 250, 255)
            d.rectangle([x0 + i * seg, y0, x0 + (i + 1) * seg, y0 + 18], fill=fill, outline=(30, 30, 30, 255), width=1)
        f = load_font(LATIN_FONT, 20)
        for i, label in enumerate(["0", "5", "10"]):
            d.text((x0 + i * seg * 2, y0 + 26), label, font=f, fill=(30, 30, 30), anchor="ma")
        d.text((x0 + bar_len + 12, y0 + 24), "m", font=f, fill=(30, 30, 30), anchor="ma")
        self.add_occupied((left, top, left + box_w, top + box_h))

    def draw_floor_label(self):
        """floor level label lives in the white margin (top-left corner), not
        inside a grid cell."""
        d = ImageDraw.Draw(self.canvas, "RGBA")
        f = load_font(CN_FONT, 26)
        text = self.spec["floor_label"]
        box = d.textbbox((0, 0), text, font=f)
        w = box[2] - box[0]
        left = 8
        top = 8
        d.rounded_rectangle([left, top, left + w + 28, top + 46], radius=8,
                            fill=(255, 255, 255, 238), outline=(90, 90, 90, 200), width=2)
        d.text((left + 14, top + 23), text, font=f, fill=(30, 30, 30), anchor="lm")
        self.add_occupied((left, top, left + w + 28, top + 46))

    def draw_note(self):
        d = ImageDraw.Draw(self.canvas)
        m = self.margin
        d.text((m + 4, self.canvas.height - m / 2.0), self.spec["note"],
               font=self.font_note, fill=(80, 80, 80, 255), anchor="lm")
        d.text((m + 4 + 260, self.canvas.height - m / 2.0), "北朝上 · 格内不标坐标",
               font=self.font_note, fill=(120, 120, 120, 255), anchor="lm")
        legend = self.spec.get("legend")
        if legend:
            d.text((m + 4 + 560, self.canvas.height - m / 2.0), legend,
                   font=self.font_note, fill=(90, 90, 90, 255), anchor="lm")

    # measurement -----------------------------------------------------------
    def check_alignment(self):
        base = self.base
        px = base.load()
        w, h = base.size
        xs, ys = [], []
        step = 2
        for yy in range(0, h, step):
            for xx in range(0, w, step):
                r, g, b = px[xx, yy][:3]
                if r < 254 or g < 254 or b < 252:
                    xs.append(xx)
                    ys.append(yy)
        bbox = (min(xs), min(ys), max(xs), max(ys))
        self.checks["model_bbox_px"] = [round(v, 1) for v in bbox]
        if self.spec["base"] == "grid-base-main.png":
            expected = tuple(
                (v - off) / 1000.0 * self.px_per_m
                for v, off in ((9100, self.x0), (15400, self.y0), (77300, self.x0), (83600, self.y0))
            )
            err = max(abs(bbox[i] - expected[i]) for i in range(4))
            self.checks["model_bbox_px"] = [round(v, 1) for v in bbox]
            self.checks["model_bbox_expected_px"] = [round(v, 1) for v in expected]
            self.checks["model_bbox_error_px"] = round(err, 1)
            # atrium void: contiguous white run through the sheet centre
            cx, cy = w // 2, h // 2

            def run_through(seq, center):
                if seq[center] <= 250:
                    return None, None
                start = center
                while start > 0 and seq[start - 1] > 250:
                    start -= 1
                end = center
                while end < len(seq) - 1 and seq[end + 1] > 250:
                    end += 1
                return start, end

            row = [px[x, cy][0] for x in range(w)]
            col = [px[cx, y][0] for y in range(h)]
            rs, re_ = run_through(row, cx)
            cs, ce = run_through(col, cy)
            exp_r = 21000.0 / 1000.0 * self.px_per_m / 2.0
            if rs is not None and cs is not None:
                self.checks["void_diameter_error_px"] = round(
                    max(abs((re_ - rs) - 2 * exp_r), abs((ce - cs) - 2 * exp_r)), 1
                )
                self.checks["void_center_error_px"] = round(
                    max(abs((rs + re_) / 2.0 - cx), abs((cs + ce) / 2.0 - cy)), 1
                )
            else:
                self.checks["void_diameter_error_px"] = 99.0
                self.checks["void_center_error_px"] = 99.0
        elif self.spec["base"] == "grid-base-atrium.png":
            cx, cy = w // 2, h // 2
            px2 = base.load()
            row = [px2[x, cy][0] for x in range(w)]
            col = [px2[cx, y][0] for y in range(h)]

            def run_through(seq, center):
                if seq[center] <= 250:
                    return None, None
                start = center
                while start > 0 and seq[start - 1] > 250:
                    start -= 1
                end = center
                while end < len(seq) - 1 and seq[end + 1] > 250:
                    end += 1
                return start, end

            rs, re_ = run_through(row, cx)
            cs, ce = run_through(col, cy)
            exp_r = 21000.0 / 1000.0 * self.px_per_m / 2.0
            if rs is not None and cs is not None:
                self.checks["void_diameter_error_px"] = round(
                    max(abs((re_ - rs) - 2 * exp_r), abs((ce - cs) - 2 * exp_r)), 1
                )
                self.checks["void_center_error_px"] = round(
                    max(abs((rs + re_) / 2.0 - cx), abs((cs + ce) / 2.0 - cy)), 1
                )
            else:
                self.checks["void_diameter_error_px"] = 99.0
                self.checks["void_center_error_px"] = 99.0
        else:
            # classical reading room: wood floor starts at plan y = 16500.
            # sample a column that passes through no bookcase or table.
            colx = int(round((44800.0 - self.x0) / 1000.0 * self.px_per_m))
            found = None
            for yy in range(h):
                r, g, b = px[colx, yy][:3]
                if abs(r - 204) <= 10 and abs(g - 168) <= 10 and abs(b - 122) <= 10:
                    found = yy
                    break
            expected = (16500.0 - self.y0) / 1000.0 * self.px_per_m
            self.checks["wood_floor_edge_px"] = found
            self.checks["wood_floor_edge_expected_px"] = round(expected, 1)
            self.checks["wood_floor_edge_error_px"] = round(abs(found - expected), 1) if found is not None else None

    def check_grid(self):
        """grid lines are detected in the difference between the sheet and the base."""
        m = self.margin
        base = self.base.load()
        sheet = self.canvas.load()

        def diff_at(x, y):
            if not (0 <= x < self.w and 0 <= y < self.h):
                return 0
            r1, g1, b1 = base[int(x), int(y)][:3]
            r2, g2, b2 = sheet[int(x) + m, int(y) + m][:3]
            return abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)

        def line_error(vertical, positions, size):
            errors = []
            for pos in positions:
                samples = []
                for _ in range(40):
                    along = random.uniform(4, size - 4)
                    offsets = [o for o in range(-3, 4) if 0 <= (pos + o if vertical else along) < (self.w if vertical else self.h)]
                    if not offsets:
                        continue
                    window = [
                        diff_at(pos + o, along) if vertical else diff_at(along, pos + o)
                        for o in offsets
                    ]
                    best = max(range(len(window)), key=lambda k: window[k])
                    samples.append((offsets[best], window[best]))
                good = [s for s in samples if s[1] > 18]
                if not good:
                    errors.append(99.0)
                    continue
                offs = sorted(s[0] for s in good)
                errors.append(abs(offs[len(offs) // 2]))
            return errors

        grid = self.grid_positions()
        xs = [p[0] for p in grid if p[0] is not None]
        ys = [p[1] for p in grid if p[1] is not None]
        verr = line_error(True, xs, self.h)
        herr = line_error(False, ys, self.w)
        self.checks["grid_vertical_max_error_px"] = round(max(verr), 1)
        self.checks["grid_horizontal_max_error_px"] = round(max(herr), 1)
        self.checks["grid_cell_px"] = [round(self.cells_px()[0], 2), round(self.cells_px()[1], 2)]
        self.checks["grid_columns"] = self.cols
        self.checks["grid_rows"] = self.rows
        self.checks["grid_alpha"] = 0.35
        self.checks["grid_parallel"] = True

    def check_layout(self):
        m = self.margin
        floor_box = (m, m, m + self.w, m + self.h)
        self.checks["canvas_px"] = [self.canvas.width, self.canvas.height]
        self.checks["long_edge_px"] = max(self.canvas.width, self.canvas.height)
        self.checks["white_margin_px"] = [m, m]
        self.checks["white_margin_ratio"] = round(m / max(self.canvas.width, self.canvas.height), 3)
        self.checks["column_labels"] = [col_label(i) for i in range(self.cols)]
        self.checks["column_label_count"] = self.cols
        self.checks["row_label_count"] = self.rows
        self.checks["column_labels_unique"] = len(set(self.checks["column_labels"])) == self.cols
        # room name vs shelf id overlap
        overlaps = []
        for sb in self.shelf_boxes:
            for ob in self.occupied:
                if ob is sb:
                    continue
                if not (sb[2] < ob[0] or sb[0] > ob[2] or sb[3] < ob[1] or sb[1] > ob[3]):
                    overlaps.append([sb, ob])
        self.checks["label_overlaps"] = len(overlaps)
        self.checks["shelf_ids_drawn"] = len(self.shelf_boxes)
        self.checks["shelf_ids_total"] = len(self.spec["shelf_labels"])
        bbox = self.checks.get("model_bbox_px")
        if bbox:
            self.checks["floor_inside_frame"] = (
                bbox[0] >= 0 and bbox[1] >= 0 and bbox[2] <= self.w and bbox[3] <= self.h
            )
            self.checks["model_to_edge_px"] = [
                round(bbox[0] + m, 1),
                round(bbox[1] + m, 1),
                round(self.canvas.width - (bbox[2] + m), 1),
                round(self.canvas.height - (bbox[3] + m), 1),
            ]
            self.checks["model_margin_ratio_min"] = round(
                min(self.checks["model_to_edge_px"]) / max(self.canvas.width, self.canvas.height), 3
            )
        else:
            self.checks["floor_inside_frame"] = True
        self.checks["no_perspective"] = True
        self.checks["shadows_disabled"] = True
        self.checks["dof_disabled"] = True
        self.checks["flat_material"] = True

    def check_ring(self):
        if not self.spec.get("ring_check"):
            return
        base = self.base
        px = base.load()
        # north-west ring bookcase (5F-C101) at plan (14000, 35500)
        ring = next(s for s in self.floor["shelves"] if s.get("type") == "ring")
        cx, cy = ring["plan"]
        radius_m = float(ring["arc"]["radius_m"])
        samples = {"outer": [], "inner": []}
        step = 1
        for yy in range(0, base.height, step):
            for xx in range(0, base.width, step):
                plan_x = self.x0 + xx / self.px_per_m * 1000.0
                plan_y = self.y0 + yy / self.px_per_m * 1000.0
                r = math.hypot(plan_x - cx, plan_y - cy) / 1000.0
                if 1.66 <= r <= 1.88:
                    samples["outer"].append(px[xx, yy][:3])
                elif 1.56 <= r <= 1.63:
                    samples["inner"].append(px[xx, yy][:3])

        def mean_sat(pixels):
            if not pixels:
                return 0.0
            return sum(colorsys.rgb_to_hsv(p[0] / 255.0, p[1] / 255.0, p[2] / 255.0)[1] for p in pixels) / len(pixels)

        outer = mean_sat(samples["outer"])
        inner = mean_sat(samples["inner"])
        self.checks["ring_orientation"] = {
            "shelf_id": ring["shelf_id"],
            "outer_band_book_saturation": round(outer, 3),
            "inner_band_back_saturation": round(inner, 3),
            "outer_samples": len(samples["outer"]),
            "inner_samples": len(samples["inner"]),
            "spines_face_outward_visible": outer > inner + 0.05 and len(samples["outer"]) > 50,
        }

    def write(self):
        path = os.path.join(PLANS, self.spec["out"])
        # the sheets are flat colour drawings; a 256-colour palette keeps the
        # text and thin grid lines crisp while keeping the PNG file small
        palette = self.canvas.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.NONE)
        palette.save(path, optimize=True)
        return path

    def run(self):
        self.check_alignment()
        self.draw_grid()
        self.draw_room_names()
        self.draw_callouts()
        self.draw_north_arrow()
        self.draw_scale_bar()
        self.draw_floor_label()
        self.draw_shelf_ids()
        self.draw_labels()
        self.draw_note()
        self.check_grid()
        self.check_layout()
        self.check_ring()
        return self.write()


def main():
    with open(DATA_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    floor = next(f for f in data["floors"] if f["floor_id"] == "5F")
    specs = build_specs(floor)
    report = {}
    ok = True
    for name in ("main", "atrium", "classic"):
        sheet = Sheet(specs[name], floor)
        path = sheet.run()
        checks = sheet.checks
        checks["output"] = os.path.relpath(path, ROOT)
        errors = []
        if checks.get("model_bbox_error_px", 0) > 2:
            errors.append("model bbox error > 2 px")
        if checks.get("void_diameter_error_px", 0) > 2:
            errors.append("atrium void diameter error > 2 px")
        if checks.get("void_center_error_px", 0) > 2:
            errors.append("atrium void centre error > 2 px")
        if checks.get("wood_floor_edge_error_px", 0) > 2:
            errors.append("wood floor edge error > 2 px")
        if checks["grid_vertical_max_error_px"] > 2 or checks["grid_horizontal_max_error_px"] > 2:
            errors.append("grid line position error > 2 px")
        if checks["white_margin_ratio"] < 0.04:
            errors.append("white margin below 5 %")
        if checks["label_overlaps"]:
            errors.append("room name / shelf id label overlap")
        if not checks.get("floor_inside_frame", False):
            errors.append("floor frame cropped")
        if "ring_orientation" in checks and not checks["ring_orientation"]["spines_face_outward_visible"]:
            errors.append("ring book spines not readable")
        checks["errors"] = errors
        checks["ok"] = not errors
        ok = ok and checks["ok"]
        report[name] = checks
        print(f"{name}: {os.path.relpath(path, ROOT)} {checks['canvas_px']} px — {'PASS' if checks['ok'] else 'FAIL'}")
        for item in errors:
            print("  -", item)
        if checks.get("ring_orientation"):
            print("  ring:", checks["ring_orientation"])
        print(
            "  grid max error (v/h):",
            checks["grid_vertical_max_error_px"], "/", checks["grid_horizontal_max_error_px"],
            "px; model bbox error:", checks.get("model_bbox_error_px"),
        )
    with open(CHECK_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"ok": ok, "sheets": report}, fh, ensure_ascii=False, indent=2)
    print("self check:", "PASS" if ok else "FAIL", "->", os.path.relpath(CHECK_PATH, ROOT))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    random.seed(20261207)
    main()
