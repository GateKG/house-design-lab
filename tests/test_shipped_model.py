"""Regression tests on the US model files (models/us_heat), which the US-to-UAE transfer test runs.
(The website and the API run models/uae_heat; tests/test_serve.py and the website's tests check those.)

The golden cases were predicted by the Python models at training time. The ONNX files must
reproduce them, from the same villa designs, through the same feature mapping.
"""

import json

import numpy as np
import pandas as pd
import pytest

from hdl import transfer
from hdl.models.onnx_model import DEFAULT_FOLDER, OnnxHeatModel

pytestmark = pytest.mark.skipif(not (DEFAULT_FOLDER / "golden_cases.json").exists(), reason="no shipped model")


@pytest.fixture(scope="module")
def golden():
    return json.loads((DEFAULT_FOLDER / "golden_cases.json").read_text(encoding="utf-8"))


def test_onnx_files_reproduce_the_golden_cases(golden):
    model = OnnxHeatModel()
    rows = transfer.us_feature_frame([c["design"] for c in golden["cases"]])  # each in its own climate
    pred = model.predict_elements(rows)
    expected = pd.DataFrame([c["expected"] for c in golden["cases"]])
    assert np.max(np.abs(pred[expected.columns].to_numpy() - expected.to_numpy())) < 0.05  # kWh a year


def test_feature_mapping_still_matches_the_golden_inputs(golden):
    model = OnnxHeatModel()
    rows = transfer.us_feature_frame([c["design"] for c in golden["cases"]])  # each in its own climate
    enc = model.encode(rows)
    stored = pd.DataFrame([c["inputs"] for c in golden["cases"]])[model.inputs].astype(float).to_numpy(np.float32)
    np.testing.assert_array_equal(np.nan_to_num(enc, nan=-1), np.nan_to_num(stored, nan=-1))


def test_release_check_passed():
    parity = json.loads((DEFAULT_FOLDER / "parity.json").read_text(encoding="utf-8"))
    assert parity["passed"]
    assert max(parity["parity_max_gap_kwh"].values()) <= parity["limit_kwh"]
