"""Turn a villa design (the shared schema) into an EnergyPlus model specification for `idf.build()`.

Fixed assumptions, the same for every villa (usage and weather are also on the model card):
- storey height 3.6 m and each plan shape's sizes, from the schema's x-geometry; the main front is the
  building's west side before rotation, so the back is east and, seen from the street, the left side is
  north and the right side south;
- floors above the ground share one plan, which may be smaller than the ground floor (each wing loses
  depth from its free outer side); an optional room on the roof covers 15% of the ground floor
  (20-60 m2, the roof room's x-values) at a corner of the largest block;
- how the villa is used comes from the UAE villa archetype of Akin et al. (2023)
  (`data/reference/uae_usage.json`): 9 people per 365 m2, lighting 6.8 W/m2, appliances 5.4 W/m2,
  each following the study's hourly profile, and the air conditioner held at 22 C;
- ideal air conditioning that also dehumidifies to 60% relative humidity, so the result is the
  heat (sensible and moisture) the air conditioner must remove;
- the weather and site of the villa's own station (`location`) and its 0.4% cooling design day (Al Dhafra
  borrows Abu Dhabi's, see design_day.py); Kiva ground.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache

from .. import config
from ..design import FRONT_AZIMUTH, Design, option_values, physical, schema
from . import geometry as geo
from . import idf

GEOMETRY = schema()["x-geometry"]  # storey height and plan shapes, shared with the website
FLOOR_HEIGHT_M = GEOMETRY["storey_height_m"]
USAGE_FILE = config.DATA_DIR / "reference" / "uae_usage.json"


@lru_cache(maxsize=1)
def uae_usage() -> dict:
    """How every villa is used (`data/reference/uae_usage.json`): people, lights, appliances, hourly
    profiles and the cooling set point."""
    return json.loads(USAGE_FILE.read_text(encoding="utf-8"))


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def shape_params(shape: str, footprint: float) -> tuple[str, dict]:
    """Geometry family and its parameters (the schema's x-geometry), scaled to the footprint so every size
    gives a valid plan."""
    rule = GEOMETRY["shapes"].get(shape)
    if rule is None:
        raise ValueError(f"unknown shape {shape!r}")
    root = math.sqrt(footprint)
    kw = {key: rule[key] for key in ("aspect", "long_axis") if key in rule}  # a box
    if "depth" in rule:  # the depth of the wings
        depth = rule["depth"]
        kw["depth"] = _clamp(depth["sqrt_area_factor"] * root, depth["min_m"], depth["max_m"])
    if "length" in rule:  # a U's bar, leaving an opening between its arms
        length = rule["length"]
        kw["length"] = max(length["sqrt_area_factor"] * root, 2.0 * kw["depth"] + length["min_opening_m"])
    return rule["family"], kw


def north_axis(front_faces: str) -> float:
    """EnergyPlus building north axis that turns the west (front) side to face `front_faces`."""
    return (FRONT_AZIMUTH[front_faces] - 270.0) % 360.0


def wwr_by_side(design: Design) -> dict[str, float]:
    """Glass share of each building-relative side: front W, back E, left N, right S."""
    return {
        "W": design["glass_front_pct"] / 100.0,
        "E": design["glass_back_pct"] / 100.0,
        "N": design["glass_left_pct"] / 100.0,
        "S": design["glass_right_pct"] / 100.0,
    }


def _roof_room_m2(design: Design, footprint: float) -> float:
    rr = option_values("roof_room", design["roof_room"])
    if rr["area_fraction"] <= 0:
        return 0.0
    return _clamp(rr["area_fraction"] * footprint, rr["min_m2"], rr["max_m2"])


def massing_params(design: Design) -> dict:
    """Plan family, ground-floor footprint, floors, upper-floor share and roof room, sized so that all
    floors plus the roof room add up to the design's floor area."""
    area, floors = float(design["floor_area_m2"]), int(design["floors"])
    share = design["upper_floor_pct"] / 100.0
    room = option_values("roof_room", design["roof_room"])["area_fraction"]  # roof room per m2 of ground floor
    footprint = area / (1.0 + share * (floors - 1) + room)
    for _ in range(8):  # the actual upper-floor share and roof room depend on the plan; converge on the area
        family, kw = shape_params(design["shape"], footprint)
        params = dict(
            family=family,
            shape_kw=kw,
            footprint_m2=footprint,
            n_floors=floors,
            upper_share=share,
            roof_room_m2=_roof_room_m2(design, footprint),
        )
        built = sum(r.area for level in idf.massing_levels(params) for r in level.values())
        if abs(built - area) / area < 1e-4:
            break
        footprint *= area / built
    return params


def features(design: Design) -> dict:
    """Whole-villa geometry (areas facing each direction, roof, compactness), as the simulator builds it."""
    levels = idf.massing_levels(massing_params(design))
    return geo.massing_features(levels, FLOOR_HEIGHT_M, wwr_by_side(design), north_axis(design["front_faces"]))


def to_spec(design: Design, outputs: str = "lean") -> dict:
    """EnergyPlus specification for `idf.build()` (includes the weather file to run with)."""
    from .. import design_day, weather

    phys = physical(design)
    use = uae_usage()
    location = design["location"]
    return idf.spec_with(
        **massing_params(design),
        floor_h=FLOOR_HEIGHT_M,
        north_axis=north_axis(design["front_faces"]),
        wwr=wwr_by_side(design),
        glazing={"u": phys["glass_u"], "shgc": phys["glass_shgc"], "vt": phys["glass_vt"]},
        wall_u=phys["wall_u"],
        roof_u=phys["roof_u"],
        wall_abs=phys["wall_absorptance"],
        roof_abs=phys["roof_absorptance"],
        overhang_frac=phys["overhang_fraction"],
        roof_shade=option_values("roof_shade", design["roof_shade"])["cover_fraction"],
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
        ddy_object=design_day.cooling_design_day(location),
        outputs=outputs,
    )
