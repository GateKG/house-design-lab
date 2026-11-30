"""Predict with the shipped ONNX files of a model folder (the same files the website and the API run).

A model folder holds one `<target>.onnx` per target and `inputs.json` (input order, category codes, training
ranges). The US model's targets are its seven heat elements in kWh; the UAE model's are its six elements per m2
of floor (`elements` in inputs.json) plus the design-day peak (`peak`).
"""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd

from .. import config
from ..features import ELEMENTS
from .encoding import encode

DEFAULT_FOLDER = config.ROOT / "models" / "us_heat"


class OnnxModel:
    """The ONNX files of one model folder, with the shared input encoding."""

    def __init__(self, folder: Path):
        self.folder = folder
        meta = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
        self.inputs: list[str] = meta["inputs"]
        self.categories: dict[str, list[str]] = meta["categories"]
        self.ranges: dict[str, list[float]] = meta["ranges"]
        self.numeric = [c for c in self.inputs if c not in self.categories]
        self.elements: list[str] = meta.get("elements") or [f"heat_{e}" for e in ELEMENTS]
        self.peak: str | None = meta.get("peak")
        self.per_m2: bool = bool(meta.get("per_m2"))

    @property
    def files(self) -> dict[str, Path]:
        """The ONNX file of each target (the elements, and the peak if there is one)."""
        targets = self.elements + ([self.peak] if self.peak else [])
        return {t: self.folder / f"{t}.onnx" for t in targets}

    @cached_property
    def sessions(self) -> dict[str, ort.InferenceSession]:
        """One ONNX Runtime session per target (the elements, and the peak if there is one), opened on first use."""
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        return {
            t: ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
            for t, path in self.files.items()
        }

    def encode(self, rows: pd.DataFrame | list[dict]) -> np.ndarray:
        """Model matrix of `rows` in this folder's input order and category codes (`hdl.models.encoding.encode`)."""
        return encode(rows, self.inputs, self.categories)

    def predict(self, rows: pd.DataFrame, targets: list[str] | None = None) -> pd.DataFrame:
        """One column per target (default: the heat elements), in the file's own unit."""
        x = self.encode(rows)
        out = {}
        for t in targets or self.elements:
            sess = self.sessions[t]
            out[t] = sess.run(None, {sess.get_inputs()[0].name: x})[0].ravel().astype(float)
        return pd.DataFrame(out, index=rows.index)


class OnnxHeatModel(OnnxModel):
    """The US model (models/us_heat): heat per element in kWh a year."""

    def __init__(self, folder: Path = DEFAULT_FOLDER):
        super().__init__(folder)

    def predict_elements(self, rows: pd.DataFrame) -> pd.DataFrame:
        """Heat of each element, kWh a year, one column per element."""
        return self.predict(rows)
