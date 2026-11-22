"""The heat model: one LightGBM regressor per heat element, plus a direct total model as a cross-check.

Categories are turned into fixed integer codes stored with the model, so Python, the API and the
browser (ONNX) all encode inputs the same way.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ..features import CATEGORICAL, ELEMENTS, NUMERIC, TARGET_TOTAL

PARAMS = {
    "n_estimators": 500,
    "learning_rate": 0.06,
    "num_leaves": 48,
    "min_child_samples": 20,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "verbose": -1,
    "n_jobs": int(os.environ.get("HDL_THREADS", "-1")),  # set HDL_THREADS to leave cores free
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
    return [c for c in columns if df[c].nunique(dropna=False) > 1]


@dataclass
class HeatModel:
    numeric: list[str]
    categorical: list[str]
    categories: dict[str, list[str]]
    params: dict = field(default_factory=lambda: dict(PARAMS))
    seed: int = 0
    ranges: dict[str, list[float]] = field(default_factory=dict)
    models: dict[str, lgb.Booster] = field(default_factory=dict)

    @classmethod
    def for_data(cls, df: pd.DataFrame, seed: int = 0, params: dict | None = None) -> HeatModel:
        numeric = drop_constant(NUMERIC, df)
        categorical = drop_constant(CATEGORICAL, df)
        cats = {c: sorted(df[c].astype(str).unique().tolist()) for c in categorical}
        ranges = {c: [float(df[c].min()), float(df[c].max())] for c in numeric}
        return cls(numeric, categorical, cats, dict(params or PARAMS), seed, ranges)

    @classmethod
    def load(cls, folder: Path) -> HeatModel:
        meta = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        model = cls(meta["numeric"], meta["categorical"], meta["categories"], meta["params"], meta["seed"])
        model.ranges = meta["ranges"]
        model.models = {t: lgb.Booster(model_file=str(folder / f"{t}.txt")) for t in meta["targets"]}
        return model

    @property
    def inputs(self) -> list[str]:
        return self.numeric + self.categorical

    def encode(self, df: pd.DataFrame) -> pd.DataFrame:
        """Model matrix: numeric columns as floats, categories as integer codes (unknown -> NaN).

        Numbers pass through single precision first. The browser and ONNX runtimes work in single
        precision, so training and every prediction see exactly the same input values; otherwise a
        value such as 0.35 (double) and 0.34999999 (single) can fall on opposite sides of a split.
        """
        x = df[self.numeric].astype(np.float32).astype(np.float64)
        for c in self.categorical:
            codes = {v: i for i, v in enumerate(self.categories[c])}
            x[c] = df[c].astype(str).map(codes).astype(float)
        return x[self.inputs]

    def fit(self, df: pd.DataFrame) -> HeatModel:
        x = self.encode(df)
        for target in [f"heat_{e}" for e in ELEMENTS] + [TARGET_TOTAL]:
            model = lgb.LGBMRegressor(**self.params, random_state=self.seed)
            model.fit(x, df[target].to_numpy(float))
            self.models[target] = float32_safe(model.booster_)
        return self

    def predict_elements(self, df: pd.DataFrame) -> pd.DataFrame:
        x = self.encode(df)
        return pd.DataFrame(
            {f"heat_{e}": self.models[f"heat_{e}"].predict(x) for e in ELEMENTS},
            index=df.index,
        )

    def predict_total(self, df: pd.DataFrame) -> np.ndarray:
        """Total heat = sum of the element predictions (the breakdown and the total always agree)."""
        return self.predict_elements(df).sum(axis=1).to_numpy()

    def predict_direct_total(self, df: pd.DataFrame) -> np.ndarray:
        return self.models[TARGET_TOTAL].predict(self.encode(df))

    def save(self, folder: Path) -> None:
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
        }
        (folder / "model.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
