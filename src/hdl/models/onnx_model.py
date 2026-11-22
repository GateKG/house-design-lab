"""Predict heat by element with the shipped ONNX files (the same files the website and the API use)."""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd

from .. import config
from ..features import ELEMENTS

DEFAULT_FOLDER = config.ROOT / "models" / "us_heat"


class OnnxHeatModel:
    def __init__(self, folder: Path = DEFAULT_FOLDER):
        self.folder = folder
        meta = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
        self.inputs: list[str] = meta["inputs"]
        self.categories: dict[str, list[str]] = meta["categories"]
        self.ranges: dict[str, list[float]] = meta["ranges"]
        self.numeric = [c for c in self.inputs if c not in self.categories]

    @cached_property
    def sessions(self) -> dict[str, ort.InferenceSession]:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        return {
            e: ort.InferenceSession(str(self.folder / f"heat_{e}.onnx"), opts, providers=["CPUExecutionProvider"])
            for e in ELEMENTS
        }

    def encode(self, rows: pd.DataFrame) -> np.ndarray:
        """Same encoding as training: numbers in single precision, categories as fixed integer codes."""
        x = pd.DataFrame(index=rows.index)
        for c in self.inputs:
            if c in self.categories:
                codes = {v: i for i, v in enumerate(self.categories[c])}
                x[c] = rows[c].astype(str).map(codes).astype(float)
            else:
                x[c] = rows[c].astype(float)
        return x.to_numpy(np.float32)

    def predict_elements(self, rows: pd.DataFrame) -> pd.DataFrame:
        x = self.encode(rows)
        out = {}
        for e, sess in self.sessions.items():
            out[f"heat_{e}"] = sess.run(None, {sess.get_inputs()[0].name: x})[0].ravel().astype(float)
        return pd.DataFrame(out, index=rows.index)
