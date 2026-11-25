"""Targets 1 and 2 on US homes the models never saw (NREL ResStock, 53,038 hot-climate homes).

Protocol: five random 80/20 splits (seeds 0-4). Train on 80%, score the other 20%.
- Target 1, yearly heat within 10%: CV(RMSE) of total heat <= 10%. The share of homes whose own
  error is within 10% is reported too.
- Target 2, largest heat source right for 9 in 10 homes: accuracy of naming the element that lets
  in the most heat.
Baselines on the same splits: training mean; floor area only (linear); all inputs (linear); and
climate-zone average shares x the model's total (for the breakdown).
Two harder splits ask how the models cope with climates hotter than they saw: leave Arizona out;
and train on the cooler 80% of homes, test on the hottest 20% by cooling degree-days.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ..features import ELEMENTS, TARGET_TOTAL
from ..models import metrics as M
from ..models.heat_model import HeatModel

PARTS = [f"heat_{e}" for e in ELEMENTS]
SEEDS = [0, 1, 2, 3, 4]
MIN_TOTAL_FOR_SHARES = 2_000.0  # kWh a year; the 0.8% of homes below it barely need cooling


def random_split(n: int, seed: int, test_frac: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    """Train and test row positions for `n` rows, a random `test_frac` of them held out (both sorted)."""
    rng = np.random.default_rng(seed)
    order = rng.permutation(n)
    cut = int(round(n * test_frac))
    return np.sort(order[cut:]), np.sort(order[:cut])


def score(test: pd.DataFrame, pred_parts: pd.DataFrame, pred_total: np.ndarray) -> dict:
    """Targets 1 and 2 on the test homes, the error in the shares, and each element's RMSE as a % of the mean total."""
    out = {
        "target1_total": M.regression(test[TARGET_TOTAL], pred_total),
        "target2_largest_source": M.largest_source(test[PARTS], pred_parts),
        "share_error": M.share_error_pp(test[PARTS], pred_parts, MIN_TOTAL_FOR_SHARES),
    }
    out["per_element_rmse_pct_of_mean_total"] = {
        e: float(np.sqrt(np.mean((test[f"heat_{e}"] - pred_parts[f"heat_{e}"]) ** 2)) / test[TARGET_TOTAL].mean() * 100)
        for e in ELEMENTS
    }
    return out


def _linear_all(model: HeatModel):
    pre = ColumnTransformer(
        [
            ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), model.numeric),
            ("cat", OneHotEncoder(handle_unknown="ignore"), model.categorical),
        ]
    )
    return make_pipeline(pre, Ridge(alpha=1.0))


def baselines(train: pd.DataFrame, test: pd.DataFrame, model: HeatModel, model_total: np.ndarray) -> dict:
    """Baselines on the same split: the training mean, linear fits on floor area and on all inputs, climate-zone
    average shares scaled to the model's total, and always naming the most common largest source."""
    y = train[TARGET_TOTAL]
    out: dict[str, Any] = {"mean": M.regression(test[TARGET_TOTAL], np.full(len(test), y.mean()))}
    lin_area = LinearRegression().fit(train[["floor_area_m2"]], y)
    out["floor_area_linear"] = M.regression(test[TARGET_TOTAL], lin_area.predict(test[["floor_area_m2"]]))
    cols = model.numeric + model.categorical
    lin_all = _linear_all(model).fit(train[cols], y)
    out["all_inputs_linear"] = M.regression(test[TARGET_TOTAL], lin_all.predict(test[cols]))
    # breakdown baseline: average shares in the home's climate zone, scaled to the model's total
    zone_shares = M.shares(train[PARTS]).groupby(train["ba_climate_zone"]).mean()
    overall = M.shares(train[PARTS]).mean()
    sh = test[["ba_climate_zone"]].join(zone_shares, on="ba_climate_zone")[PARTS].fillna(overall)
    parts = sh.mul(model_total, axis=0)
    out["zone_average_shares"] = {
        "target2_largest_source": M.largest_source(test[PARTS], parts),
        "share_error": M.share_error_pp(test[PARTS], parts, MIN_TOTAL_FOR_SHARES),
    }
    majority = train[PARTS].idxmax(axis=1).mode().iloc[0]
    out["majority_class_accuracy"] = float((test[PARTS].idxmax(axis=1) == majority).mean())
    return out


def evaluate_split(df: pd.DataFrame, train_idx, test_idx, seed: int, with_baselines: bool = True) -> dict:
    """Train the model on one split and score it on the held-out homes (with the baselines unless turned off)."""
    train, test = df.iloc[train_idx], df.iloc[test_idx]
    model = HeatModel.for_data(train, seed=seed).fit(train)
    parts = model.predict_elements(test)
    total = parts.sum(axis=1).to_numpy()
    res = score(test, parts, total)
    direct = model.predict_direct_total(test)
    res["sum_vs_direct_total_median_gap_pct"] = float(np.median(np.abs(total - direct) / np.abs(direct)) * 100)
    res["n_train"], res["n_test"] = int(len(train)), int(len(test))
    if with_baselines:
        res["baselines"] = baselines(train, test, model, total)
    return res


def summarise(runs: list[dict]) -> dict:
    """Mean and standard deviation over the seeds of every headline score and baseline."""

    def pick(path):
        vals = []
        for r in runs:
            v = r
            for key in path:
                v = v[key]
            vals.append(v)
        return M.mean_std(vals)

    return {
        "target1_cv_rmse_pct": pick(["target1_total", "cv_rmse_pct"]),
        "target1_nmbe_pct": pick(["target1_total", "nmbe_pct"]),
        "target1_r2": pick(["target1_total", "r2"]),
        "target1_within_10pct": pick(["target1_total", "within_10pct"]),
        "target2_accuracy": pick(["target2_largest_source", "accuracy"]),
        "target2_macro_f1": pick(["target2_largest_source", "macro_f1"]),
        "share_error_mean_pp": pick(["share_error", "mean_pp"]),
        "share_error_p90_pp": pick(["share_error", "p90_pp"]),
        "baseline_mean_cv_rmse_pct": pick(["baselines", "mean", "cv_rmse_pct"]),
        "baseline_floor_area_cv_rmse_pct": pick(["baselines", "floor_area_linear", "cv_rmse_pct"]),
        "baseline_linear_cv_rmse_pct": pick(["baselines", "all_inputs_linear", "cv_rmse_pct"]),
        "baseline_zone_shares_target2_accuracy": pick(
            ["baselines", "zone_average_shares", "target2_largest_source", "accuracy"]
        ),
        "baseline_zone_shares_error_mean_pp": pick(["baselines", "zone_average_shares", "share_error", "mean_pp"]),
        "baseline_majority_class_accuracy": pick(["baselines", "majority_class_accuracy"]),
    }


def run(df: pd.DataFrame, log=print) -> dict:
    """Targets 1 and 2 on five random splits (seeds 0-4), summarised, and on the two harder splits."""
    runs = []
    for seed in SEEDS:
        tr, te = random_split(len(df), seed)
        r = evaluate_split(df, tr, te, seed)
        log(
            f"  seed {seed}: CV(RMSE) {r['target1_total']['cv_rmse_pct']:.2f}%, "
            f"largest source {r['target2_largest_source']['accuracy']:.1%}"
        )
        runs.append(r)
    harder = {}
    az = (df["state"] == "AZ").to_numpy()
    harder["leave_arizona_out"] = evaluate_split(df, np.where(~az)[0], np.where(az)[0], 0, with_baselines=False)
    hot = (df["tmy3_cdd18"] >= df["tmy3_cdd18"].quantile(0.8)).to_numpy()
    harder["hottest_20pct_unseen"] = evaluate_split(df, np.where(~hot)[0], np.where(hot)[0], 0, with_baselines=False)
    harder["hottest_20pct_unseen"]["cdd18_range_train"] = [
        float(df.loc[~hot, "tmy3_cdd18"].min()),
        float(df.loc[~hot, "tmy3_cdd18"].max()),
    ]
    harder["hottest_20pct_unseen"]["cdd18_range_test"] = [
        float(df.loc[hot, "tmy3_cdd18"].min()),
        float(df.loc[hot, "tmy3_cdd18"].max()),
    ]
    for name, r in harder.items():
        log(
            f"  {name}: CV(RMSE) {r['target1_total']['cv_rmse_pct']:.2f}%, "
            f"NMBE {r['target1_total']['nmbe_pct']:+.2f}%, largest source {r['target2_largest_source']['accuracy']:.1%}"
        )
    return {"summary": summarise(runs), "runs": runs, "harder_splits": harder}
