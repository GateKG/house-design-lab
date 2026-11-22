"""Model inputs and targets for the US-trained heat models (NREL ResStock).

Every input is something a villa design or a stated assumption can supply: geometry, glass,
insulation, colours, air-tightness, ducts, thermostat, occupancy and climate. Simulation outputs
(cooling heat, peaks, AC capacity) are never inputs; `tests/test_features.py` checks this.
"""

from __future__ import annotations

ELEMENTS = ["windows", "walls", "roof", "floor", "air", "ducts", "indoor"]
ELEMENT_LABELS = {
    "windows": "Windows",
    "walls": "Walls and doors",
    "roof": "Roof / ceiling",
    "floor": "Floor / foundation",
    "air": "Air leaks and ventilation",
    "ducts": "Ducts",
    "indoor": "Indoor heat (people, lights, appliances)",
}
# ResStock component loads (kWh of cooling heat) that make up each element
ELEMENT_COMPONENTS = {
    "windows": ["windows_solar", "windows_conduction", "skylights_solar", "skylights_conduction"],
    "walls": ["walls", "rim_joists", "doors"],
    "roof": ["roofs", "ceilings"],
    "floor": ["floors", "slabs", "foundation_walls"],
    "air": ["infiltration", "natural_ventilation", "mechanical_ventilation", "whole_house_fan"],
    "ducts": ["ducts"],
    "indoor": ["internal_gains", "lighting", "internal_mass"],
}
TARGET_TOTAL = "heat_total"
TARGETS = [f"heat_{e}" for e in ELEMENTS]

NUMERIC = [
    # geometry and size
    "floor_area_m2", "stories", "wall_area_ext_m2", "window_area_m2", "roof_area_m2", "envelope_to_floor",
    # orientation of the front
    "orient_sin", "orient_cos",
    # glass
    "wwr", "window_u_si", "window_shgc", "window_solar_aperture_m2",
    # walls and roof
    "wall_cavity_r_ip", "wall_solar_abs", "top_insulation_r_ip", "roof_solar_abs",
    # air-tightness and ducts
    "infiltration_ach50", "duct_leakage_pct", "duct_insulation_r_ip",
    # thermostat and occupancy (assumptions in the app)
    "cooling_setpoint_c", "cooling_setpoint_offset_f", "cooling_setpoint_mean_offset_f",
    "occupants", "bedrooms", "plug_load_pct",
    # climate of the typical weather year
    "tmy3_cdd18", "tmy3_cdh26", "tmy3_t_mean", "tmy3_t_mean_jja", "tmy3_t_cool_design_0p4",
    "tmy3_w_mean_jja_gkg", "tmy3_rh_mean_jja", "tmy3_ghi_annual_kwh_m2", "tmy3_wind_mean",
]  # fmt: skip
CATEGORICAL = [
    "garage", "wall_structure", "attic_type", "foundation_type", "slab_insulation", "floor_insulation",
    "cooling_type", "usage_level", "lighting", "ceiling_fan", "eaves", "overhangs",
]  # fmt: skip
FEATURES = NUMERIC + CATEGORICAL

# Column-name stems of simulation outputs; none may be used as an input.
OUTPUT_STEMS = ("heat_", "cl_", "dl_", "cool_load", "cool_peak", "cool_elec", "cool_capacity", "cool_unmet")
