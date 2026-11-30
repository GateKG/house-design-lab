"""The UAE heat model: inputs (physics features of a villa design) and the training/test tables.

A shape's name alone does not generalise to shapes a model has seen little of, so each villa is
described by what drives its heat, per m2 of floor so villas of every size compare:
- glass facing each direction and its sun-exposed area (glass area x solar heat gain coefficient);
- opaque wall facing each direction and its sun exposure (wall area x solar absorptance);
- heat-loss coefficients (U x area) of glass, walls and roof; roof sun after any roof shade;
- air exchanged by leaks (volume x air changes per hour);
- plan compactness, number of blocks, floors, upper-floor size and roof room;
- the climate of the villa's location; plus the plan shape and location as labels.
Targets are heat per m2 of floor for each element and in total; predictions are scaled back to kWh.
"""

from __future__ import annotations

import concurrent.futures as cf
import math
import multiprocessing
from pathlib import Path

import numpy as np
import pandas as pd

from . import weather
from .constants import ORIENT_DECIMALS
from .design import FRONT_AZIMUTH, Design, option_values, physical
from .sim import spec
from .sim.testset import read_results

ELEMENTS = ["windows", "walls", "roof", "floor", "air", "indoor"]
TARGETS = [f"heat_{e}_m2" for e in ELEMENTS]
TOTAL = "heat_total_m2"
PEAK = "peak_kw_m2"  # cooling load at the hottest design hour (0.4% design day), kW per m2: sizes the AC
CLIMATE = ["tmy3_cdd18", "tmy3_cdh26", "tmy3_t_mean_jja", "tmy3_t_cool_design_0p4", "tmy3_w_mean_jja_gkg",
           "tmy3_rh_mean_jja", "tmy3_ghi_annual_kwh_m2", "tmy3_wind_mean"]  # fmt: skip
CATEGORICAL = ["shape", "location"]
SIDES = "NESW"


def design_features(design: Design) -> dict:
    """Model inputs for one villa design (the website computes the same in TypeScript)."""
    g = spec.features(design)
    p = physical(design)
    fa = g["floor_area_m2"]
    shade = option_values("roof_shade", design["roof_shade"])["cover_fraction"]
    deg = math.radians(FRONT_AZIMUTH[design["front_faces"]])
    row = {
        "floor_area_m2": fa,
        "floors": float(design["floors"]),
        "n_levels": float(g["n_levels"]),
        "upper_floor_share": design["upper_floor_pct"] / 100.0,
        "roof_room": 1.0 if design["roof_room"] == "yes" else 0.0,
        "n_blocks": float(g["n_rects"]),
        "envelope_to_floor": g["envelope_to_floor"],
        "relative_compactness": g["relative_compactness"],
        "surface_to_volume": g["surface_to_volume"],
        "footprint_bbox_fill": g["footprint_bbox_fill"],
        "ground_per_floor": g["footprint_m2"] / fa,
        "roof_per_floor": g["roof_area_m2"] / fa,
        "wall_per_floor": g["ext_wall_area_m2"] / fa,
        "glass_per_floor": g["window_area_m2"] / fa,
        "glass_u": p["glass_u"],
        "glass_shgc": p["glass_shgc"],
        "wall_u": p["wall_u"],
        "roof_u": p["roof_u"],
        "wall_absorptance": p["wall_absorptance"],
        "roof_absorptance": p["roof_absorptance"],
        "overhang_fraction": p["overhang_fraction"],
        "roof_shade_cover": shade,
        "ach": p["ach"],
        "ua_glass_per_floor": g["window_area_m2"] * p["glass_u"] / fa,
        "ua_wall_per_floor": (g["ext_wall_area_m2"] - g["window_area_m2"]) * p["wall_u"] / fa,
        "ua_roof_per_floor": g["roof_area_m2"] * p["roof_u"] / fa,
        "roof_sun_per_floor": g["roof_area_m2"] * p["roof_absorptance"] * (1.0 - shade) / fa,
        "air_volume_per_floor": g["volume_m3"] * p["ach"] / fa,
        "front_sin": round(math.sin(deg), ORIENT_DECIMALS) + 0.0,
        "front_cos": round(math.cos(deg), ORIENT_DECIMALS) + 0.0,
    }
    for o in SIDES:
        glass, wall = g[f"window_area_{o}_m2"], g[f"wall_area_{o}_m2"]
        row[f"glass_{o}_per_floor"] = glass / fa
        row[f"sun_glass_{o}_per_floor"] = glass * p["glass_shgc"] / fa
        row[f"wall_{o}_per_floor"] = (wall - glass) / fa
        row[f"sun_wall_{o}_per_floor"] = (wall - glass) * p["wall_absorptance"] / fa
    clim = weather.climate(design["location"])
    row.update({c: clim[c] for c in CLIMATE})
    row["shape"] = design["shape"]
    row["location"] = design["location"]
    return row


def numeric_inputs() -> list[str]:
    """Names of the numeric model inputs: every `design_features` key except the plan shape and location."""
    sample = design_features(_example())
    return [k for k in sample if k not in CATEGORICAL]


def _example() -> Design:
    from .design import defaults

    return defaults()


def true_elements(annual: dict) -> dict[str, float]:
    """EnergyPlus heat by element (kWh a year), in the six UAE groups (ducts run inside the cooled space)."""
    return {
        "windows": sum(annual[f"windows_{o}"] for o in SIDES),
        "walls": sum(annual[f"walls_{o}"] for o in SIDES),
        "roof": annual["roof"],
        "floor": annual["ground_floor"],
        "air": annual["infiltration_sensible"] + annual["infiltration_latent"],
        "indoor": annual["internal_total"] + annual["internal_mass"] + annual["interzone"] + annual["partition"],
    }


def _rows(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        row = {"run_id": r["run_id"], "villa_id": r["villa_id"], "change_id": r["change_id"] or "base"}
        row.update(design_features(r["design"]))
        fa = row["floor_area_m2"]
        elems = true_elements(r["annual_kwh"])
        for e in ELEMENTS:
            row[f"heat_{e}"] = elems[e]
            row[f"heat_{e}_m2"] = elems[e] / fa
        row["heat_total"] = r["cooling_kwh"]
        row[TOTAL] = r["cooling_kwh"] / fa
        peak = r.get("peak_kw_design_day")
        row["peak_kw"] = float("nan") if peak is None else peak
        row[PEAK] = row["peak_kw"] / fa
        out.append(row)
    return out


def load_table(results: Path, workers: int = 8) -> pd.DataFrame:
    """One row per quality-checked run: ids, design, inputs, heat per element (kWh and per m2), total."""
    recs = [r for r in read_results(results).values() if r.get("qa_passed")]
    designs = {r["run_id"]: r["design"] for r in recs}
    chunks = [recs[i : i + 500] for i in range(0, len(recs), 500)]
    rows: list[dict] = []
    if len(chunks) > 1 and workers > 1:
        # fresh worker processes on every system (Linux would otherwise fork this multi-threaded process)
        with cf.ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            for part in pool.map(_rows, chunks):
                rows += part
    else:
        for chunk in chunks:
            rows += _rows(chunk)
    df = pd.DataFrame(rows).sort_values("run_id").reset_index(drop=True)
    df["design"] = df["run_id"].map(designs)
    return df


def villa_split(df: pd.DataFrame, share: float = 0.2, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Hold out a share of villas (each with all its change runs) as a validation set."""
    villas = np.array(sorted(df["villa_id"].unique()))
    rng = np.random.default_rng(seed)
    held = set(rng.choice(villas, size=int(round(share * len(villas))), replace=False))
    is_val = df["villa_id"].isin(held).to_numpy()
    return np.where(~is_val)[0], np.where(is_val)[0]
