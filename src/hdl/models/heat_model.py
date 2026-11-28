"""The heat model: one LightGBM regressor per heat element, plus a direct total model as a cross-check.

Categories are turned into fixed integer codes stored with the model, and training, the release check and the API
encode inputs with the same function (`hdl.models.encoding`); the website's TypeScript version is tested against it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from .. import config
from ..features import CATEGORICAL, ELEMENTS, NUMERIC, TARGET_TOTAL
from .encoding import encode

PARAMS: dict[str, Any] = {
    "n_estimators": 500,
    "learning_rate": 0.06,
    "num_leaves": 48,
    "min_child_samples": 20,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "verbose": -1,
    "n_jobs": int(config.setting("HDL_THREADS") or "-1"),  # set HDL_THREADS (environment or .env) to leave cores free
}


def float32_safe(booster: lgb.Booster) -> lgb.Booster:
    """Round every split threshold down to the nearest single-precision number.

    For any single-precision input x and threshold t, `x <= t` holds exactly when
    `x <= round_down_to_float32(t)`, so the rounded model makes the same decisions as the original
    on the inputs it actually receives, and ONNX (which stores thresholds in single precision)
    reproduces it exactly instead of flipping splits that sit within half a float step of a value.
    """
    lines = []
    for line in booster.model_to_string().splitlines():
        if line.startswith("tree_sizes="):
            continue  # byte sizes of the tree blocks change with the new numbers; the line is optional
        if line.startswith("threshold="):
            t = np.array(line[len("threshold=") :].split(), dtype=np.float64)
            f = t.astype(np.float32)
            down = np.where(f.astype(np.float64) > t, np.nextafter(f, np.float32(-np.inf)), f)
            line = "threshold=" + " ".join(repr(float(v)) for v in down)
        lines.append(line)
    return lgb.Booster(model_str="\n".join(lines) + "\n")


def drop_constant(columns: list[str], df: pd.DataFrame) -> list[str]:
    """The columns that take more than one value in `df` (one that never changes teaches the model nothing)."""
    return [c for c in columns if df[c].nunique(dropna=False) > 1]


@dataclass
class HeatModel:
    """One LightGBM regressor per heat element plus a direct total, with the inputs, category codes and
    ranges they were trained on."""

    numeric: list[str]
    categorical: list[str]
    categories: dict[str, list[str]]
    params: dict = field(default_factory=lambda: dict(PARAMS))
    seed: int = 0
    ranges: dict[str, list[float]] = field(default_factory=dict)
    models: dict[str, lgb.Booster] = field(default_factory=dict)
    elements: list[str] = field(default_factory=lambda: [f"heat_{e}" for e in ELEMENTS])
    total: str = TARGET_TOTAL

    @classmethod
    def for_data(
        cls,
        df: pd.DataFrame,
        seed: int = 0,
        params: dict | None = None,
        numeric: list[str] | None = None,
        categorical: list[str] | None = None,
        elements: list[str] | None = None,
        total: str | None = None,
    ) -> HeatModel:
        """A model for these data: the US inputs and heat elements unless others are given."""
        numeric = drop_constant(numeric if numeric is not None else NUMERIC, df)
        categorical = drop_constant(categorical if categorical is not None else CATEGORICAL, df)
        cats = {c: sorted(df[c].astype(str).unique().tolist()) for c in categorical}
        ranges = {c: [float(df[c].min()), float(df[c].max())] for c in numeric}
        model = cls(numeric, categorical, cats, dict(params or PARAMS), seed, ranges)
        if elements is not None:
            model.elements = list(elements)
        if total is not None:
            model.total = total
        return model

    @classmethod
    def load(cls, folder: Path) -> HeatModel:
        """Read a model that `save` wrote to `folder`."""
        meta = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        model = cls(meta["numeric"], meta["categorical"], meta["categories"], meta["params"], meta["seed"])
        model.ranges = meta["ranges"]
        model.elements = meta.get("elements", model.elements)
        model.total = meta.get("total", model.total)
        model.models = {t: lgb.Booster(model_file=str(folder / f"{t}.txt")) for t in meta["targets"]}
        return model

    @property
    def inputs(self) -> list[str]:
        """The input columns in model order: the numeric ones, then the categorical ones."""
        return self.numeric + self.categorical

    def encode(self, df: pd.DataFrame) -> pd.DataFrame:
        """Model matrix (`hdl.models.encoding.encode`): numbers in single precision, categories as integer codes
        (unknown -> NaN), held as float64 columns so LightGBM sees exactly the values the ONNX files will."""
        x = encode(df, self.inputs, {c: self.categories[c] for c in self.categorical})
        return pd.DataFrame(x.astype(np.float64), columns=self.inputs, index=df.index)

    def fit(self, df: pd.DataFrame, targets: list[str] | None = None) -> HeatModel:
        """Train one regressor per target: by default every element and the direct total."""
        x = self.encode(df)
        for target in dict.fromkeys(targets or self.elements + [self.total]):  # each target once
            model = lgb.LGBMRegressor(**self.params, random_state=self.seed)
            model.fit(x, df[target].to_numpy(float))
            self.models[target] = float32_safe(model.booster_)
        return self

    def predict_elements(self, df: pd.DataFrame) -> pd.DataFrame:
        """Predicted heat of each element, one column per element, in the unit of its training target."""
        x = self.encode(df)
        return pd.DataFrame({t: self.models[t].predict(x) for t in self.elements}, index=df.index)

    def predict_total(self, df: pd.DataFrame) -> np.ndarray:
        """Total heat = sum of the element predictions (the breakdown and the total always agree)."""
        return self.predict_elements(df).sum(axis=1).to_numpy()

    def predict_direct_total(self, df: pd.DataFrame) -> np.ndarray:
        """Total heat from the direct total model (the cross-check on the summed elements)."""
        return np.asarray(self.models[self.total].predict(self.encode(df)), dtype=float)

    def save(self, folder: Path) -> None:
        """Write the model to `folder`: one LightGBM text file per target, and model.json with the rest."""
        folder.mkdir(parents=True, exist_ok=True)
        for target, booster in self.models.items():
            booster.save_model(str(folder / f"{target}.txt"))
        meta = {
            "numeric": self.numeric,
            "categorical": self.categorical,
            "categories": self.categories,
            "ranges": self.ranges,
            "params": self.params,
            "seed": self.seed,
            "targets": list(self.models),
            "elements": self.elements,
            "total": self.total,
        }
        (folder / "model.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
