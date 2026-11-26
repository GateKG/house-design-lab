"""Train the UAE heat model and evaluate it on validation villas.

The test villas are never used here: `hdl score-uae-model` scores the shipped ONNX files on them
(uae_model_test.py), and `hdl evaluate-unseen-shapes` holds out one plan shape at a time.

Training data: `data/uae_trainset/` (20,000 balanced villas; 2,840 of them also with every single change).
1. 20% of the training villas, each with all its change runs, are held out as validation villas.
2. `hdl tune-uae-model`: LightGBM and a challenger (scikit-learn HistGradientBoosting) get the same budget of
   tuning trials, judged on the validation villas' yearly heat. Both get the same inputs and the same targets
   (heat per m2 of each element, summed into the total), with no early stopping. Plan shape and location are
   number codes (models/encoding.py); HistGradientBoosting is told they are categories, LightGBM splits them
   as numbers, as the shipped model does. The chosen LightGBM settings are written to configs/uae_model.json.
3. `hdl train-uae-model` reads that file: validation scores; a learning curve from 500 villas to all of them;
   the effect of the before/after pairs (the same villas with and without their change runs); the sum of the
   element models against one model of the total; then the final model on every training villa, its ONNX
   export and the release check (models/export.py).
LightGBM runs deterministically (fixed seed and thread count from the config), so training again from the same
commit and data reproduces the model files exactly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .. import config, weather
from ..constants import ac_tons
from ..models import metrics as M
from ..models.heat_model import HeatModel
from ..uae_model import CATEGORICAL, ELEMENTS, PEAK, TARGETS, TOTAL, design_features, numeric_inputs, villa_split
from .uae_scores import score

CONFIG_FILE = config.ROOT / "configs" / "uae_model.json"
LEARNING_SIZES = [500, 1_000, 2_000, 5_000, 10_000]
UNSEEN_SHAPES = ["courtyard", "h", "t", "z"]
PARITY_LIMIT = 0.01  # kWh per m2 a year: largest allowed gap between an ONNX file and Python
PEAK_PARITY_LIMIT = 1e-4  # kW per m2 (0.1 W per m2)


def load_config(path: Path = CONFIG_FILE) -> dict:
    """The training settings: LightGBM hyperparameters (chosen by tuning), seed, and the validation split."""
    return json.loads(path.read_text(encoding="utf-8"))


def fit(df: pd.DataFrame, params: dict, seed: int = 0, targets: list[str] | None = None) -> HeatModel:
    """The UAE heat model (heat per m2) fitted to `df`: every element and the direct total, or only `targets`."""
    model = HeatModel.for_data(
        df, seed, params, numeric=numeric_inputs(), categorical=CATEGORICAL, elements=TARGETS, total=TOTAL
    )
    return model.fit(df, targets)


def predict(model: HeatModel, df: pd.DataFrame) -> pd.DataFrame:
    """Add the model's heat per element (kWh a year) and total to a copy of `df`."""
    out = df.copy()
    per_m2 = model.predict_elements(df)
    for e in ELEMENTS:
        out[f"pred_heat_{e}"] = per_m2[f"heat_{e}_m2"].to_numpy() * df["floor_area_m2"].to_numpy()
    out["pred_total"] = out[[f"pred_heat_{e}" for e in ELEMENTS]].sum(axis=1)
    return out


def scored(model: HeatModel, df: pd.DataFrame) -> dict:
    """All scores (`uae_scores.score`) of the model's predictions for the runs in `df`."""
    return score(predict(model, df), ELEMENTS)


def fit_peak(df: pd.DataFrame, like: HeatModel, params: dict | None = None, seed: int = 0) -> HeatModel:
    """The design-day peak cooling load per m2 (for AC sizing), on the same inputs and encoding as `like`."""
    model = HeatModel(
        like.numeric, like.categorical, like.categories, dict(params or like.params), seed, dict(like.ranges)
    )
    model.elements, model.total = [PEAK], PEAK
    rows = df[df[PEAK].notna()]
    return model.fit(rows)


def peak_scores(true_kw, pred_kw) -> dict:
    """Peak cooling load (kW) on base villas: CV(RMSE), bias, within 10%, and the AC size in half-ton steps."""
    true_kw, pred_kw = np.asarray(true_kw, float), np.asarray(pred_kw, float)
    true_tons = np.array([ac_tons(k) for k in true_kw])
    pred_tons = np.array([ac_tons(k) for k in pred_kw])
    return (
        {"villas": int(len(true_kw))}
        | M.regression(true_kw, pred_kw)
        | {
            "same_ac_size_half_ton": float(np.mean(true_tons == pred_tons)),
            "ac_size_within_half_ton": float(np.mean(np.abs(true_tons - pred_tons) <= 0.5)),
        }
    )


def model_peak_scores(model: HeatModel, df: pd.DataFrame) -> dict:
    """Peak-load scores (kW) of a peak model on the base villas in `df` that have a design-day peak."""
    base = df[(df["change_id"] == "base") & df[PEAK].notna()]
    pred = model.predict_elements(base)[PEAK].to_numpy() * base["floor_area_m2"].to_numpy()
    return peak_scores(base["peak_kw"], pred)


def headline(s: dict) -> dict:
    """Headline numbers of a score: CV(RMSE) %, share within 10%, largest-source accuracy, top-3 and top-1 hits."""
    t3 = s.get("target3", {})
    return {
        "villas": s["villas"],
        "cv_rmse_pct": s["target1_total"]["cv_rmse_pct"],
        "within_10pct": s["target1_total"]["within_10pct"],
        "largest_source_accuracy": s["target2_largest_source"]["accuracy"],
        "top3_hit": t3.get("target3_top3_hit"),
        "top1_hit": t3.get("top1_hit"),
    }


def _villas(df: pd.DataFrame, villas: set) -> pd.DataFrame:
    return df[df["villa_id"].isin(villas)]


def learning_curve(train: pd.DataFrame, val: pd.DataFrame, params: dict, seed: int = 0, sizes=LEARNING_SIZES):
    """Validation headline scores of models trained on growing random sets of training villas, up to all."""
    villas = np.array(sorted(train["villa_id"].unique()))
    order = np.random.default_rng(seed).permutation(villas)
    out = []
    for n in [s for s in sizes if s < len(villas)] + [len(villas)]:
        part = _villas(train, set(order[:n]))
        model = fit(part, params, seed, TARGETS)
        out.append({"train_villas": int(n), "train_runs": int(len(part))} | headline(scored(model, val)))
    return out


def pairs_effect(train: pd.DataFrame, val: pd.DataFrame, params: dict, seed: int = 0) -> dict:
    """The same training villas with and without their before/after change runs."""
    singles = train[train["change_id"] == "base"]
    return {
        "singles_only": {"train_runs": int(len(singles))} | headline(scored(fit(singles, params, seed, TARGETS), val)),
        "with_pairs": {"train_runs": int(len(train))} | headline(scored(fit(train, params, seed, TARGETS), val)),
    }


def sum_vs_direct_total(model: HeatModel, val: pd.DataFrame) -> dict:
    """Validation CV(RMSE) of the yearly heat: the sum of the element models (what ships) against one model of
    the total trained on the same inputs, with the same learner and settings."""
    base = val[val.change_id == "base"]
    area = base["floor_area_m2"].to_numpy()
    summed = model.predict_total(base) * area
    direct = model.predict_direct_total(base) * area
    return {
        "villas": int(len(base)),
        "sum_of_elements": M.regression(base.heat_total, summed),
        "direct_total": M.regression(base.heat_total, direct),
    }


def _val_cv(pred_total_kwh: np.ndarray, val_base: pd.DataFrame) -> float:
    return M.regression(val_base.heat_total, pred_total_kwh)["cv_rmse_pct"]


def tune(train: pd.DataFrame, val: pd.DataFrame, trials: int, base_params: dict, seed: int = 0) -> dict:
    """The same budget of Optuna trials for LightGBM and HistGradientBoosting, judged on the validation
    villas' yearly heat (CV(RMSE) of the summed elements). Same inputs and targets for both."""
    import optuna
    from sklearn.ensemble import HistGradientBoostingRegressor

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    like = HeatModel.for_data(train, seed, base_params, numeric=numeric_inputs(), categorical=CATEGORICAL)
    x_train, val_base = like.encode(train), val[val.change_id == "base"]
    x_val, area = like.encode(val_base), val_base["floor_area_m2"].to_numpy()
    is_cat = np.array([c in like.categorical for c in like.inputs])
    threads = int(base_params.get("n_jobs", 1))

    def lgbm(trial) -> float:
        p = dict(base_params) | {
            "n_estimators": trial.suggest_int("n_estimators", 200, 900, step=100),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.15, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 15, 127, log=True),
            "min_child_samples": trial.suggest_int("min_child_samples", 5, 60),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 10.0, log=True),
        }
        model = fit(train, p, seed, TARGETS)
        return _val_cv(model.predict_total(val_base) * area, val_base)

    def hgb(trial) -> float:
        settings = {
            "max_iter": trial.suggest_int("max_iter", 200, 900, step=100),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.15, log=True),
            "max_leaf_nodes": trial.suggest_int("max_leaf_nodes", 15, 127, log=True),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 5, 60),
            "l2_regularization": trial.suggest_float("l2_regularization", 1e-3, 10.0, log=True),
        }
        total = np.zeros(len(val_base))
        for target in TARGETS:
            est = HistGradientBoostingRegressor(
                **settings, categorical_features=is_cat, early_stopping=False, random_state=seed
            )
            est.fit(x_train, train[target].to_numpy(float))
            total += est.predict(x_val)
        return _val_cv(total * area, val_base)

    from threadpoolctl import threadpool_limits

    results: dict[str, Any] = {}
    for name, objective in (("lightgbm", lgbm), ("hist_gradient_boosting", hgb)):
        study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
        with threadpool_limits(limits=threads):  # the same number of threads for both methods
            study.optimize(objective, n_trials=trials)
        results[name] = {"best_val_cv_rmse_pct": study.best_value, "best_params": study.best_params, "trials": trials}
    results["chosen_params"] = dict(base_params) | results["lightgbm"]["best_params"]
    return results


def train_and_validate(train_df: pd.DataFrame, cfg: dict, log=print) -> tuple[dict, HeatModel, HeatModel]:
    """Validation scores, learning curve, pairs effect and sum-versus-total on the validation villas; then the
    final heat model and peak-load model on every training villa."""
    params, seed = dict(cfg["lightgbm"]), int(cfg["seed"])
    tr, va = villa_split(train_df, cfg["validation"]["share"], cfg["validation"]["seed"])
    train, val = train_df.iloc[tr], train_df.iloc[va]
    log(f"training villas {train.villa_id.nunique():,} ({len(train):,} runs); validation {val.villa_id.nunique():,}")
    res: dict = {
        "train_villas": int(train.villa_id.nunique()),
        "train_runs": int(len(train)),
        "val_villas": int(val.villa_id.nunique()),
        "val_runs": int(len(val)),
        "config": cfg,
    }
    val_model = fit(train, params, seed)
    res["validation"] = scored(val_model, val)
    log(f"validation: {headline(res['validation'])}")
    res["sum_vs_direct_total"] = sum_vs_direct_total(val_model, val)
    res["peak"] = {"validation": model_peak_scores(fit_peak(train, val_model, params, seed), val)}
    res["learning_curve"] = learning_curve(train, val, params, seed)
    res["pairs_effect"] = pairs_effect(train, val, params, seed)
    final = fit(train_df, params, seed)
    final_peak = fit_peak(train_df, final, params, seed)
    return res, final, final_peak


def golden_designs() -> list[dict]:
    """The designs whose Python predictions every runtime must reproduce (golden_cases.json)."""
    from ..design import defaults
    from ..sim.testset import sample_designs

    designs = [defaults()] + sample_designs(30, seed=11, minimum_per_zone=0, mode="balanced")
    return [d for d in designs if weather.available(d["location"])]


def release(model: HeatModel, peak: HeatModel, train_df: pd.DataFrame, folder: Path, extra: dict) -> dict:
    """Save the models, export the ONNX files the website and the API run, write the golden cases and input
    encoding, and run the release check on every training row and golden case. Returns parity.json."""
    from ..models.export import export_onnx, golden_expected, golden_inputs, record_release, release_check, write_json

    model.save(folder)
    peak.save(folder / "peak")
    files = list(export_onnx(model, folder, model.elements).values()) + list(export_onnx(peak, folder, [PEAK]).values())
    designs = golden_designs()
    rows = pd.DataFrame([design_features(d) for d in designs])
    expected = golden_expected(model, rows, model.elements)
    expected_peak = golden_expected(peak, rows, [PEAK])
    cases = [
        {
            "design": d,
            "inputs": inputs,
            "expected_per_m2": exp,
            "floor_area_m2": float(rows["floor_area_m2"].iloc[i]),
            "expected_peak_kw_m2": exp_peak[PEAK],
        }
        for i, (d, inputs, exp, exp_peak) in enumerate(
            zip(designs, golden_inputs(model, rows), expected, expected_peak, strict=True)
        )
    ]
    write_json(folder / "golden_cases.json", {"cases": cases})
    write_json(
        folder / "inputs.json",
        {
            "inputs": model.inputs,
            "categories": model.categories,
            "ranges": model.ranges,
            "elements": model.elements,
            "per_m2": True,
            "peak": PEAK,
        },
    )
    check = pd.concat([train_df, rows], ignore_index=True)
    heat = release_check(model, folder, check, model.elements, PARITY_LIMIT)
    peak_check = release_check(peak, folder, check, [PEAK], PEAK_PARITY_LIMIT)
    parity = {
        "rows_checked": heat["rows_checked"],
        "parity_max_gap_kwh_per_m2": heat["max_gap"],
        "limit": PARITY_LIMIT,
        "peak_max_gap_kw_per_m2": peak_check["max_gap"][PEAK],
        "peak_limit": PEAK_PARITY_LIMIT,
        "passed": heat["passed"] and peak_check["passed"],
    }
    write_json(folder / "parity.json", parity)
    parity["release"] = record_release(folder, files, extra)
    return parity


def villas_of_shape(runs: pd.DataFrame, shape: str) -> pd.DataFrame:
    """Every run of the villas whose own plan (their base run) has `shape`, change runs included, also the
    change that rebuilds the plan as a compact box (its run has another shape, but it is one of that villa's
    options and can be its best change)."""
    base = runs[runs.change_id == "base"]
    villas = set(base.villa_id[base["design"].map(lambda d: d["shape"] == shape)])
    return runs[runs.villa_id.isin(villas)]


def unseen_shapes(train: pd.DataFrame, test: pd.DataFrame, params: dict, seed: int = 0, shapes=UNSEEN_SHAPES) -> dict:
    """Retrain without one plan shape and score the test villas of that shape, each with all its change runs
    (with bootstrap intervals)."""
    out = {}
    for shape in shapes:
        keep = train["shape"] != shape
        part = villas_of_shape(test, shape)
        if part.empty or keep.all():
            continue
        s = score(predict(fit(train[keep], params, seed, TARGETS), part), ELEMENTS, intervals=True)
        villas = int((part.change_id == "base").sum())
        out[shape] = {"test_villas": villas} | headline(s) | {"bootstrap": s["bootstrap"]}
    return out
