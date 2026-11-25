"""Export heat models to ONNX for the browser and the API, and check that the files agree with Python.

The website runs the exported files with onnxruntime-web and the API runs them with onnxruntime. A release
writes, in the model folder:
- one ONNX file per target;
- `inputs.json`: input order, category codes and training ranges (read by the website and the API);
- `golden_cases.json`: designs with the Python predictions, which the Python, TypeScript and API tests must
  reproduce (a guard against training/serving skew);
- `parity.json`: the release check, the largest gap between ONNX and Python over every training row and
  golden case; the release fails above the limit;
- `model.json` gains a `release` block with each ONNX file's SHA-256 and the library versions, so every score
  in results/ can be tied to the exact files that ship.
"""

from __future__ import annotations

import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from .heat_model import HeatModel

OPSET = 15


def export_onnx(model: HeatModel, folder: Path, targets: list[str]) -> dict[str, Path]:
    """Write one ONNX file per target, `<target>.onnx`."""
    from onnxmltools import convert_lightgbm
    from onnxmltools.convert.common.data_types import FloatTensorType

    folder.mkdir(parents=True, exist_ok=True)
    n = len(model.inputs)
    paths = {}
    for target in targets:
        onx = convert_lightgbm(
            model.models[target], initial_types=[("input", FloatTensorType([None, n]))], target_opset=OPSET
        )
        # Two things in the converter's output vary from run to run: a random graph name, and the order of the
        # opset imports (it follows Python's per-process string hashing). Fixing both makes files repeatable.
        onx.graph.name = target
        imports = sorted(onx.opset_import, key=lambda o: (o.domain, o.version))
        del onx.opset_import[:]
        onx.opset_import.extend(imports)
        path = folder / f"{target}.onnx"
        path.write_bytes(onx.SerializeToString())
        paths[target] = path
    return paths


def onnx_predict(folder: Path, x: np.ndarray, targets: list[str]) -> dict[str, np.ndarray]:
    """Predictions of each target's ONNX file for the encoded matrix `x`."""
    import onnxruntime as ort

    out = {}
    for target in targets:
        sess = ort.InferenceSession(str(folder / f"{target}.onnx"), providers=["CPUExecutionProvider"])
        out[target] = sess.run(None, {sess.get_inputs()[0].name: x.astype(np.float32)})[0].ravel()
    return out


def parity_gaps(model: HeatModel, folder: Path, rows: pd.DataFrame, targets: list[str]) -> dict[str, float]:
    """Largest absolute gap between each target's ONNX file and the Python model over `rows`."""
    x = model.encode(rows)
    got = onnx_predict(folder, x.to_numpy(np.float32), targets)
    return {t: float(np.max(np.abs(got[t] - model.models[t].predict(x)))) for t in targets}


def release_check(model: HeatModel, folder: Path, rows: pd.DataFrame, targets: list[str], limit: float) -> dict:
    """The release check: passed only if every target's ONNX file is within `limit` of Python on every row."""
    gaps = parity_gaps(model, folder, rows, targets)
    passed = all(g <= limit for g in gaps.values())
    return {"rows_checked": int(len(rows)), "max_gap": gaps, "limit": limit, "passed": passed}


def golden_inputs(model: HeatModel, rows: pd.DataFrame) -> list[dict]:
    """Each row's encoded inputs, as stored in golden_cases.json (missing values as null)."""
    enc = model.encode(rows)
    return [enc.iloc[i].replace({np.nan: None}).to_dict() for i in range(len(enc))]


def golden_expected(model: HeatModel, rows: pd.DataFrame, targets: list[str]) -> list[dict[str, float]]:
    """The Python model's prediction of each target for each row (what every runtime must reproduce)."""
    enc = model.encode(rows)
    preds = {t: model.models[t].predict(enc) for t in targets}
    return [{t: float(preds[t][i]) for t in targets} for i in range(len(enc))]


def sha256(path: Path) -> str:
    """SHA-256 fingerprint of a file, as a hex string."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record_release(folder: Path, files: list[Path], extra: dict | None = None) -> dict:
    """Add the shipped files' SHA-256 and the library versions to the folder's model.json."""
    meta_path = folder / "model.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["release"] = {
        "onnx_sha256": {p.name: sha256(p) for p in sorted(files)},
        "versions": {lib: version(lib) for lib in ("lightgbm", "onnxmltools", "onnxruntime")},
    } | (extra or {})
    write_json(meta_path, meta)
    return meta["release"]


def write_json(path: Path, data) -> None:
    """Write `data` as indented JSON with a final newline and LF line endings."""
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
