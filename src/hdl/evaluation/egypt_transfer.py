"""The Cairo test: does a model trained on Egyptian simulations carry over to UAE villas?

Source: Elbeltagi et al. (2024), 12,000 EnergyPlus runs of box-shaped homes in New Cairo weather
(`data/source/egypt_energy_consumption_dataset.xlsx`, CC BY 4.0). Its label, pEUI, is the year's total
site energy for heating, cooling, lights and appliances (kWh). We fit LightGBM to it, check it on
held-out Egyptian runs, then describe each UAE test villa in its terms (`egypt_inputs`) and compare with
our EnergyPlus results in the same unit: site energy = cooling heat / COP + lights and appliances.

What the Egyptian data cannot express is part of the answer: one weather file (no climate inputs),
uninsulated masonry only, glazing U-values of at most 1.2 W/m2K, box plans, and no inputs for colours,
window shading, roof shade or air-tightness.
"""

from __future__ import annotations

import math

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from .. import config
from ..design import physical
from ..models import metrics as M
from ..models.heat_model import PARAMS
from ..sim import geometry as geo
from ..sim import spec
from ..uae_model import load_table
from .uae_scores import ranking

SOURCE = config.DATA_DIR / "source" / "egypt_energy_consumption_dataset.xlsx"
INPUTS = [
    "Wall",
    "Roof",
    "S.O.G",
    "Length",
    "Depth",
    "Height",
    "Orientation",
    "South",
    "East",
    "Nourth",  # spelled so in the source file
    "West",
    "UValue",
    "SHGC",
    "VT",
    "Heating_SP",
    "Cooling_SP",
]
LABEL = "pEUI"
COP = 3.0  # the website's default AC efficiency (web/src/domain/money.ts)

# Our options in the dataset's codes. Its walls are 0 single brick 125 mm, 1 double brick 250 mm,
# 2 double brick with an air gap; roofs 0 slab 150 mm, 1 slab 200 mm. None is insulated, so our
# insulated walls and roofs map to its best option.
WALL_CODE = {"none": 1, "safat": 2, "estidama": 2}
ROOF_CODE = {"none": 0, "safat": 1, "estidama": 1}
HEATING_SP = 10.0  # middle of its 8-12 C range; heating hardly runs in either climate


def load() -> pd.DataFrame:
    """The Egyptian runs, from the first sheet of the source workbook (column names trimmed)."""
    df = pd.read_excel(SOURCE, sheet_name=0)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def other_kwh_per_m2() -> float:
    """Lights and appliances a year per m2, from the usage profile every UAE run uses."""
    u = spec.uae_usage()
    lights = u["lighting_w_m2"] * sum(u["hourly"]["lighting"])
    equipment = u["equipment_w_m2"] * sum(u["hourly"]["equipment"])
    return (lights + equipment) * 365 / 1000


def site_energy(heat_kwh, floor_area_m2, cop: float = COP):
    """Site electricity a year: the AC removing the cooling heat, plus lights and appliances."""
    return np.asarray(heat_kwh, float) / cop + np.asarray(floor_area_m2, float) * other_kwh_per_m2()


def egypt_inputs(design: dict) -> dict:
    """One UAE villa as a box in the Egyptian dataset's terms.

    The box has the villa's ground-floor area, with the east-west to north-south proportion of its outside
    walls, and is as tall as its floors. Window shares are given per true direction (Orientation 0).
    """
    params = spec.massing_params(design)
    ground = geo.make_shape(params["family"], params["footprint_m2"], **params.get("shape_kw", {}))
    footprint = sum(r.area for r in ground)
    g = spec.features(design)
    ew = g["wall_area_S_m2"] + g["wall_area_N_m2"]
    ns = g["wall_area_E_m2"] + g["wall_area_W_m2"]
    ratio = ew / ns if ns > 0 else 1.0
    p = physical(design)
    wall = {o: g[f"wall_area_{o}_m2"] for o in "NESW"}
    wwr = {o: (g[f"window_area_{o}_m2"] / wall[o] if wall[o] > 0 else 0.0) for o in "NESW"}
    return {
        "Wall": WALL_CODE[design["walls"]],
        "Roof": ROOF_CODE[design["roof"]],
        "S.O.G": 0,
        "Length": math.sqrt(footprint * ratio),
        "Depth": math.sqrt(footprint / ratio),
        "Height": spec.FLOOR_HEIGHT_M * design["floors"],
        "Orientation": 0.0,
        "South": wwr["S"],
        "East": wwr["E"],
        "Nourth": wwr["N"],
        "West": wwr["W"],
        "UValue": p["glass_u"],
        "SHGC": p["glass_shgc"],
        "VT": p["glass_vt"],
        "Heating_SP": HEATING_SP,
        "Cooling_SP": float(spec.uae_usage()["cooling_setpoint_c"]),
    }


def fit(df: pd.DataFrame, seed: int = 0) -> lgb.LGBMRegressor:
    """LightGBM with the US model's settings, fitted to predict pEUI (kWh a year) from the Egyptian inputs."""
    return lgb.LGBMRegressor(**(PARAMS | {"random_state": seed, "verbose": -1})).fit(df[INPUTS], df[LABEL])


def home_check(df: pd.DataFrame, seed: int = 0, share: float = 0.2) -> dict:
    """How good the model is on Egyptian runs it did not see (its home ground)."""
    rng = np.random.default_rng(seed)
    test = rng.random(len(df)) < share
    model = fit(df[~test], seed)
    return {"test_runs": int(test.sum())} | M.regression(df.loc[test, LABEL], model.predict(df.loc[test, INPUTS]))


def compare(df: pd.DataFrame, predict, source: pd.DataFrame) -> dict:
    """Score Egyptian-model predictions against our EnergyPlus runs (one row per run in `df`)."""
    x = pd.DataFrame([egypt_inputs(d) for d in df["design"]])[INPUTS]
    out = df[["villa_id", "change_id", "location"]].copy()
    out["true_site"] = site_energy(df["heat_total"], df["floor_area_m2"])
    out["pred_site"] = np.asarray(predict(x), float)
    base = out["change_id"].eq("base").to_numpy()
    b = out[base]
    res: dict = {"villas": int(base.sum())}
    res["level"] = M.regression(b.true_site, b.pred_site) | {
        "spearman": float(spearmanr(b.true_site, b.pred_site).statistic),
        "true_kwh_per_m2_median": float((b.true_site / df.loc[base, "floor_area_m2"]).median()),
        "pred_kwh_per_m2_median": float((b.pred_site / df.loc[base, "floor_area_m2"]).median()),
    }
    res["by_zone"] = {
        z: {
            "villas": int(len(g)),
            "true_mean_kwh": float(g.true_site.mean()),
            "pred_mean_kwh": float(g.pred_site.mean()),
        }
        for z, g in b.groupby("location")
    }
    res["ranking"] = ranking(out.rename(columns={"true_site": "heat_total", "pred_site": "pred_total"}))

    lo, hi = source[INPUTS].min(), source[INPUTS].max()
    outside = (x.lt(lo) | x.gt(hi))[base]
    res["villas_with_inputs_outside_training"] = float(outside.any(axis=1).mean())
    res["inputs_outside_share"] = {c: float(outside[c].mean()) for c in INPUTS if outside[c].any()}

    # changes the Egyptian inputs cannot see: the villa's description does not move at all
    key = x.round(9).astype(str).agg("|".join, axis=1)
    base_key = key[base].set_axis(out.loc[base, "villa_id"])
    same = key.to_numpy() == out["villa_id"].map(base_key).to_numpy()
    changes = ~base
    res["change_runs_invisible_to_it"] = float(same[changes].mean())
    by_change = pd.Series(same[changes], index=out.loc[changes, "change_id"])
    res["invisible_by_change"] = {cid: float(s.mean()) for cid, s in by_change.groupby(level=0)}
    return res


def run(results_path, seed: int = 0) -> dict:
    """The Cairo test: the model's score on held-out Egyptian runs, then its scores on the UAE test villas."""
    source = load()
    res = {"source_runs": int(len(source)), "home_check": home_check(source, seed)}
    model = fit(source, seed)
    return res | compare(load_table(results_path), model.predict, source)
