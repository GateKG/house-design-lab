"""Turn a villa design (the shared schema) into an EnergyPlus model specification for `idf.build()`.

Fixed assumptions, the same for every villa (stated on the model card):
- storey height 3.6 m; the main front is the building's west side before rotation;
- 24-hour occupancy: 6 people per 400 m2, lights 1 W/m2, equipment 1.5 W/m2;
- ideal air conditioning at 24 C and 60% relative humidity, so the result is the heat removed;
- Abu Dhabi International Airport TMYx 2011-2025 weather; Kiva ground model;
- design day from the Abu Dhabi Cooling Load Manual (46.1 C dry bulb, 29.4 C wet bulb).
"""

from __future__ import annotations

import math

from ..design import FRONT_AZIMUTH, Design, physical
from . import idf

FLOOR_HEIGHT_M = 3.6


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def footprint_m2(design: Design) -> float:
    return design["floor_area_m2"] / design["floors"]


def shape_params(shape: str, footprint: float) -> tuple[str, dict]:
    """Geometry family and its parameters, scaled to the footprint so every size gives a sensible plan."""
    root = math.sqrt(footprint)
    if shape == "box":
        return "box", {"aspect": 1.2, "long_axis": "y"}
    if shape == "long_box":
        return "box", {"aspect": 2.0, "long_axis": "y"}  # long side is the (west) front
    if shape == "l":
        return "l", {"depth": _clamp(0.55 * root, 6.5, 12.0)}
    if shape == "u":
        return "u", {"depth": _clamp(0.5 * root, 6.0, 12.0), "length": 1.3 * root}
    if shape == "courtyard":
        return "courtyard", {"depth": _clamp(0.3 * root, 4.5, 8.0)}
    raise ValueError(f"unknown shape {shape!r}")


def north_axis(front_faces: str) -> float:
    """EnergyPlus building north axis that turns the west (front) side to face `front_faces`."""
    return (FRONT_AZIMUTH[front_faces] - 270.0) % 360.0


def to_spec(design: Design, outputs: str = "lean") -> dict:
    """EnergyPlus specification for `idf.build()`."""
    phys = physical(design)
    fp = footprint_m2(design)
    family, shape_kw = shape_params(design["shape"], fp)
    front, other = design["glass_front_pct"] / 100.0, design["glass_other_pct"] / 100.0
    return idf.spec_with(
        family=family,
        shape_kw=shape_kw,
        footprint_m2=fp,
        n_floors=int(design["floors"]),
        floor_h=FLOOR_HEIGHT_M,
        north_axis=north_axis(design["front_faces"]),
        wwr={"W": front, "N": other, "E": other, "S": other},
        glazing={"u": phys["glass_u"], "shgc": phys["glass_shgc"], "vt": phys["glass_vt"]},
        wall_u=phys["wall_u"],
        roof_u=phys["roof_u"],
        wall_abs=phys["wall_absorptance"],
        roof_abs=phys["roof_absorptance"],
        overhang_frac=phys["overhang_fraction"],
        infiltration_ach=phys["ach"],
        outputs=outputs,
        design_day="clm",
    )
