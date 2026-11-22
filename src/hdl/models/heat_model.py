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


def drop_constant(columns: list[str], df: pd.DataFrame) -> list[str]:
    return [c for c in columns if df[c].nunique(dropna=False) > 1]


@dataclass
class HeatModel:
    numeric: list[str]
    categorical: list[str]
    categories: dict[str, list[str]]
    params: dict = field(default_factory=lambda: dict(PARAMS))
    seed: int = 0
    models: dict[str, lgb.LGBMRegressor] = field(default_factory=dict)

    @classmethod
    def for_data(cls, df: pd.DataFrame, seed: int = 0, params: dict | None = None) -> HeatModel:
        numeric = drop_constant(NUMERIC, df)
        categorical = drop_constant(CATEGORICAL, df)
        cats = {c: sorted(df[c].astype(str).unique().tolist()) for c in categorical}
        return cls(numeric, categorical, cats, dict(params or PARAMS), seed)

    @property
    def inputs(self) -> list[str]:
        return self.numeric + self.categorical

    def encode(self, df: pd.DataFrame) -> pd.DataFrame:
        """Model matrix: numeric columns as floats, categories as integer codes (unknown -> NaN)."""
        x = df[self.numeric].astype(float).copy()
        for c in self.categorical:
            codes = {v: i for i, v in enumerate(self.categories[c])}
            x[c] = df[c].astype(str).map(codes).astype(float)
        return x[self.inputs]

    def fit(self, df: pd.DataFrame) -> HeatModel:
        x = self.encode(df)
        for target in [f"heat_{e}" for e in ELEMENTS] + [TARGET_TOTAL]:
            model = lgb.LGBMRegressor(**self.params, random_state=self.seed)
            model.fit(x, df[target].to_numpy(float))
            self.models[target] = model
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
        for target, model in self.models.items():
            model.booster_.save_model(str(folder / f"{target}.txt"))
        meta = {
            "numeric": self.numeric,
            "categorical": self.categorical,
            "categories": self.categories,
            "params": self.params,
            "seed": self.seed,
            "targets": list(self.models),
        }
        (folder / "model.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
