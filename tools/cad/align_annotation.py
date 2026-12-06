"""Align a hand-annotated screenshot of the rendered 5F plan to the plan image.

The annotated image is a (lossy) rescale of one of cad/plans/floor-5f-*.png.
We estimate an affine scale + translation by FFT cross-correlation of the
structural ink masks, then report the best candidate transform.

Usage: python tools/cad/align_annotation.py <annotated-image>
"""

from __future__ import annotations

import sys

import numpy as np
from PIL import Image

PLAN_CANDIDATES = [
    r"cad\plans\floor-5f-grid.png",
    r"cad\plans\floor-5f-plan.png",
]
ANNOTATED = sys.argv[1]


def ink_mask(rgb: np.ndarray) -> np.ndarray:
    """Structural ink: dark pixels that are not blue/green handwriting."""
    r = rgb[:, :, 0].astype(np.int32)
    g = rgb[:, :, 1].astype(np.int32)
    b = rgb[:, :, 2].astype(np.int32)
    blue = (b - r > 40) & (b - g > 10)
    green = (g - r > 30) & (g - b > 10)
    gray = (r + g + b) / 3.0
    return (((gray < 215) & ~blue & ~green)).astype(np.float32)


def load_mask(path: str) -> np.ndarray:
    return ink_mask(np.array(Image.open(path).convert("RGB")))


def correlate(a: np.ndarray, b: np.ndarray) -> tuple[float, int, int]:
    """Return (score, dx, dy) so that b shifted by (dx,dy) best matches a."""
    ha, wa = a.shape
    hb, wb = b.shape
    if hb > ha or wb > wa:
        return -1.0, 0, 0
    H, W = ha + hb, wa + wb
    fa = np.fft.rfft2(a, (H, W))
    fb = np.fft.rfft2(b, (H, W))
    corr = np.fft.irfft2(fa * np.conj(fb), (H, W))
    # valid region: shift dy in [0, ha-hb], dx in [0, wa-wb]
    lo_y, hi_y = 0, ha - hb
    lo_x, hi_x = 0, wa - wb
    window = corr[lo_y : hi_y + 1, lo_x : hi_x + 1]
    idx = np.unravel_index(np.argmax(window), window.shape)
    score = float(window[idx]) / (b.sum() + 1e-6)
    return score, lo_x + idx[1], lo_y + idx[0]


def main() -> None:
    ann = load_mask(ANNOTATED)
    ha, wa = ann.shape
    print(f"annotated mask {wa}x{ha} ink={ann.sum():.0f}")
    best = None
    for cand in PLAN_CANDIDATES:
        src = load_mask(cand)
        hs, ws = src.shape
        # annotated width / plan width gives the scale around 2008/4200
        base = wa / ws
        print(f"\ncandidate {cand} {ws}x{hs} base_scale={base:.5f}")
        for step in range(-12, 13):
            scale = base * (1.0 + step * 0.0004)
            new_w = int(round(ws * scale))
            new_h = int(round(hs * scale))
            if new_h > ha or new_w > wa:
                continue
            img = Image.fromarray((src * 255).astype(np.uint8)).resize(
                (new_w, new_h), Image.BILINEAR
            )
            small = np.array(img).astype(np.float32) / 255.0
            small = (small > 0.3).astype(np.float32)
            score, dx, dy = correlate(ann, small)
            if best is None or score > best[0]:
                best = (score, cand, scale, dx, dy, new_w, new_h)
        print(f"  best so far {best}")
    score, cand, scale, dx, dy, nw, nh = best
    print("\nBEST", dict(score=score, plan=cand, scale=scale, dx=dx, dy=dy, size=(nw, nh)))
    print(f"plan_px = (ann_px - ({dx},{dy})) / {scale:.6f}")


if __name__ == "__main__":
    main()
