"""The one input encoding every runtime uses: training (LightGBM), the release check, the ONNX files and the API.

Numbers pass through single precision, because the browser and ONNX runtimes work in single precision; training
and every prediction therefore see exactly the same input values (otherwise 0.35 in double and 0.34999999 in
single precision can fall on opposite sides of a split). A category becomes its position in the model's stored
list; an unknown category becomes NaN, which every runtime sends down the missing-value branch.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def encode(rows: pd.DataFrame | list[dict], inputs: list[str], categories: dict[str, list[str]]) -> np.ndarray:
    """Model matrix in single precision, one column per input in `inputs` order."""
    frame = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    x = np.empty((len(frame), len(inputs)), dtype=np.float32)
    for j, name in enumerate(inputs):
        cats = categories.get(name)
        if cats is None:
            x[:, j] = frame[name].to_numpy(dtype=np.float64)
        else:
            codes = {v: float(i) for i, v in enumerate(cats)}
            x[:, j] = frame[name].astype(str).map(codes).to_numpy(dtype=np.float64)
    return x
