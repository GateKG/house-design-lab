"""Classify real Abu Dhabi villa outlines into the simulator's plan families.

Input: Microsoft Global ML Building Footprints, UAE tile 123023301 (GeoJSON lines, gzip), release
2026-02-03, ODbL 1.0. Index of tiles: https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv

For every villa-sized outline (120-600 m2):
1. project to metres and rotate it so its walls line up with the axes (dominant edge direction);
2. snap each edge to horizontal or vertical, merge neighbours, drop jogs shorter than 2.5 m;
3. read the plan from the corners of the right-angled outline:
   4 corners, or an outline filling at least 90% of its bounding rectangle: box (long box beyond 1.6:1); 6: L;
   8 with two inward corners: next to each other = U, 2 and 4 corners apart = T, evenly spaced or stepped = Z;
   12 with four inward corners: H; outlines with a hole, or more complex: courtyard (the most complex
   family the simulator builds).

Output: data/reference/abu_dhabi_villa_footprints.csv (area, corners, aspect, plan, fit).
Usage: uv run python scripts/extract/classify_villa_outlines.py <path to UAE_quadkey_123023301.csv.gz>
"""

from __future__ import annotations

import gzip
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "reference" / "abu_dhabi_villa_footprints.csv"
MIN_SEG_M = 2.5  # jogs shorter than this (entrance recesses, small bays) do not change the massing
RECT_FILL = 0.90  # an outline filling this much of its bounding rectangle is treated as a box
VILLA_AREA = (120.0, 600.0)


def project(ring: list) -> np.ndarray:
    a = np.asarray(ring, dtype=float)[:-1]  # drop the repeated closing point
    lon0, lat0 = a[:, 0].mean(), a[:, 1].mean()
    x = (a[:, 0] - lon0) * 111_320.0 * math.cos(math.radians(lat0))
    y = (a[:, 1] - lat0) * 110_540.0
    return np.column_stack([x, y])


def polygon_area(p: np.ndarray) -> float:
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def align(p: np.ndarray) -> np.ndarray:
    """Rotate so the dominant wall direction lies along x (angles taken modulo 90 degrees)."""
    d = np.roll(p, -1, axis=0) - p
    length = np.hypot(d[:, 0], d[:, 1])
    a = np.arctan2(d[:, 1], d[:, 0])
    theta = 0.25 * math.atan2(float(np.sum(length * np.sin(4 * a))), float(np.sum(length * np.cos(4 * a))))
    c, s = math.cos(-theta), math.sin(-theta)
    return p @ np.array([[c, s], [-s, c]])


def orthogonalize(p: np.ndarray) -> list[tuple[float, float]] | None:  # noqa: C901 - unchanged: it made the committed table
    """Right-angled version of the outline: alternating horizontal and vertical segments."""
    segs = []  # [direction, coordinate, length]
    n = len(p)
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        if abs(dx) >= abs(dy):
            segs.append(["H", (a[1] + b[1]) / 2.0, length])
        else:
            segs.append(["V", (a[0] + b[0]) / 2.0, length])

    def merge(segs):
        changed = True
        while changed and len(segs) > 1:
            changed = False
            for i in range(len(segs)):
                j = (i + 1) % len(segs)
                if i != j and segs[i][0] == segs[j][0]:
                    li, lj = segs[i][2], segs[j][2]
                    segs[i] = [segs[i][0], (segs[i][1] * li + segs[j][1] * lj) / (li + lj), li + lj]
                    del segs[j]
                    changed = True
                    break
        return segs

    segs = merge(segs)
    while len(segs) > 4:
        k = min(range(len(segs)), key=lambda i: segs[i][2])
        if segs[k][2] >= MIN_SEG_M:
            break
        del segs[k]
        segs = merge(segs)
    if len(segs) < 4 or len(segs) % 2:
        return None
    verts = []
    for i in range(len(segs)):
        s1, s2 = segs[i], segs[(i + 1) % len(segs)]
        if s1[0] == s2[0]:
            return None
        verts.append((s2[1], s1[1]) if s1[0] == "H" else (s1[1], s2[1]))
    return verts


def concave_positions(verts: list[tuple[float, float]]) -> list[int]:
    v = np.asarray(verts)
    orient = math.copysign(1.0, polygon_area(v))
    out = []
    for i in range(len(v)):
        a, b, c = v[i - 1], v[i], v[(i + 1) % len(v)]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if cross * orient < 0:
            out.append(i)
    return out


def classify(verts, has_hole: bool) -> tuple[str, float]:
    v = np.asarray(verts)
    w, h = np.ptp(v[:, 0]), np.ptp(v[:, 1])
    aspect = max(w, h) / max(min(w, h), 1e-6)
    n = len(verts)
    if has_hole:
        return "courtyard", aspect
    fill = abs(polygon_area(v)) / max(w * h, 1e-6)
    if n <= 4 or fill >= RECT_FILL:
        return ("long_box" if aspect >= 1.6 else "box"), aspect
    if n == 6:
        return "l", aspect
    cav = concave_positions(verts)
    if n == 8 and len(cav) == 2:
        gap = (cav[1] - cav[0] - 1) % n
        gaps = sorted([gap, n - 2 - gap])
        if gaps == [0, 6]:
            return "u", aspect
        if gaps == [2, 4]:
            return "t", aspect
        return "z", aspect  # [3, 3] staggered, [1, 5] stepped
    if n == 12 and len(cav) == 4:
        return "h", aspect
    return "courtyard", aspect


def main(path: Path) -> None:
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            feat = json.loads(line)
            rings = feat["geometry"]["coordinates"]
            p = project(rings[0])
            area = abs(polygon_area(p))
            if not VILLA_AREA[0] <= area <= VILLA_AREA[1]:
                continue
            verts = orthogonalize(align(p))
            if verts is None:
                rows.append((round(area, 2), 0, float("nan"), "courtyard", float("nan")))
                continue
            plan, aspect = classify(verts, has_hole=len(rings) > 1)
            fit = abs(polygon_area(np.asarray(verts))) / area
            rows.append((round(area, 2), len(verts), round(aspect, 3), plan, round(fit, 3)))
    df = pd.DataFrame(rows, columns=["area_m2", "n_corners", "aspect", "plan", "fit"])
    df.to_csv(OUT, index=False, lineterminator="\n")
    print(f"{len(df):,} villa-sized outlines written to {OUT.relative_to(ROOT)}")
    print("plans:", df["plan"].value_counts(normalize=True).round(3).to_dict())
    print(
        f"right-angled fit (area ratio): median {df['fit'].median():.3f}, 5th-95th {df['fit'].quantile(0.05):.3f}"
        f"-{df['fit'].quantile(0.95):.3f}"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
