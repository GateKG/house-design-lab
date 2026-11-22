"""Build the House Design Lab 'Version 1' ResStock training tables.

Inputs  (from download_resstock.py):
  data/raw/resstock/baseline/<ST>_upgrade0.parquet
  data/raw/resstock/upgrades/AZ_upgrade<N>.parquet
Outputs:
  data/source/resstock_hot_sfd.parquet       one row per baseline home
  data/source/resstock_upgrades_AZ.parquet   one row per (home, upgrade), AZ hot SFD homes
  data/source/resstock_county_climate_amy2018.parquet  climate descriptors per county (from weather CSVs)
  data/source/resstock_build_stats.json      row counts used in the README

Filter (documented in data/README.md):
  * in.geometry_building_type_recs == 'Single-Family Detached'
  * in.ashrae_iecc_climate_zone_2004 in {1A, 2A, 2B, 3B}  (all are Building America Hot-Humid / Hot-Dry)
  * in.vacancy_status == 'Occupied'
  * in.hvac_cooling_type != 'None' and in.hvac_cooling_partial_space_conditioning == '100% Conditioned'
  * flag hot_core = False for coastal-mild California (CEC climate zones 1-7)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[2]
CACHE = PROJECT / "data" / "raw" / "resstock"
OUT = PROJECT / "data" / "source"
OUT.mkdir(parents=True, exist_ok=True)

STATES = ["AZ", "TX", "FL", "NV", "LA", "NM", "GA", "CA", "AL", "MS", "SC", "OK"]
HOT_ZONES = ["1A", "2A", "2B", "3B"]
UPGRADE_STATE = "AZ"
UPGRADES = [3, 11, 12, 13, 14, 15, 16, 17, 29, 30]
SINGLE_MEASURES = [3, 11, 12, 13, 14, 17, 29]  # used for 'biggest wins' ranking

KBTU_TO_KWH = 0.29307107
FT2_TO_M2 = 0.09290304
RIP_TO_RSI = 0.1761102  # R (ft2.F.h/Btu) -> RSI (m2.K/W)
UIP_TO_USI = 5.678263

RAW_KEEP = [
    "bldg_id",
    "weight",
    "in.state",
    "in.county",
    "in.county_name",
    "in.puma",
    "in.city",
    "in.ashrae_iecc_climate_zone_2004",
    "in.building_america_climate_zone",
    "in.cec_climate_zone",
    "in.weather_file_city",
    "in.weather_file_latitude",
    "in.weather_file_longitude",
    "in.sqft..ft2",
    "in.geometry_floor_area",
    "in.geometry_stories",
    "in.orientation",
    "in.window_areas",
    "in.windows",
    "in.insulation_wall",
    "in.geometry_wall_type",
    "in.geometry_wall_exterior_finish",
    "in.insulation_ceiling",
    "in.insulation_roof",
    "in.geometry_attic_type",
    "in.overhangs",
    "in.eaves",
    "in.infiltration",
    "in.air_leakage_to_outside_ach50",
    "in.geometry_foundation_type",
    "in.insulation_slab",
    "in.insulation_floor",
    "in.roof_material",
    "in.radiant_barrier",
    "in.hvac_cooling_type",
    "in.hvac_cooling_efficiency",
    "in.hvac_heating_efficiency",
    "in.hvac_heating_type_and_fuel",
    "in.heating_fuel",
    "in.cooling_setpoint",
    "in.cooling_setpoint_has_offset",
    "in.cooling_setpoint_offset_magnitude",
    "in.heating_setpoint",
    "in.duct_leakage_and_insulation",
    "in.duct_location",
    "in.geometry_garage",
    "in.vintage",
    "in.bedrooms",
    "in.occupants",
    "in.usage_level",
    "in.ceiling_fan",
    "in.misc_pool",
    "in.neighbors",
    "in.interior_shading",
    "in.hvac_cooling_partial_space_conditioning",
]
OUT_KEEP = {
    "out.electricity.cooling.energy_consumption..kwh": "cool_compressor_kwh",
    "out.electricity.cooling_fans_pumps.energy_consumption..kwh": "cool_fan_kwh",
    "out.load.cooling.energy_delivered..kbtu": "cool_load_kbtu",
    "out.load.cooling.peak..kbtu_per_hr": "cool_peak_load_kbtuh",
    "out.params.size_cooling_system_primary..kbtu_per_hr": "cool_design_capacity_kbtuh",
    "out.electricity.total.energy_consumption..kwh": "total_elec_kwh",
    "out.site_energy.total.energy_consumption..kwh": "site_energy_kwh",
    "out.qoi.electricity.maximum_daily_peak_summer..kw": "summer_peak_elec_kw",
    "out.unmet_hours.cooling..hr": "cool_unmet_hours",
    "out.utility_bills.total_bill..usd": "utility_bill_usd",
}

# Window U-factor (Btu/h.ft2.F) / SHGC from ResStock-HPXML enclosure_window.tsv (base window, no storm)
WINDOW_PROPS = {
    "Single, Clear, Metal": (1.16, 0.76),
    "Single, Clear, Non-metal": (0.84, 0.63),
    "Double, Clear, Metal, Air": (0.76, 0.67),
    "Double, Clear, Non-metal, Air": (0.49, 0.56),
    "Double, Low-E, Non-metal, Air, M-Gain": (0.38, 0.44),
    "Triple, Low-E, Non-metal, Air, L-Gain": (0.29, 0.26),
}
# Roof solar absorptance (OpenStudio-HPXML constructions.rb, colour x roof type)
ROOF_ABS = {
    "Composition Shingles": ("medium", 0.85),
    "Asphalt Shingles, Medium": ("medium", 0.85),
    "Wood Shingles": ("medium", 0.85),
    "Metal, Dark": ("dark", 0.90),
    "Slate": ("medium", 0.75),
    "Tile, Clay or Ceramic": ("medium", 0.75),
    "Tile, Concrete": ("medium", 0.75),
}
WALL_COLOR_ABS = {"light": 0.55, "medium": 0.70, "medium/dark": 0.80}
ORIENT_DEG = {
    "North": 0,
    "Northeast": 45,
    "East": 90,
    "Southeast": 135,
    "South": 180,
    "Southwest": 225,
    "West": 270,
    "Northwest": 315,
}


def _r_value(s: str) -> float:
    if not isinstance(s, str) or s in ("None",):
        return np.nan
    if "Uninsulated" in s:
        return 0.0
    m = re.search(r"R-(\d+)", s)
    return float(m.group(1)) if m else np.nan


def _num(s, pat=r"(\d+\.?\d*)"):
    if not isinstance(s, str):
        return np.nan
    m = re.search(pat, s)
    return float(m.group(1)) if m else np.nan


def window_props(s: str):
    storm = "Storm" in s
    base = s.replace(", Exterior Clear Storm", "")
    u, shgc = WINDOW_PROPS[base]
    if storm:  # OS-HPXML clear-storm adjustment (PNNL-24444)
        u = u - max(0.6435 * u - 0.1533, 0.0)
        shgc = shgc * 0.9
    return u, shgc


def cooling_seer(row) -> float:
    ce = row["in.hvac_cooling_efficiency"]
    if "SEER" in ce:
        return _num(ce, r"SEER2? (\d+\.?\d*)")
    if "EER" in ce:  # room AC: EER used as SEER-equivalent (approximation)
        return _num(ce, r"EER (\d+\.?\d*)")
    if "Heat Pump" in ce:
        return _num(row["in.hvac_heating_efficiency"], r"SEER2? (\d+\.?\d*)")
    return np.nan


def engineer(df: pd.DataFrame) -> pd.DataFrame:
    o = pd.DataFrame(index=df.index)
    o["bldg_id"] = df["bldg_id"].astype("int64")
    o["state"] = df["in.state"]
    o["county"] = df["in.county"]
    o["county_name"] = df["in.county_name"]
    o["puma"] = df["in.puma"]
    o["iecc_zone"] = df["in.ashrae_iecc_climate_zone_2004"]
    o["ba_climate_zone"] = df["in.building_america_climate_zone"]
    o["cec_zone"] = df["in.cec_climate_zone"]
    o["weather_city"] = df["in.weather_file_city"]
    o["lat"] = df["in.weather_file_latitude"].astype("float32")
    o["lon"] = df["in.weather_file_longitude"].astype("float32")
    cec = pd.to_numeric(df["in.cec_climate_zone"], errors="coerce")
    o["hot_core"] = ~((df["in.state"] == "CA") & cec.between(1, 7))
    o["sample_weight"] = df["weight"].astype("float32")

    # --- homeowner-decidable geometry / envelope
    o["floor_area_ft2"] = df["in.sqft..ft2"].astype("float32")
    o["floor_area_m2"] = (df["in.sqft..ft2"] * FT2_TO_M2).astype("float32")
    o["floor_area_bin"] = df["in.geometry_floor_area"]
    o["stories"] = pd.to_numeric(df["in.geometry_stories"], errors="coerce").astype("Int8")
    o["orientation"] = df["in.orientation"]
    deg = df["in.orientation"].map(ORIENT_DEG).astype("float32")
    o["orientation_deg"] = deg
    o["orient_sin"] = np.sin(np.radians(deg)).astype("float32")
    o["orient_cos"] = np.cos(np.radians(deg)).astype("float32")
    o["wwr"] = (df["in.window_areas"].str.extract(r"F(\d+)")[0].astype(float) / 100).astype("float32")
    o["window_type"] = df["in.windows"]
    o["window_panes"] = (
        df["in.windows"].str.split(",").str[0].map({"Single": 1, "Double": 2, "Triple": 3}).astype("Int8")
    )
    o["window_lowe"] = df["in.windows"].str.contains("Low-E")
    o["window_metal_frame"] = df["in.windows"].str.contains(", Metal")
    o["window_storm"] = df["in.windows"].str.contains("Storm")
    wp = df["in.windows"].map(window_props)
    o["window_u_ip"] = wp.str[0].astype("float32")
    o["window_u_si"] = (o["window_u_ip"] * UIP_TO_USI).astype("float32")
    o["window_shgc"] = wp.str[1].astype("float32")
    o["wall_type_raw"] = df["in.insulation_wall"]
    o["wall_structure"] = df["in.insulation_wall"].str.split(",").str[0]
    o["wall_cavity_r_ip"] = df["in.insulation_wall"].map(_r_value).astype("float32")
    o["wall_finish"] = df["in.geometry_wall_exterior_finish"]
    col = df["in.geometry_wall_exterior_finish"].str.split(", ").str[-1].str.lower()
    col = col.where(df["in.geometry_wall_exterior_finish"] != "None", "medium")
    o["wall_color"] = col
    o["wall_solar_abs"] = col.map(WALL_COLOR_ABS).astype("float32")
    o["attic_type"] = df["in.geometry_attic_type"]
    o["ceiling_insulation_raw"] = df["in.insulation_ceiling"]
    o["roof_insulation_raw"] = df["in.insulation_roof"]
    ceil_r = df["in.insulation_ceiling"].map(_r_value)
    roof_r = df["in.insulation_roof"].map(_r_value)
    finished = df["in.insulation_roof"].str.startswith("Finished")
    o["top_insulation_r_ip"] = np.where(finished, roof_r, ceil_r).astype("float32")
    o["top_insulation_location"] = np.where(finished, "roof_deck", "attic_floor")
    o["roof_material"] = df["in.roof_material"]
    o["roof_color"] = df["in.roof_material"].map(lambda s: ROOF_ABS[s][0])
    o["roof_solar_abs"] = df["in.roof_material"].map(lambda s: ROOF_ABS[s][1]).astype("float32")
    o["overhangs"] = df["in.overhangs"]
    o["eaves"] = df["in.eaves"]
    o["infiltration_ach50"] = df["in.infiltration"].map(_num).astype("float32")
    o["air_leakage_to_outside_ach50"] = df["in.air_leakage_to_outside_ach50"].astype("float32")
    o["foundation_type"] = df["in.geometry_foundation_type"]
    o["slab_insulation"] = df["in.insulation_slab"]
    o["floor_insulation"] = df["in.insulation_floor"]
    o["garage"] = df["in.geometry_garage"]

    # --- HVAC / operation (decidable at design or by occupant)
    o["cooling_type"] = df["in.hvac_cooling_type"]
    o["cooling_efficiency_raw"] = df["in.hvac_cooling_efficiency"]
    o["cooling_seer"] = df.apply(cooling_seer, axis=1).astype("float32")
    o["heating_type_fuel"] = df["in.hvac_heating_type_and_fuel"]
    o["cooling_setpoint_f"] = df["in.cooling_setpoint"].map(_num).astype("float32")
    o["cooling_setpoint_c"] = ((o["cooling_setpoint_f"] - 32) / 1.8).astype("float32")
    o["cooling_setpoint_has_offset"] = df["in.cooling_setpoint_has_offset"] == "Yes"
    o["cooling_setpoint_offset_f"] = df["in.cooling_setpoint_offset_magnitude"].map(_num).fillna(0).astype("float32")
    dl = df["in.duct_leakage_and_insulation"]
    o["duct_leakage_pct"] = dl.str.extract(r"(\d+)% Leakage")[0].astype(float).astype("float32")
    o["duct_insulation_r_ip"] = dl.map(lambda s: 0.0 if "Uninsulated" in s else _num(s, r"R-(\d+)")).astype("float32")
    o["duct_location"] = df["in.duct_location"]

    # --- context (not design choices, but needed as controls)
    o["vintage"] = df["in.vintage"]
    o["bedrooms"] = pd.to_numeric(df["in.bedrooms"], errors="coerce").astype("Int8")
    o["occupants"] = df["in.occupants"].str.replace("+", "", regex=False).astype(int).astype("Int8")
    o["usage_level"] = df["in.usage_level"]
    o["ceiling_fan"] = df["in.ceiling_fan"]
    o["has_pool"] = df["in.misc_pool"] == "Has Pool"
    o["neighbors"] = df["in.neighbors"]

    # --- targets
    for src, dst in OUT_KEEP.items():
        o[dst] = df[src].astype("float32")
    o["cool_elec_kwh"] = (o["cool_compressor_kwh"] + o["cool_fan_kwh"]).astype("float32")
    o["cool_elec_kwh_per_m2"] = (o["cool_elec_kwh"] / o["floor_area_m2"]).astype("float32")
    o["cool_load_kwh"] = (o["cool_load_kbtu"] * KBTU_TO_KWH).astype("float32")
    o["cool_load_kwh_per_m2"] = (o["cool_load_kwh"] / o["floor_area_m2"]).astype("float32")
    o["cool_peak_load_kw"] = (o["cool_peak_load_kbtuh"] * KBTU_TO_KWH).astype("float32")
    o["cool_peak_load_tons"] = (o["cool_peak_load_kbtuh"] / 12).astype("float32")
    o["cool_design_capacity_tons"] = (o["cool_design_capacity_kbtuh"] / 12).astype("float32")
    o["cool_share_of_elec"] = (o["cool_elec_kwh"] / o["total_elec_kwh"]).astype("float32")
    return o


def climate_stats(path: Path) -> dict:
    """Annual climate descriptors from one AMY2018 hourly county weather CSV.
    The same function can be applied to an Abu Dhabi EPW (converted to the same columns)
    so the surrogate sees numeric climate, not US place names."""
    w = pd.read_csv(path, parse_dates=["date_time"])
    t = w["Dry Bulb Temperature [°C]"]
    rh = w["Relative Humidity [%]"]
    ghi = w["Global Horizontal Radiation [W/m2]"]
    # humidity ratio (g/kg) via Magnus saturation pressure, sea-level pressure
    psat = 6.112 * np.exp(17.62 * t / (243.12 + t))  # hPa
    pv = rh / 100 * psat
    wg = 622 * pv / (1013.25 - pv)
    day = w["date_time"].dt.floor("D")
    tday = t.groupby(day).mean()
    jja = w["date_time"].dt.month.isin([6, 7, 8])
    return {
        "cdd18": float((tday - 18.3).clip(lower=0).sum()),  # degC-days, base 18.3 C (65 F)
        "hdd18": float((18.3 - tday).clip(lower=0).sum()),
        "cdh26": float((t - 26).clip(lower=0).sum()),  # degC-hours above 26 C
        "t_mean": float(t.mean()),
        "t_mean_jja": float(t[jja].mean()),
        "t_cool_design_0p4": float(t.quantile(0.996)),  # ~ASHRAE 0.4% cooling dry-bulb
        "w_mean_jja_gkg": float(wg[jja].mean()),  # summer moisture (latent load driver)
        "rh_mean_jja": float(rh[jja].mean()),
        "ghi_annual_kwh_m2": float(ghi.sum() / 1000),
        "wind_mean": float(w["Wind Speed [m/s]"].mean()),
    }


def county_climate(counties) -> pd.DataFrame:
    cache = OUT / "resstock_county_climate_amy2018.parquet"
    if cache.exists():
        cc = pd.read_parquet(cache)
        if set(counties) <= set(cc["county"]):
            return cc
    rows = []
    for c in sorted(counties):
        f = CACHE / "weather" / f"{c}_2018.csv"
        if f.exists():
            rows.append({"county": c, **climate_stats(f)})
    cc = pd.DataFrame(rows)
    cc.to_parquet(cache, index=False)
    return cc


def hot_sfd_mask(df: pd.DataFrame) -> pd.Series:
    return (
        (df["in.geometry_building_type_recs"] == "Single-Family Detached")
        & df["in.ashrae_iecc_climate_zone_2004"].isin(HOT_ZONES)
        & (df["in.vacancy_status"] == "Occupied")
        & (df["in.hvac_cooling_type"] != "None")
        & (df["in.hvac_cooling_partial_space_conditioning"] == "100% Conditioned")
    )


def main() -> int:
    stats = {"per_state": {}}
    parts = []
    filt_cols = ["in.geometry_building_type_recs", "in.vacancy_status"]
    for st in STATES:
        f = CACHE / "baseline" / f"{st}_upgrade0.parquet"
        df = pd.read_parquet(f, columns=list(dict.fromkeys(RAW_KEEP + filt_cols + list(OUT_KEEP))))
        n_all = len(df)
        n_sfd = int((df["in.geometry_building_type_recs"] == "Single-Family Detached").sum())
        m = hot_sfd_mask(df)
        stats["per_state"][st] = {
            "all_dwellings": n_all,
            "sfd": n_sfd,
            "hot_sfd_kept": int(m.sum()),
            "hot_core_kept": 0,
        }
        if m.sum() == 0:  # e.g. OK has no IECC 1A/2A/2B/3B counties
            continue
        sub = engineer(df[m].reset_index(drop=True))
        stats["per_state"][st]["hot_core_kept"] = int(sub["hot_core"].sum())
        parts.append(sub)
    hot = pd.concat(parts, ignore_index=True)
    # numeric climate descriptors per county (AMY2018 weather actually used in the simulations)
    cc = county_climate(hot["county"].astype(str).unique())
    hot["county"] = hot["county"].astype(str)
    hot = hot.merge(cc, on="county", how="left")
    stats["counties"] = int(hot["county"].nunique())
    stats["counties_missing_weather"] = int(hot["cdd18"].isna().groupby(hot["county"]).any().sum())
    for c in hot.columns:
        if hot[c].dtype == object or str(hot[c].dtype) == "str":
            hot[c] = hot[c].astype("category")
    # sanity checks
    assert hot["bldg_id"].is_unique, "bldg_id should be unique across states"
    assert hot["cool_elec_kwh"].notna().all()
    out_path = OUT / "resstock_hot_sfd.parquet"
    hot.to_parquet(out_path, index=False, compression="zstd")
    stats["hot_sfd_rows"] = len(hot)
    stats["hot_core_rows"] = int(hot["hot_core"].sum())
    stats["columns"] = len(hot.columns)
    stats["file_mb"] = round(out_path.stat().st_size / 1e6, 2)
    stats["target_summary"] = (
        hot[
            [
                "cool_elec_kwh",
                "cool_elec_kwh_per_m2",
                "cool_load_kwh",
                "cool_peak_load_tons",
                "cool_design_capacity_tons",
                "total_elec_kwh",
                "cool_share_of_elec",
            ]
        ]
        .describe()
        .round(2)
        .to_dict()
    )
    print(f"hot SFD rows: {len(hot):,}  -> {out_path} ({stats['file_mb']} MB)")

    # ---- upgrades (AZ)
    ids = set(hot.loc[hot["state"] == UPGRADE_STATE, "bldg_id"])
    base = pd.read_parquet(
        CACHE / "baseline" / f"{UPGRADE_STATE}_upgrade0.parquet", columns=["bldg_id"] + list(OUT_KEEP)
    )
    base = base[base["bldg_id"].isin(ids)].set_index("bldg_id")
    base_cool = (
        base["out.electricity.cooling.energy_consumption..kwh"]
        + base["out.electricity.cooling_fans_pumps.energy_consumption..kwh"]
    )
    rows = []
    stats["upgrades"] = {}
    for u in UPGRADES:
        f = CACHE / "upgrades" / f"{UPGRADE_STATE}_upgrade{u}.parquet"
        df = pd.read_parquet(f)
        df = df[df["bldg_id"].isin(ids)].set_index("bldg_id")
        upcols = [c for c in df.columns if c.startswith("upgrade.") and df[c].notna().any()]
        r = pd.DataFrame(index=df.index)
        r["upgrade"] = u
        r["upgrade_name"] = df["in.upgrade_name"]
        r["applicable"] = df["applicability"].astype(bool)
        r["single_measure"] = u in SINGLE_MEASURES
        cool = (
            df["out.electricity.cooling.energy_consumption..kwh"]
            + df["out.electricity.cooling_fans_pumps.energy_consumption..kwh"]
        )
        r["cool_elec_kwh"] = cool.astype("float32")
        r["cool_elec_kwh_base"] = base_cool.reindex(df.index).astype("float32")
        r["cool_elec_savings_kwh"] = (r["cool_elec_kwh_base"] - r["cool_elec_kwh"]).astype("float32")
        r["cool_elec_savings_pct"] = (r["cool_elec_savings_kwh"] / r["cool_elec_kwh_base"]).astype("float32")
        r["cool_load_kwh"] = (df["out.load.cooling.energy_delivered..kbtu"] * KBTU_TO_KWH).astype("float32")
        r["cool_peak_load_kw"] = (df["out.load.cooling.peak..kbtu_per_hr"] * KBTU_TO_KWH).astype("float32")
        r["cool_design_capacity_tons"] = (df["out.params.size_cooling_system_primary..kbtu_per_hr"] / 12).astype(
            "float32"
        )
        r["total_elec_kwh"] = df["out.electricity.total.energy_consumption..kwh"].astype("float32")
        r["total_elec_savings_kwh"] = (
            base["out.electricity.total.energy_consumption..kwh"].reindex(df.index) - r["total_elec_kwh"]
        ).astype("float32")
        r["utility_bill_savings_usd"] = (
            base["out.utility_bills.total_bill..usd"].reindex(df.index) - df["out.utility_bills.total_bill..usd"]
        ).astype("float32")
        for c in upcols:
            r[c.replace("upgrade.", "set_")] = df[c].astype("string")
        rows.append(r.reset_index())
        stats["upgrades"][u] = {
            "name": str(df["in.upgrade_name"].iloc[0]),
            "homes": int(len(df)),
            "applicable": int(r["applicable"].sum()),
            "median_cool_savings_pct_if_applicable": round(
                float(r.loc[r["applicable"], "cool_elec_savings_pct"].median()), 4
            ),
            "fields_changed": [c.replace("upgrade.", "") for c in upcols],
        }
    up = pd.concat(rows, ignore_index=True)
    for c in up.columns:
        if str(up[c].dtype) in ("object", "string", "str"):
            up[c] = up[c].astype("category")
    up_path = OUT / f"resstock_upgrades_{UPGRADE_STATE}.parquet"
    up.to_parquet(up_path, index=False, compression="zstd")
    stats["upgrade_rows"] = len(up)
    stats["upgrade_file_mb"] = round(up_path.stat().st_size / 1e6, 2)
    print(f"upgrade rows: {len(up):,} -> {up_path} ({stats['upgrade_file_mb']} MB)")
    (OUT / "resstock_build_stats.json").write_text(json.dumps(stats, indent=2, default=str))
    print(json.dumps(stats["per_state"], indent=1))
    print(json.dumps(stats["upgrades"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
