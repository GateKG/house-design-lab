"""Turn a villa design (the shared schema) into an EnergyPlus model specification for `idf.build()`.

Fixed assumptions, the same for every villa (stated on the model card):
- storey height 3.6 m; the main front is the building's west side before rotation;
- how the villa is used comes from the UAE villa archetype of Akin et al. (2023)
  (`data/reference/uae_usage.json`): 9 people per 365 m2, lighting 6.8 W/m2, appliances 5.4 W/m2,
  each following the study's hourly profile, and the air conditioner held at 22 C;
- ideal air conditioning that also dehumidifies to 60% relative humidity, so the result is the
  heat (sensible and moisture) the air conditioner must remove;
- the weather, site and 0.4% cooling design day of the villa's own station (`location`); Kiva ground.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache

from .. import config, weather
from ..design import FRONT_AZIMUTH, Design, physical
from . import idf

FLOOR_HEIGHT_M = 3.6
USAGE_FILE = config.DATA_DIR / "reference" / "uae_usage.json"


@lru_cache(maxsize=1)
def uae_usage() -> dict:
    return json.loads(USAGE_FILE.read_text(encoding="utf-8"))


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
    """EnergyPlus specification for `idf.build()` (includes the weather file to run with)."""
    phys = physical(design)
    fp = footprint_m2(design)
    family, shape_kw = shape_params(design["shape"], fp)
    front, other = design["glass_front_pct"] / 100.0, design["glass_other_pct"] / 100.0
    use = uae_usage()
    location = design["location"]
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
        people_per_m2=use["people_per_m2"],
        lights_w_m2=use["lighting_w_m2"],
        equip_w_m2=use["equipment_w_m2"],
        occ_profile=use["hourly"]["occupancy"],
        light_profile=use["hourly"]["lighting"],
        equip_profile=use["hourly"]["equipment"],
        cool_sp=use["cooling_setpoint_c"],
        epw=str(weather.epw_path(location)),
        site=weather.site(location),
        design_day="ddy",
        ddy_object=weather.cooling_design_day(location),
        outputs=outputs,
    )
