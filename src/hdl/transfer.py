"""Describe a UAE villa design in the terms the US heat models learned from (NREL ResStock).

Each mapping is an assumption. They are listed here and on the model card:
- Geometry (wall, window and roof areas) comes from the same plan the simulator builds.
- Wall and roof U-values become the added insulation R-value (IP units) on top of an uninsulated
  base (block wall U 2.2, concrete roof U 1.3), which is how ResStock describes insulation.
- The flat concrete roof is ResStock's "Finished Attic or Cathedral Ceilings" (no attic space).
- Concrete block walls are "CMU"; the villa sits on a slab; there is no garage.
- Ducts run inside the cooled space. ResStock only has that as "Room AC" (no duct losses).
- Air changes per hour at normal pressure x 20 = air changes at 50 Pa (a common rule of thumb).
- 24 C thermostat with no setback; 6 people per 400 m2, as in the simulator.
- Climate descriptors come from the Abu Dhabi weather file; several lie outside the US range.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .data.build import ORIENT_DECIMALS
from .design import FRONT_AZIMUTH, Design, physical
from .sim import geometry as geo
from .sim.spec import FLOOR_HEIGHT_M, footprint_m2, north_axis, shape_params

SI_TO_IP_R = 5.678
BASE_WALL_R_SI = 1 / 2.2  # uninsulated concrete block wall
BASE_ROOF_R_SI = 1 / 1.3  # uninsulated concrete roof
ACH50_PER_ACH = 20.0
UAE_DEFAULTS = {
    "garage": "None",
    "wall_structure": "CMU",
    "attic_type": "Finished Attic or Cathedral Ceilings",
    "foundation_type": "Slab",
    "slab_insulation": "Uninsulated",
    "floor_insulation": "None",
    "cooling_type": "Room AC",
    "usage_level": "Medium",
    "lighting": "100% LED",
    "ceiling_fan": "None",
    "eaves": "2 ft",
    "overhangs": "None",
    "cooling_setpoint_c": 24.0,
    "cooling_setpoint_offset_f": 0.0,
    "cooling_setpoint_mean_offset_f": 0.0,
    "plug_load_pct": 100.0,
    "duct_leakage_pct": np.nan,
    "duct_insulation_r_ip": np.nan,
}


def added_r_ip(u_value: float, base_r_si: float) -> float:
    """Insulation R-value (IP units) that turns the uninsulated base into an assembly with this U-value."""
    return max(0.0, (1.0 / u_value - base_r_si) * SI_TO_IP_R)


def geometry(design: Design) -> dict[str, float]:
    fp = footprint_m2(design)
    family, kw = shape_params(design["shape"], fp)
    rects = geo.make_shape(family, fp, **kw)
    front, other = design["glass_front_pct"] / 100.0, design["glass_other_pct"] / 100.0
    wwr = {"W": front, "N": other, "E": other, "S": other}
    return geo.shape_features(rects, int(design["floors"]), FLOOR_HEIGHT_M, wwr, north_axis(design["front_faces"]))


def us_features(design: Design, climate: dict[str, float]) -> dict:
    """One row of US-model inputs for a villa design in a given climate."""
    phys = physical(design)
    g = geometry(design)
    area = float(design["floor_area_m2"])
    window_area = g["window_area_m2"]
    wall_area = g["ext_wall_area_m2"]
    deg = FRONT_AZIMUTH[design["front_faces"]]
    row = dict(UAE_DEFAULTS)
    row.update(
        floor_area_m2=area,
        stories=float(design["floors"]),
        wall_area_ext_m2=wall_area,
        window_area_m2=window_area,
        roof_area_m2=g["roof_area_m2"],
        envelope_to_floor=(wall_area + g["roof_area_m2"]) / area,
        orient_sin=round(math.sin(math.radians(deg)), ORIENT_DECIMALS) + 0.0,  # + 0.0 turns -0.0 into 0.0
        orient_cos=round(math.cos(math.radians(deg)), ORIENT_DECIMALS) + 0.0,
        wwr=window_area / wall_area,
        window_u_si=phys["glass_u"],
        window_shgc=phys["glass_shgc"],
        window_solar_aperture_m2=window_area * phys["glass_shgc"],
        wall_cavity_r_ip=added_r_ip(phys["wall_u"], BASE_WALL_R_SI),
        wall_solar_abs=phys["wall_absorptance"],
        top_insulation_r_ip=added_r_ip(phys["roof_u"], BASE_ROOF_R_SI),
        roof_solar_abs=phys["roof_absorptance"],
        infiltration_ach50=phys["ach"] * ACH50_PER_ACH,
        occupants=area * 6.0 / 400.0,
        bedrooms=5.0,
        **climate,
    )
    return row


def us_feature_frame(designs: list[Design], climate: dict[str, float] | None = None) -> pd.DataFrame:
    """US-model inputs for many designs; without `climate`, each villa gets its own location's climate."""
    from . import weather

    return pd.DataFrame([us_features(d, climate or weather.climate(d["location"])) for d in designs])


def out_of_range(row: dict, ranges: dict[str, list[float]], tol: float = 1e-9) -> list[str]:
    """Inputs outside what the model saw in training (the app shows these as a warning)."""
    flags = []
    for col, (lo, hi) in ranges.items():
        v = row.get(col)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        if v < lo - tol or v > hi + tol:
            flags.append(col)
    return flags
