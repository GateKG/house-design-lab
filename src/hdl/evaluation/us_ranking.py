"""Target 3 on US homes: is the upgrade that truly cuts the most heat among the model's top 3?

Ground truth: NREL re-simulated 5,500 Arizona homes (ResStock 2025 Release 1) with each single
upgrade, so the true heat cut of every upgrade is known. The model has to rank the upgrades
without seeing those simulations.

Protocol: 5 folds over the Arizona homes. For each fold, a total-heat model with the same method
as the breakdown models (LightGBM, same settings) is trained on the 2025 Release 1 homes of the
other hot states plus the other Arizona folds, then predicts each held-out home before and after
every upgrade that applies to it. Same data release as the ground truth, so the weather year matches.
Comparison: a fixed order (the upgrades sorted by their median true cut in the training folds).
A more efficient air conditioner is left out: it changes the electricity, not the heat.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..models import metrics as M
from ..models.heat_model import PARAMS

NUMERIC_R1 = [
    "floor_area_m2", "stories", "orient_sin", "orient_cos", "wwr", "window_u_si", "window_shgc",
    "wall_cavity_r_ip", "wall_solar_abs", "top_insulation_r_ip", "roof_solar_abs", "infiltration_ach50",
    "duct_leakage_pct", "duct_insulation_r_ip", "cooling_setpoint_c", "cooling_setpoint_offset_f",
    "occupants", "bedrooms", "cdd18", "cdh26", "t_mean", "t_mean_jja", "t_cool_design_0p4",
    "w_mean_jja_gkg", "rh_mean_jja", "ghi_annual_kwh_m2", "wind_mean",
]  # fmt: skip
CATEGORICAL_R1 = [
    "garage", "wall_structure", "attic_type", "foundation_type", "slab_insulation", "floor_insulation",
    "cooling_type", "usage_level", "ceiling_fan", "duct_location", "window_type",
]  # fmt: skip
IP_TO_SI_U = 5.678
# ENERGY STAR window zones in ResStock: (U-factor in IP units, SHGC); ResStock option table enclosure_window.tsv
ENERGY_STAR = {
    "EnergyStar, Southern": (0.32, 0.23),
    "EnergyStar, South-Central": (0.28, 0.23),
    "EnergyStar, North-Central": (0.25, 0.40),
    "EnergyStar, Northern": (0.22, 0.17),
}
FOLDS = 5


def _encode(df: pd.DataFrame, categories: dict[str, list[str]]) -> pd.DataFrame:
    x = df[NUMERIC_R1].astype(float).copy()
    for c in CATEGORICAL_R1:
        codes = {v: i for i, v in enumerate(categories[c])}
        x[c] = df[c].astype(str).map(codes).astype(float)
    return x


def _pct(s: pd.Series) -> pd.Series:
    return s.astype(str).str.rstrip("%").astype(float) / 100.0


def apply_upgrade(base: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """Features of each home after its upgrade, from the settings NREL recorded for that run."""
    x = rows[["bldg_id", "upgrade"]].merge(base, on="bldg_id", how="left")
    r = rows.reset_index(drop=True)
    ach = x["infiltration_ach50"].to_numpy(float).copy()
    five = (r["set_infiltration"] == "5 ACH50").to_numpy()
    ach[five] = np.minimum(ach[five], 5.0)
    red = r["set_infiltration_reduction"].notna().to_numpy()
    ach[red] = ach[red] * (1.0 - _pct(r.loc[red, "set_infiltration_reduction"]).to_numpy())
    x["infiltration_ach50"] = ach
    ceil = r["set_insulation_ceiling"].notna().to_numpy()
    x.loc[ceil, "top_insulation_r_ip"] = (
        r.loc[ceil, "set_insulation_ceiling"].str.replace("R-", "").astype(float).values
    )
    wall = r["set_insulation_wall"].notna().to_numpy()
    x.loc[wall, "wall_cavity_r_ip"] = r.loc[wall, "set_insulation_wall"].str.extract(r"R-(\d+)")[0].astype(float).values
    duct = r["set_duct_leakage_and_insulation"].notna().to_numpy()
    parsed = r.loc[duct, "set_duct_leakage_and_insulation"].str.extract(r"(\d+)% Leakage.*R-(\d+)").astype(float)
    x.loc[duct, "duct_leakage_pct"] = parsed[0].values
    x.loc[duct, "duct_insulation_r_ip"] = parsed[1].values
    win = r["set_windows"].notna().to_numpy()
    uw = r.loc[win, "set_windows"].map(ENERGY_STAR)
    x.loc[win, "window_u_si"] = [u * IP_TO_SI_U for u, _ in uw]
    x.loc[win, "window_shgc"] = [s for _, s in uw]
    return x


def run(base_all: pd.DataFrame, upgrades: pd.DataFrame, log=print) -> dict:
    """Target 3 over five folds of Arizona homes: top-3 and top-1 hits of the model and of the fixed order."""
    import lightgbm as lgb

    base_all = base_all[base_all["cool_load_kwh"] > 0].reset_index(drop=True)
    categories = {c: sorted(base_all[c].astype(str).unique().tolist()) for c in CATEGORICAL_R1}
    az_ids = np.array(sorted(upgrades["bldg_id"].unique()))
    rng = np.random.default_rng(0)
    fold_of = dict(zip(rng.permutation(az_ids), np.arange(len(az_ids)) % FOLDS, strict=True))
    upgrades = upgrades.assign(fold=upgrades["bldg_id"].map(fold_of))
    hits, hits_fixed, top1, top1_fixed, kendall, n_cands = [], [], [], [], [], []
    for k in range(FOLDS):
        test_ids = set(upgrades.loc[upgrades.fold == k, "bldg_id"])
        train = base_all[~base_all["bldg_id"].isin(test_ids)]
        model = lgb.LGBMRegressor(**PARAMS, random_state=k)
        model.fit(_encode(train, categories), train["cool_load_kwh"].to_numpy(float))
        test_rows = upgrades[upgrades.fold == k].reset_index(drop=True)
        test_base = base_all[base_all["bldg_id"].isin(test_ids)]
        pred_base = pd.Series(model.predict(_encode(test_base, categories)), index=test_base["bldg_id"].to_numpy())
        after = apply_upgrade(test_base, test_rows)
        test_rows["pred_cut"] = pred_base.loc[test_rows["bldg_id"]].to_numpy() - model.predict(
            _encode(after, categories)
        )
        train_rows = upgrades[upgrades.fold != k]
        order = (train_rows["heat_cut"] / train_rows["heat_before"]).groupby(train_rows["upgrade"]).median()
        for _, g in test_rows.groupby("bldg_id"):
            if len(g) < 2:
                continue
            true_cut = dict(zip(g["upgrade"], g["heat_cut"], strict=True))
            pred_cut = dict(zip(g["upgrade"], g["pred_cut"], strict=True))
            fixed = {u: order.get(u, 0.0) for u in g["upgrade"]}
            hits.append(M.top_k_hit(true_cut, pred_cut, 3))
            hits_fixed.append(M.top_k_hit(true_cut, fixed, 3))
            top1.append(M.top_k_hit(true_cut, pred_cut, 1))
            top1_fixed.append(M.top_k_hit(true_cut, fixed, 1))
            n_cands.append(len(g))
            if len(g) >= 3:
                from scipy.stats import kendalltau

                kendall.append(kendalltau(list(true_cut.values()), [pred_cut[u] for u in true_cut]).statistic)
        log(f"  fold {k}: top-3 hit so far {np.mean(hits):.1%} (fixed order {np.mean(hits_fixed):.1%})")
    n = len(hits)
    return {
        "homes": n,
        "upgrades_per_home_mean": float(np.mean(n_cands)),
        "upgrades": {str(k): v for k, v in upgrades.groupby("upgrade")["upgrade_name"].first().items()},
        "target3_top3_hit": float(np.mean(hits)),
        "target3_top3_hit_ci95": M.wilson_interval(int(np.sum(hits)), n),
        "top1_hit": float(np.mean(top1)),
        "fixed_order_top3_hit": float(np.mean(hits_fixed)),
        "fixed_order_top1_hit": float(np.mean(top1_fixed)),
        "kendall_tau_mean": float(np.nanmean(kendall)),
    }
