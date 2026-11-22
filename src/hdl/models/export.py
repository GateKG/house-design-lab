"""Export the heat models to ONNX for the browser and the API, and check they agree with Python.

The website runs the same model files with onnxruntime-web; the API runs them with onnxruntime.
`golden_cases.json` holds designs with the Python predictions, and tests in Python and TypeScript
check that every runtime reproduces them (a guard against training/serving skew).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from onnxmltools import convert_lightgbm
from onnxmltools.convert.common.data_types import FloatTensorType

from .heat_model import HeatModel

OPSET = 15


def export_onnx(model: HeatModel, folder: Path) -> dict[str, Path]:
    """Write one ONNX file per target plus `inputs.json` (input order, category codes, training ranges)."""
    folder.mkdir(parents=True, exist_ok=True)
    n = len(model.inputs)
    paths = {}
    for target, est in model.models.items():
        onx = convert_lightgbm(est, initial_types=[("input", FloatTensorType([None, n]))], target_opset=OPSET)
        path = folder / f"{target}.onnx"
        path.write_bytes(onx.SerializeToString())
        paths[target] = path
    return paths


def onnx_predict(folder: Path, x: np.ndarray, targets: list[str]) -> dict[str, np.ndarray]:
    out = {}
    for target in targets:
        sess = ort.InferenceSession(str(folder / f"{target}.onnx"), providers=["CPUExecutionProvider"])
        out[target] = sess.run(None, {sess.get_inputs()[0].name: x.astype(np.float32)})[0].ravel()
    return out


def max_abs_difference(model: HeatModel, folder: Path, x) -> dict[str, float]:
    """Largest gap between LightGBM in Python and the ONNX file, per target (kWh)."""
    enc = model.encode(x)
    onnx_out = onnx_predict(folder, enc.to_numpy(np.float32), list(model.models))
    return {t: float(np.max(np.abs(onnx_out[t] - m.predict(enc)))) for t, m in model.models.items()}


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
