"""Villa footprints as unions of axis-aligned rectangles (House Design Lab, V2 spike).

Every shape family is a list of rectangles (x0, y0, x1, y1) in metres, in the
building's own frame (+y = building north, +x = building east). The whole
building is later rotated with EnergyPlus `Building North Axis`.

Each rectangle becomes one thermal zone per floor. Rectangle edges that touch
another rectangle become adiabatic partition walls; the rest are exterior.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

TOL = 1e-6


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def area(self) -> float:
        return (self.x1 - self.x0) * (self.y1 - self.y0)


# ---------------------------------------------------------------- families
def box(footprint_m2: float, aspect: float = 1.5, long_axis: str = "x") -> list[Rect]:
    """Single rectangle. aspect = long side / short side."""
    long_ = math.sqrt(footprint_m2 * aspect)
    short = footprint_m2 / long_
    if long_axis == "x":
        return [Rect(0, 0, long_, short)]
    return [Rect(0, 0, short, long_)]


def l_shape(footprint_m2: float, depth: float = 8.0) -> list[Rect]:
    """Bar along x (south) plus a wing going north from its west end.
    Bounding box is square: Lx = depth + Ly, depth*(2*Ly + depth) = A."""
    ly = (footprint_m2 / depth - depth) / 2.0
    lx = depth + ly
    return [Rect(0, 0, lx, depth), Rect(0, depth, depth, depth + ly)]


def u_shape(footprint_m2: float, depth: float = 7.0, length: float = 17.0) -> list[Rect]:
    """Bar along x (south) plus two arms going north from both ends (opens to the north)."""
    la = (footprint_m2 - length * depth) / (2.0 * depth)
    if la <= 0:
        raise ValueError("U arms would have negative length")
    return [
        Rect(0, 0, length, depth),
        Rect(0, depth, depth, depth + la),
        Rect(length - depth, depth, length, depth + la),
    ]


def courtyard(footprint_m2: float, depth: float = 5.0) -> list[Rect]:
    """Four wings around a square open courtyard. s^2 - h^2 = A, (s - h)/2 = depth."""
    s_plus_h = footprint_m2 / (2.0 * depth)
    s = (s_plus_h + 2.0 * depth) / 2.0
    h = s - 2.0 * depth
    if h <= 0:
        raise ValueError("courtyard hole would be negative")
    return [
        Rect(0, 0, s, depth),  # south wing
        Rect(0, s - depth, s, s),  # north wing
        Rect(0, depth, depth, s - depth),  # west wing
        Rect(s - depth, depth, s, s - depth),  # east wing
    ]


def make_shape(family: str, footprint_m2: float, **kw) -> list[Rect]:
    fam = family.lower()
    if fam == "box":
        return box(footprint_m2, kw.get("aspect", 1.5), kw.get("long_axis", "x"))
    if fam == "l":
        return l_shape(footprint_m2, kw.get("depth", 8.0))
    if fam == "u":
        return u_shape(footprint_m2, kw.get("depth", 7.0), kw.get("length", 17.0))
    if fam == "courtyard":
        return courtyard(footprint_m2, kw.get("depth", 5.0))
    raise ValueError(family)


# ---------------------------------------------------------------- edges
# side -> outward building-relative azimuth (deg clockwise from building north)
SIDE_AZ = {"S": 180.0, "E": 90.0, "N": 0.0, "W": 270.0}


def _subtract(interval, cuts):
    a, b = interval
    segs = [(a, b)]
    for c0, c1 in cuts:
        nxt = []
        for s0, s1 in segs:
            if c1 <= s0 + TOL or c0 >= s1 - TOL:
                nxt.append((s0, s1))
                continue
            if c0 > s0 + TOL:
                nxt.append((s0, c0))
            if c1 < s1 - TOL:
                nxt.append((c1, s1))
        segs = nxt
    return [s for s in segs if s[1] - s[0] > 1e-3]


def edges(rects: list[Rect]):
    """Yield wall segments for every rectangle.

    Returns a list of dicts: rect index, side, p1, p2 (2D points ordered so the
    exterior is on the right when walking p1->p2, i.e. counter-clockwise
    footprint), length, exterior flag.
    """
    out = []
    for i, r in enumerate(rects):
        sides = {
            # side: (fixed coord, axis interval, p(t) builder, ordering)
            "S": ((r.x0, r.x1), lambda t, r=r: (t, r.y0), False),
            "E": ((r.y0, r.y1), lambda t, r=r: (r.x1, t), False),
            "N": ((r.x0, r.x1), lambda t, r=r: (t, r.y1), True),
            "W": ((r.y0, r.y1), lambda t, r=r: (r.x0, t), True),
        }
        for side, (interval, pt, reverse) in sides.items():
            cuts = []
            for j, q in enumerate(rects):
                if j == i:
                    continue
                if side == "S" and abs(q.y1 - r.y0) < TOL:
                    cuts.append((max(r.x0, q.x0), min(r.x1, q.x1)))
                elif side == "N" and abs(q.y0 - r.y1) < TOL:
                    cuts.append((max(r.x0, q.x0), min(r.x1, q.x1)))
                elif side == "E" and abs(q.x0 - r.x1) < TOL:
                    cuts.append((max(r.y0, q.y0), min(r.y1, q.y1)))
                elif side == "W" and abs(q.x1 - r.x0) < TOL:
                    cuts.append((max(r.y0, q.y0), min(r.y1, q.y1)))
            cuts = [c for c in cuts if c[1] - c[0] > 1e-3]
            ext = _subtract(interval, cuts)
            segs = [(s, True) for s in ext] + [(c, False) for c in cuts]
            for (t0, t1), is_ext in segs:
                # counter-clockwise footprint: S goes +x, E goes +y, N goes -x, W goes -y
                p1, p2 = (pt(t1), pt(t0)) if reverse else (pt(t0), pt(t1))
                out.append(dict(rect=i, side=side, p1=p1, p2=p2, length=abs(t1 - t0), exterior=is_ext))
    return out


# ---------------------------------------------------------------- features
def shape_features(rects: list[Rect], n_floors: int, floor_h: float, wwr_by_side: dict, north_axis: float) -> dict:
    """wwr_by_side is keyed by building-relative side (N/E/S/W); windows rotate with the house."""
    """UVic-style geometry features (building level)."""
    eds = edges(rects)
    fp = sum(r.area for r in rects)
    perim = sum(e["length"] for e in eds if e["exterior"])
    h = n_floors * floor_h
    wall = perim * h
    vol = fp * h
    env = wall + 2 * fp
    xs = [r.x0 for r in rects] + [r.x1 for r in rects]
    ys = [r.y0 for r in rects] + [r.y1 for r in rects]
    bbox = (max(xs) - min(xs)) * (max(ys) - min(ys))
    win = {k: 0.0 for k in "NESW"}
    wall_o = {k: 0.0 for k in "NESW"}
    for e in eds:
        if not e["exterior"]:
            continue
        o = true_orientation(SIDE_AZ[e["side"]], north_axis)
        wall_o[o] += e["length"] * h
        win[o] += e["length"] * h * wwr_by_side[e["side"]]
    # relative compactness as in UCI / UVic: (V^(2/3)*6^(... )) -> use S/V and RC = 6*V^(2/3)/A_env
    rc = 6.0 * vol ** (2.0 / 3.0) / env
    return dict(
        footprint_m2=fp,
        floor_area_m2=fp * n_floors,
        volume_m3=vol,
        ext_perimeter_m=perim,
        ext_wall_area_m2=wall,
        envelope_area_m2=env,
        roof_area_m2=fp,
        relative_compactness=rc,
        surface_to_volume=env / vol,
        n_rects=len(rects),
        footprint_bbox_fill=fp / bbox,
        window_area_m2=sum(win.values()),
        **{f"window_area_{k}_m2": v for k, v in win.items()},
        **{f"wall_area_{k}_m2": v for k, v in wall_o.items()},
        glazing_to_floor=sum(win.values()) / (fp * n_floors),
    )


def true_azimuth(rel_az: float, north_axis: float) -> float:
    return (rel_az + north_axis) % 360.0


def true_orientation(rel_az: float, north_axis: float) -> str:
    az = true_azimuth(rel_az, north_axis)
    return "NESW"[int(((az + 45.0) % 360.0) // 90.0)]
