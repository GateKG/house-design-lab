"""Train and evaluate the UAE heat model: a fast stand-in for EnergyPlus for UAE villas.

Training data: `data/uae_trainset/` (balanced villas). Test data: `data/uae_testset/` (realistic villas,
each with every single change), used once, for the final scores.
1. Hold out 20% of the training villas (each villa with all its change runs) as a validation set.
2. Tune LightGBM on the validation villas with a fixed budget, and give a challenger
   (scikit-learn HistGradientBoosting) the same budget, so the comparison is fair.
3. Learning curve on the validation villas, from 500 villas to all of them; and the effect of the
   before/after pairs (the same villas with and without their change runs).
4. Final model on all training villas; scored once on the test set (targets 1-3, by zone and shape).
5. Unseen shapes: retrain without one plan shape and score the test villas of that shape.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..models import metrics as M
from ..models.heat_model import PARAMS, HeatModel
from ..uae_model import CATEGORICAL, ELEMENTS, PEAK, TARGETS, TOTAL, numeric_inputs, villa_split
from .uae_scores import score

KW_PER_TON = 3.517  # one ton of refrigeration
LEARNING_SIZES = [500, 1_000, 2_000, 5_000, 10_000]
UNSEEN_SHAPES = ["courtyard", "h", "t", "z"]


def fit(df: pd.DataFrame, params: dict | None = None, seed: int = 0) -> HeatModel:
    model = HeatModel.for_data(
        df, seed, params, numeric=numeric_inputs(), categorical=CATEGORICAL, elements=TARGETS, total=TOTAL
    )
    return model.fit(df)


def predict(model: HeatModel, df: pd.DataFrame) -> pd.DataFrame:
    """Add the model's heat per element (kWh a year) and total to a copy of `df`."""
    out = df.copy()
    per_m2 = model.predict_elements(df)
    for e in ELEMENTS:
        out[f"pred_heat_{e}"] = per_m2[f"heat_{e}_m2"].to_numpy() * df["floor_area_m2"].to_numpy()
    out["pred_total"] = out[[f"pred_heat_{e}" for e in ELEMENTS]].sum(axis=1)
    return out


def scored(model: HeatModel, df: pd.DataFrame) -> dict:
    return score(predict(model, df), ELEMENTS)


def fit_peak(df: pd.DataFrame, like: HeatModel, params: dict | None = None, seed: int = 0) -> HeatModel:
    """The design-day peak cooling load per m2 (for AC sizing), on the same inputs and encoding as `like`."""
    model = HeatModel(
        like.numeric, like.categorical, like.categories, dict(params or like.params), seed, dict(like.ranges)
    )
    model.elements, model.total = [PEAK], PEAK
    rows = df[df[PEAK].notna()]
    return model.fit(rows)


def peak_scores(model: HeatModel, df: pd.DataFrame) -> dict:
    """Peak load (kW) on the base villas: CV(RMSE), bias, within 10%, and AC size in half-ton steps."""
    base = df[(df["change_id"] == "base") & df[PEAK].notna()]
    pred = model.predict_elements(base)[PEAK].to_numpy() * base["floor_area_m2"].to_numpy()
    true = base["peak_kw"].to_numpy()
    tons = lambda kw: np.ceil(kw / KW_PER_TON * 2) / 2  # noqa: E731 - AC sizes come in half-ton steps
    return (
        {"villas": int(len(base))}
        | M.regression(true, pred)
        | {
            "same_ac_size_half_ton": float(np.mean(tons(true) == tons(pred))),
            "ac_size_within_half_ton": float(np.mean(np.abs(tons(true) - tons(pred)) <= 0.5)),
        }
    )


def _headline(s: dict) -> dict:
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


def learning_curve(train: pd.DataFrame, val: pd.DataFrame, params: dict, sizes=LEARNING_SIZES, seed: int = 0):
    villas = np.array(sorted(train["villa_id"].unique()))
    rng = np.random.default_rng(seed)
    order = rng.permutation(villas)
    out = []
    for n in [s for s in sizes if s < len(villas)] + [len(villas)]:
        part = _villas(train, set(order[:n]))
        out.append({"train_villas": int(n), "train_runs": int(len(part))} | _headline(scored(fit(part, params), val)))
    return out


def pairs_effect(train: pd.DataFrame, val: pd.DataFrame, params: dict) -> dict:
    """The same training villas with and without their before/after change runs."""
    singles = train[train["change_id"] == "base"]
    return {
        "singles_only": {"train_runs": int(len(singles))} | _headline(scored(fit(singles, params), val)),
        "with_pairs": {"train_runs": int(len(train))} | _headline(scored(fit(train, params), val)),
    }


def unseen_shapes(train: pd.DataFrame, test: pd.DataFrame, params: dict, shapes=UNSEEN_SHAPES) -> dict:
    out = {}
    for shape in shapes:
        keep = train["shape"] != shape
        part = test[test["design"].map(lambda d, s=shape: d["shape"] == s)]
        if part.empty or keep.all():
            continue
        out[shape] = {"test_villas": int((part.change_id == "base").sum())} | _headline(
            scored(fit(train[keep], params), part)
        )
    return out


def _val_cv(model_predict, val: pd.DataFrame) -> float:
    base = val[val.change_id == "base"]
    return M.regression(base.heat_total, model_predict(base))["cv_rmse_pct"]


def tune(train: pd.DataFrame, val: pd.DataFrame, budget: int = 25, seed: int = 0) -> dict:
    """Same tuning budget for LightGBM and the challenger, judged on validation CV(RMSE) of the yearly heat."""
    import optuna
    from sklearn.ensemble import HistGradientBoostingRegressor

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    cols = numeric_inputs()

    def lgbm(trial):
        p = dict(PARAMS) | {
            "n_estimators": trial.suggest_int("n_estimators", 200, 900, step=100),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.15, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 15, 127, log=True),
            "min_child_samples": trial.suggest_int("min_child_samples", 5, 60),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 10.0, log=True),
        }
        model = fit(train, p)
        return _val_cv(lambda b: predict(model, b)["pred_total"].to_numpy(), val)

    def hgb(trial):
        est = HistGradientBoostingRegressor(
            max_iter=trial.suggest_int("max_iter", 200, 900, step=100),
            learning_rate=trial.suggest_float("learning_rate", 0.02, 0.15, log=True),
            max_leaf_nodes=trial.suggest_int("max_leaf_nodes", 15, 127, log=True),
            min_samples_leaf=trial.suggest_int("min_samples_leaf", 5, 60),
            l2_regularization=trial.suggest_float("l2_regularization", 1e-3, 10.0, log=True),
            random_state=seed,
        )
        est.fit(train[cols], train[TOTAL])
        return _val_cv(lambda b: est.predict(b[cols]) * b["floor_area_m2"].to_numpy(), val)

    results = {}
    for name, objective in (("lightgbm", lgbm), ("hist_gradient_boosting", hgb)):
        study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
        study.optimize(objective, n_trials=budget)
        results[name] = {"best_val_cv_rmse_pct": study.best_value, "best_params": study.best_params, "trials": budget}
    best = results["lightgbm"]["best_params"]
    results["chosen_params"] = dict(PARAMS) | best
    return results


def run(
    train_df: pd.DataFrame, test_df: pd.DataFrame | None, tune_budget: int = 0, log=print
) -> tuple[dict, HeatModel, HeatModel]:
    """Scores, the final heat model and the final peak-load model (both trained on every training villa)."""
    tr, va = villa_split(train_df)
    train, val = train_df.iloc[tr], train_df.iloc[va]
    log(f"training villas {train.villa_id.nunique():,} ({len(train):,} runs); validation {val.villa_id.nunique():,}")
    res: dict = {"train_villas": int(train.villa_id.nunique()), "val_villas": int(val.villa_id.nunique())}
    params = dict(PARAMS)
    if tune_budget:
        res["tuning"] = tune(train, val, tune_budget)
        params = res["tuning"]["chosen_params"]
        log(
            f"tuned: LightGBM {res['tuning']['lightgbm']['best_val_cv_rmse_pct']:.2f}% vs challenger "
            f"{res['tuning']['hist_gradient_boosting']['best_val_cv_rmse_pct']:.2f}% (validation CV(RMSE))"
        )
    res["params"] = params
    val_model = fit(train, params)
    res["validation"] = scored(val_model, val)
    log(f"validation: {_headline(res['validation'])}")
    res["peak"] = {"validation": peak_scores(fit_peak(train, val_model, params), val)}
    res["learning_curve"] = learning_curve(train, val, params)
    res["pairs_effect"] = pairs_effect(train, val, params)
    final = fit(train_df, params)
    final_peak = fit_peak(train_df, final, params)
    if test_df is not None:
        res["test"] = scored(final, test_df)
        log(f"test: {_headline(res['test'])}")
        res["peak"]["test"] = peak_scores(final_peak, test_df)
        log(f"peak load (AC size) on test villas: CV(RMSE) {res['peak']['test']['cv_rmse_pct']:.1f}%")
        res["unseen_shapes"] = unseen_shapes(train_df, test_df, params)
    return res, final, final_peak
