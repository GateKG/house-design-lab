"""Score the shipped UAE model files on the test villas, without training anything (`hdl score-uae-model`).

The ONNX files in models/uae_heat are the ones the website and the API run. Before scoring, their SHA-256 must
match the release record in models/uae_heat/model.json, so the scores belong to exactly those files. The test
villas (data/uae_testset/: 925 villas whose region, age, plan shape and size follow the UAE stock, each with every
single change) are never used to train, tune or choose a model; they are scored once per model release.

Two simple baselines show what the model adds, both fitted on the training villas only:
- region average: each region's mean heat per m2 of floor (per element), times the villa's floor area;
- linear: a ridge regression per element on the same inputs (numbers standardised, shape and location one-hot).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..models.export import sha256
from ..models.onnx_model import OnnxModel
from ..uae_model import CATEGORICAL, ELEMENTS, PEAK, TARGETS, numeric_inputs
from .uae_model_eval import headline, peak_scores
from .uae_scores import score


def verify_files(folder: Path) -> dict[str, str]:
    """The release record's SHA-256 of every shipped ONNX file; raises if any file differs from it."""
    meta = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    recorded = meta.get("release", {}).get("onnx_sha256")
    if not recorded:
        raise ValueError(f"{folder / 'model.json'} has no release record; run `hdl train-uae-model`")
    changed = sorted(name for name, digest in recorded.items() if sha256(folder / name) != digest)
    if changed:
        raise ValueError(f"these files differ from the release record in model.json: {', '.join(changed)}")
    return recorded


def predict_test(model: OnnxModel, df: pd.DataFrame) -> pd.DataFrame:
    """Add the shipped model's heat per element and in total (kWh a year), and its peak load (kW)."""
    out = df.copy()
    area = df["floor_area_m2"].to_numpy()
    per_m2 = model.predict(df)
    for e in ELEMENTS:
        out[f"pred_heat_{e}"] = per_m2[f"heat_{e}_m2"].to_numpy() * area
    out["pred_total"] = out[[f"pred_heat_{e}" for e in ELEMENTS]].sum(axis=1)
    if model.peak:
        out["pred_peak_kw"] = model.predict(df, [model.peak])[model.peak].to_numpy() * area
    return out


def peak_test_scores(pred: pd.DataFrame) -> dict:
    """Peak-load scores (kW) on the base test villas with a design-day peak, from `predict_test` output."""
    base = pred[(pred["change_id"] == "base") & pred[PEAK].notna()]
    return peak_scores(base["peak_kw"], base["pred_peak_kw"])


def element_sum_offset_pct(df: pd.DataFrame) -> float:
    """How far EnergyPlus's heat by element, summed, sits above the heat its air conditioner removes (mean over
    the base villas, %). The model learns the elements, so its total inherits this offset as a small bias."""
    base = df[df.change_id == "base"]
    summed = base[[f"heat_{e}" for e in ELEMENTS]].sum(axis=1)
    return float(100 * ((summed - base["heat_total"]) / base["heat_total"]).mean())


def _with_predictions(df: pd.DataFrame, per_m2: dict[str, np.ndarray]) -> pd.DataFrame:
    out = df.copy()
    area = df["floor_area_m2"].to_numpy()
    for e in ELEMENTS:
        out[f"pred_heat_{e}"] = per_m2[f"heat_{e}_m2"] * area
    out["pred_total"] = out[[f"pred_heat_{e}" for e in ELEMENTS]].sum(axis=1)
    return out


def baselines(train: pd.DataFrame, test: pd.DataFrame) -> dict:
    """Headline scores of the two simple baselines on the test villas (see the module docstring)."""
    from sklearn.compose import ColumnTransformer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    base = train[train.change_id == "base"]
    means = base.groupby("location")[TARGETS].mean()
    region = {t: test["location"].map(means[t]).to_numpy() for t in TARGETS}
    cols = numeric_inputs() + CATEGORICAL
    prep = ColumnTransformer(
        [("num", StandardScaler(), numeric_inputs()), ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL)]
    )
    linear = {}
    for t in TARGETS:
        est = make_pipeline(prep, Ridge(alpha=1.0)).fit(train[cols], train[t])
        linear[t] = est.predict(test[cols])
    out = {}
    for name, per_m2 in (("region_average", region), ("linear", linear)):
        s = score(_with_predictions(test, per_m2), ELEMENTS)
        out[name] = headline(s) | {"nmbe_pct": s["target1_total"]["nmbe_pct"]}
    return out


def score_shipped(folder: Path, test: pd.DataFrame, train: pd.DataFrame | None = None) -> tuple[dict, pd.DataFrame]:
    """Scores of the shipped files on the test villas, and the test runs with their predictions."""
    files = verify_files(folder)
    pred = predict_test(OnnxModel(folder), test)
    res = {
        "model_files_sha256": files,
        "test": score(pred, ELEMENTS, intervals=True),
        "peak": peak_test_scores(pred),
        "element_sum_offset_pct": element_sum_offset_pct(test),
    }
    if train is not None:
        res["baselines"] = baselines(train, test)
    return res, pred


def quick_scores(folder: Path, test: pd.DataFrame) -> dict:
    """The headline scores without intervals or baselines (the quality gate recomputes these in CI)."""
    pred = predict_test(OnnxModel(folder), test)
    s = score(pred, ELEMENTS)
    return {"test": s, "peak": peak_test_scores(pred)}
