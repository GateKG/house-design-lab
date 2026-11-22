"""Build the hot-climate component-load table for the House Design Lab heat-breakdown experiment.

Source (CC BY 4.0): OEDI submission 5959, "ResStock: Annual Baseline Results with Component Loads"
  https://data.openei.org/submissions/5959  ->  https://data.openei.org/files/5959/results_up00_update.csv
  (1,539,863,644 bytes; 550,000 national samples; ResStock v3.0.0 tag `v3.0.0_component_loads`; TMY3 weather)
Weather used for climate descriptors (same TMY3 county files, as published with ResStock 2022 TMY3 release 1):
  https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/
      2022/resstock_tmy3_release_1/weather/state=<ST>/<GISJOIN>_TMY3.csv

Filter (same rule as data/README.md for the 2025 R1 subset):
  completed_status == Success; Single-Family Detached; IECC 2004 zone in {1A, 2A, 2B, 3B}; Occupied;
  has cooling; 100% Conditioned.  hot_core = False for coastal-mild California (CEC zones 1-7).

Output: data/source/resstock_component_loads_hot.parquet  (one row per home)
Run:    python build_component_loads_subset.py
"""

from __future__ import annotations

import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from build_resstock_subset import ORIENT_DEG, ROOF_ABS, WALL_COLOR_ABS, _num, _r_value, climate_stats  # noqa: E402

CACHE = PROJECT / "data" / "raw" / "resstock_component_loads"
CSV = CACHE / "results_up00_update.csv"
WEATHER = CACHE / "weather_tmy3"
RAW = CACHE
OUT = PROJECT / "data" / "source" / "resstock_component_loads_hot.parquet"
WEATHER_ROOT = (
    "https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/end-use-load-profiles-for-us-building-stock/"
    "2022/resstock_tmy3_release_1/weather/"
)

HOT_ZONES = ["1A", "2A", "2B", "3B"]
MBTU_TO_KWH = 293.07107
BTUH_TO_W = 0.29307107
FT2_TO_M2 = 0.09290304
UIP_TO_USI = 5.678263
B = "build_existing_model."
R = "report_simulation_output."
U = "upgrade_costs."

IN_COLS = [
    "state",
    "county",
    "county_and_puma",
    "puma",
    "ashrae_iecc_climate_zone_2004",
    "building_america_climate_zone",
    "cec_climate_zone",
    "weather_file_city",
    "weather_file_latitude",
    "weather_file_longitude",
    "sample_weight",
    "geometry_building_type_recs",
    "vacancy_status",
    "hvac_cooling_type",
    "hvac_cooling_partial_space_conditioning",
    "geometry_floor_area",
    "geometry_stories",
    "orientation",
    "window_areas",
    "windows",
    "insulation_wall",
    "geometry_wall_type",
    "geometry_wall_exterior_finish",
    "insulation_ceiling",
    "insulation_roof",
    "geometry_attic_type",
    "infiltration",
    "geometry_foundation_type",
    "insulation_slab",
    "insulation_floor",
    "insulation_foundation_wall",
    "roof_material",
    "radiant_barrier",
    "hvac_cooling_efficiency",
    "hvac_heating_efficiency",
    "hvac_heating_type_and_fuel",
    "cooling_setpoint",
    "cooling_setpoint_has_offset",
    "cooling_setpoint_offset_magnitude",
    "cooling_setpoint_offset_period",
    "ducts",
    "hvac_has_ducts",
    "geometry_garage",
    "vintage",
    "bedrooms",
    "occupants",
    "usage_level",
    "plug_loads",
    "lighting",
    "ceiling_fan",
    "misc_pool",
    "neighbors",
    "interior_shading",
    "eaves",
    "overhangs",
    "natural_ventilation",
    "mechanical_ventilation",
    "dehumidifier",
]
GEOM_COLS = {  # areas reported by the workflow (used for costing) -> real geometry of each model
    "floor_area_conditioned_ft_2": "floor_area_ft2",
    "wall_area_above_grade_exterior_ft_2": "wall_area_ext_ft2",
    "wall_area_above_grade_conditioned_ft_2": "wall_area_cond_ft2",
    "window_area_ft_2": "window_area_ft2",
    "roof_area_ft_2": "roof_area_ft2",
    "floor_area_attic_ft_2": "attic_floor_area_ft2",
    "floor_area_foundation_ft_2": "foundation_area_ft2",
    "slab_perimeter_exposed_conditioned_ft": "slab_perimeter_ft",
    "duct_unconditioned_surface_area_ft_2": "duct_uncond_area_ft2",
    "size_cooling_system_primary_k_btu_h": "cool_capacity_kbtuh",
}
COMPONENTS = [
    "roofs",
    "ceilings",
    "walls",
    "rim_joists",
    "foundation_walls",
    "doors",
    "windows_conduction",
    "windows_solar",
    "skylights_conduction",
    "skylights_solar",
    "floors",
    "slabs",
    "internal_mass",
    "infiltration",
    "natural_ventilation",
    "mechanical_ventilation",
    "whole_house_fan",
    "ducts",
    "internal_gains",
    "lighting",
]
DESIGN_SENS = [
    "windows",
    "skylights",
    "doors",
    "walls",
    "roofs",
    "floors",
    "slabs",
    "ceilings",
    "infiltration_ventilation",
    "internal_gains",
    "ducts",
    "total",
]
DESIGN_LAT = ["ducts", "infiltration_ventilation", "internal_gains", "total"]
OUT_COLS = (
    [f"{R}component_load_cooling_{c}_m_btu" for c in COMPONENTS]
    + [
        f"{R}component_load_cooling_total_m_btu",
        f"{R}component_load_cooling_residual",
        f"{R}load_cooling_delivered_m_btu",
        f"{R}peak_load_cooling_delivered_k_btu_hr",
        f"{R}hvac_design_temperature_cooling_f",
        f"{R}hvac_design_temperature_heating_f",
        f"{R}unmet_hours_cooling_hr",
        f"{R}hvac_capacity_cooling_btu_h",
        f"{R}end_use_electricity_cooling_m_btu",
        f"{R}end_use_electricity_cooling_fans_pumps_m_btu",
    ]
    + [f"{R}hvac_design_load_cooling_sensible_{c}_btu_h" for c in DESIGN_SENS]
    + [f"{R}hvac_design_load_cooling_latent_{c}_btu_h" for c in DESIGN_LAT]
)


# ------------------------------------------------------------------ option tables (from the release's own lookup)
def load_options():
    """Window U/SHGC and cooling-setpoint offset schedules, parsed from options_lookup.tsv of the exact release."""
    win, offs = {}, {}
    with open(RAW / "options_lookup_v3.0.0_component_loads.tsv", encoding="utf8") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) < 4:
                continue
            p, opt, args = row[0], row[1], [a for a in row[3:] if a]
            kv = dict(a.split("=", 1) for a in args if "=" in a)
            if p == "Windows":
                win[opt] = (float(kv["window_ufactor"]), float(kv["window_shgc"]))
            elif p == "Cooling Setpoint Offset Period":
                wd = [float(x) for x in kv["hvac_control_cooling_weekday_setpoint_schedule"].split(",")]
                we = [float(x) for x in kv["hvac_control_cooling_weekend_setpoint_schedule"].split(",")]
                offs[opt] = (5 * np.mean(wd) + 2 * np.mean(we)) / 7  # mean signed fraction of hours offset
    offs.setdefault("None", 0.0)
    return win, offs


# ------------------------------------------------------------------ read + filter in chunks
def read_filtered() -> tuple[pd.DataFrame, dict]:
    header = pd.read_csv(CSV, nrows=0).columns
    use = ["building_id", "completed_status"] + [B + c for c in IN_COLS] + [U + c for c in GEOM_COLS] + OUT_COLS
    missing = [c for c in use if c not in header]
    assert not missing, missing
    parts, n_all, n_ok, n_sfd = [], 0, 0, 0
    for ch in pd.read_csv(CSV, usecols=use, chunksize=50_000, low_memory=False, keep_default_na=False, na_values=[""]):
        n_all += len(ch)
        ok = ch["completed_status"] == "Success"
        n_ok += int(ok.sum())
        sfd = ok & (ch[B + "geometry_building_type_recs"] == "Single-Family Detached")
        n_sfd += int(sfd.sum())
        m = (
            sfd
            & ch[B + "ashrae_iecc_climate_zone_2004"].isin(HOT_ZONES)
            & (ch[B + "vacancy_status"] == "Occupied")
            & (ch[B + "hvac_cooling_type"] != "None")
            & (ch[B + "hvac_cooling_partial_space_conditioning"] == "100% Conditioned")
        )
        parts.append(ch[m])
        print(f"  read {n_all:,} rows, kept {sum(len(p) for p in parts):,}", flush=True)
    df = pd.concat(parts, ignore_index=True)
    return df, {"rows_in_file": n_all, "success": n_ok, "sfd_success": n_sfd, "hot_sfd_kept": len(df)}


# ------------------------------------------------------------------ feature engineering
def engineer(df: pd.DataFrame, win: dict, offs: dict) -> pd.DataFrame:
    g = lambda c: df[B + c]  # noqa: E731
    o = pd.DataFrame(index=df.index)
    o["bldg_id"] = df["building_id"].astype("int64")
    o["state"] = g("state")
    o["county"] = g("county_and_puma").str.split(",").str[0].str.strip()  # GISJOIN, e.g. G0400130
    o["county_name"] = g("county")
    o["puma"] = g("puma")
    o["iecc_zone"] = g("ashrae_iecc_climate_zone_2004")
    o["ba_climate_zone"] = g("building_america_climate_zone")
    o["cec_zone"] = g("cec_climate_zone")
    o["weather_city"] = g("weather_file_city")
    o["lat"] = g("weather_file_latitude").astype("float32")
    o["lon"] = g("weather_file_longitude").astype("float32")
    cec = pd.to_numeric(g("cec_climate_zone"), errors="coerce")
    o["hot_core"] = ~((g("state") == "CA") & cec.between(1, 7))
    o["sample_weight"] = g("sample_weight").astype("float32")

    # geometry / size
    for src, dst in GEOM_COLS.items():
        o[dst] = df[U + src].astype("float32")
    o["floor_area_m2"] = (o["floor_area_ft2"] * FT2_TO_M2).astype("float32")
    o["wall_area_ext_m2"] = (o["wall_area_ext_ft2"] * FT2_TO_M2).astype("float32")
    o["window_area_m2"] = (o["window_area_ft2"] * FT2_TO_M2).astype("float32")
    o["roof_area_m2"] = (o["roof_area_ft2"] * FT2_TO_M2).astype("float32")
    o["floor_area_bin"] = g("geometry_floor_area")
    o["stories"] = pd.to_numeric(g("geometry_stories"), errors="coerce").astype("float32")
    o["envelope_to_floor"] = ((o["wall_area_ext_ft2"] + o["roof_area_ft2"]) / o["floor_area_ft2"]).astype("float32")
    o["orientation"] = g("orientation")
    deg = g("orientation").map(ORIENT_DEG).astype("float32")
    o["orientation_deg"] = deg
    o["orient_sin"] = np.sin(np.radians(deg)).astype("float32")
    o["orient_cos"] = np.cos(np.radians(deg)).astype("float32")
    o["garage"] = g("geometry_garage")

    # windows
    o["wwr"] = (g("window_areas").str.extract(r"F(\d+)")[0].astype(float) / 100).astype("float32")
    o["window_type"] = g("windows")
    o["window_u_ip"] = g("windows").map(lambda s: win[s][0]).astype("float32")
    o["window_u_si"] = (o["window_u_ip"] * UIP_TO_USI).astype("float32")
    o["window_shgc"] = g("windows").map(lambda s: win[s][1]).astype("float32")
    o["window_panes"] = (
        g("windows").str.split(",").str[0].map({"Single": 1, "Double": 2, "Triple": 3}).astype("float32")
    )
    o["window_solar_aperture_m2"] = (o["window_area_m2"] * o["window_shgc"]).astype("float32")  # glass area x SHGC
    o["window_ua_w_k"] = (o["window_area_m2"] * o["window_u_si"]).astype("float32")

    # walls
    o["wall_type_raw"] = g("insulation_wall")
    o["wall_structure"] = g("insulation_wall").str.split(",").str[0]
    o["wall_cavity_r_ip"] = g("insulation_wall").map(_r_value).astype("float32")
    o["wall_finish"] = g("geometry_wall_exterior_finish")
    col = g("geometry_wall_exterior_finish").str.split(", ").str[-1].str.lower()
    col = col.where(g("geometry_wall_exterior_finish") != "None", "medium")
    o["wall_color"] = col
    o["wall_solar_abs"] = col.map(WALL_COLOR_ABS).astype("float32")

    # roof / ceiling
    o["attic_type"] = g("geometry_attic_type")
    o["ceiling_insulation_raw"] = g("insulation_ceiling")
    o["roof_insulation_raw"] = g("insulation_roof")
    ceil_r = g("insulation_ceiling").map(_r_value)
    roof_r = g("insulation_roof").map(_r_value)
    finished = g("insulation_roof").str.startswith("Finished")
    o["top_insulation_r_ip"] = np.where(finished, roof_r, ceil_r).astype("float32")
    o["top_insulation_location"] = np.where(finished, "roof_deck", "attic_floor")
    o["roof_material"] = g("roof_material")
    o["roof_solar_abs"] = g("roof_material").map(lambda s: ROOF_ABS[s][1]).astype("float32")
    o["radiant_barrier"] = g("radiant_barrier")

    # floor / foundation
    o["foundation_type"] = g("geometry_foundation_type")
    o["slab_insulation"] = g("insulation_slab")
    o["floor_insulation"] = g("insulation_floor")
    o["foundation_wall_insulation"] = g("insulation_foundation_wall")

    # air tightness
    o["infiltration_ach50"] = g("infiltration").map(_num).astype("float32")

    # ducts / HVAC distribution
    o["cooling_type"] = g("hvac_cooling_type")
    o["has_ducts"] = g("hvac_has_ducts") == "Yes"
    du = g("ducts")
    o["duct_leakage_pct"] = du.str.extract(r"(\d+)% Leakage")[0].astype(float).astype("float32")
    o["duct_insulation_r_ip"] = du.map(lambda s: 0.0 if "Uninsulated" in s else _num(s, r"R-(\d+)")).astype("float32")
    o["duct_raw"] = du
    o["cooling_efficiency_raw"] = g("hvac_cooling_efficiency")

    # setpoint / occupancy / internal gains
    o["cooling_setpoint_f"] = g("cooling_setpoint").map(_num).astype("float32")
    o["cooling_setpoint_c"] = ((o["cooling_setpoint_f"] - 32) / 1.8).astype("float32")
    mag = g("cooling_setpoint_offset_magnitude").map(_num).fillna(0)
    frac = g("cooling_setpoint_offset_period").map(offs)
    assert frac.notna().all(), g("cooling_setpoint_offset_period")[frac.isna()].unique()
    o["cooling_setpoint_offset_f"] = mag.astype("float32")
    o["cooling_setpoint_offset_period"] = g("cooling_setpoint_offset_period")
    o["cooling_setpoint_mean_offset_f"] = (mag * frac).astype("float32")
    o["cooling_setpoint_eff_c"] = ((o["cooling_setpoint_f"] + o["cooling_setpoint_mean_offset_f"] - 32) / 1.8).astype(
        "float32"
    )
    o["occupants"] = g("occupants").astype(str).str.replace("+", "", regex=False).astype(float).astype("float32")
    o["bedrooms"] = pd.to_numeric(g("bedrooms"), errors="coerce").astype("float32")
    o["usage_level"] = g("usage_level")
    o["plug_load_pct"] = g("plug_loads").str.rstrip("%").astype(float).astype("float32")
    o["lighting"] = g("lighting")
    o["ceiling_fan"] = g("ceiling_fan")
    o["has_pool"] = g("misc_pool") == "Has Pool"
    o["vintage"] = g("vintage")
    # constants in this subset (kept so the README can say so)
    for c in ["neighbors", "interior_shading", "eaves", "overhangs", "natural_ventilation", "mechanical_ventilation"]:
        o[c] = g(c)

    # ---- targets: annual cooling component loads (kWh, + = heat the AC had to remove)
    for c in COMPONENTS:
        o[f"cl_{c}_kwh"] = (df[f"{R}component_load_cooling_{c}_m_btu"].astype(float) * MBTU_TO_KWH).astype("float32")
    o["cl_sum_components_kwh"] = (df[f"{R}component_load_cooling_total_m_btu"].astype(float) * MBTU_TO_KWH).astype(
        "float32"
    )
    o["cl_residual_kwh"] = (df[f"{R}component_load_cooling_residual"].astype(float) * MBTU_TO_KWH).astype("float32")
    o["cool_load_delivered_kwh"] = (df[f"{R}load_cooling_delivered_m_btu"].astype(float) * MBTU_TO_KWH).astype(
        "float32"
    )
    o["cool_peak_delivered_kw"] = (df[f"{R}peak_load_cooling_delivered_k_btu_hr"].astype(float) * BTUH_TO_W).astype(
        "float32"
    )
    o["cool_elec_kwh"] = (
        (
            df[f"{R}end_use_electricity_cooling_m_btu"].astype(float)
            + df[f"{R}end_use_electricity_cooling_fans_pumps_m_btu"].astype(float)
        )
        * MBTU_TO_KWH
    ).astype("float32")
    o["cool_unmet_hours"] = df[f"{R}unmet_hours_cooling_hr"].astype("float32")
    o["cool_design_temp_c"] = ((df[f"{R}hvac_design_temperature_cooling_f"].astype(float) - 32) / 1.8).astype("float32")
    o["heat_design_temp_c"] = ((df[f"{R}hvac_design_temperature_heating_f"].astype(float) - 32) / 1.8).astype("float32")
    # ---- design-day (ACCA Manual J block load) cooling components, W
    for c in DESIGN_SENS:
        o[f"dl_sens_{c}_w"] = (df[f"{R}hvac_design_load_cooling_sensible_{c}_btu_h"].astype(float) * BTUH_TO_W).astype(
            "float32"
        )
    for c in DESIGN_LAT:
        o[f"dl_lat_{c}_w"] = (df[f"{R}hvac_design_load_cooling_latent_{c}_btu_h"].astype(float) * BTUH_TO_W).astype(
            "float32"
        )
    return o


# ------------------------------------------------------------------ TMY3 county climate
def fetch_weather(state: str, county: str) -> Path | None:
    f = WEATHER / f"{county}_TMY3.csv"
    if f.exists() and f.stat().st_size > 100_000:
        return f
    url = f"{WEATHER_ROOT}state={state}/{county}_TMY3.csv"
    r = requests.get(url, timeout=60)
    if r.status_code != 200:
        print("  weather missing:", url, r.status_code)
        return None
    f.write_bytes(r.content)
    return f


def county_climate(pairs) -> pd.DataFrame:
    WEATHER.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(12) as ex:
        paths = list(ex.map(lambda p: fetch_weather(*p), pairs))
    rows = []
    for (_st, c), f in zip(pairs, paths, strict=True):
        if f is not None:
            rows.append({"county": c, **{f"tmy3_{k}": v for k, v in climate_stats(f).items()}})
    return pd.DataFrame(rows)


def main() -> int:
    assert CSV.exists() and CSV.stat().st_size == 1_539_863_644, "download incomplete"
    win, offs = load_options()
    filt = CACHE / "hot_sfd_filtered_raw.parquet"  # cache of the filtered raw rows (avoids re-reading 1.5 GB)
    if filt.exists():
        df = pd.read_parquet(filt)
        stats = json.loads((CACHE / "hot_sfd_filtered_stats.json").read_text())
    else:
        df, stats = read_filtered()
        df.astype({c: str for c in df.columns if df[c].dtype == object}).to_parquet(filt, index=False)
        (CACHE / "hot_sfd_filtered_stats.json").write_text(json.dumps(stats))
    o = engineer(df, win, offs)
    pairs = sorted(set(zip(o["state"], o["county"], strict=True)))
    cc = county_climate(pairs)
    o = o.merge(cc, on="county", how="left")
    stats["counties"] = int(o["county"].nunique())
    stats["counties_missing_weather"] = int(o.groupby("county")["tmy3_cdd18"].apply(lambda s: s.isna().any()).sum())
    stats["weather_mb"] = round(sum(p.stat().st_size for p in WEATHER.glob("*.csv")) / 1e6, 1)
    stats["per_state"] = o["state"].value_counts().to_dict()
    stats["per_ba_zone"] = o["ba_climate_zone"].value_counts().to_dict()
    stats["per_iecc_zone"] = o["iecc_zone"].value_counts().to_dict()
    stats["hot_core"] = int(o["hot_core"].sum())
    const = {
        c: o[c].astype(str).unique().tolist()
        for c in o.columns
        if not pd.api.types.is_numeric_dtype(o[c]) and o[c].nunique(dropna=False) == 1
    }
    stats["constant_columns"] = const
    for c in o.columns:
        if not pd.api.types.is_numeric_dtype(o[c]) and o[c].dtype != bool:
            o[c] = o[c].astype("category")
    assert o["bldg_id"].is_unique
    o.to_parquet(OUT, index=False, compression="zstd")
    stats["rows"], stats["columns"] = len(o), o.shape[1]
    stats["file_mb"] = round(OUT.stat().st_size / 1e6, 2)
    (HERE / "build_stats.json").write_text(json.dumps(stats, indent=2, default=str))
    print(json.dumps(stats, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
