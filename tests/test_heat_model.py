"""Unit tests: training, saving, threshold rounding and ONNX export of the heat model (small synthetic data)."""

import numpy as np
import pandas as pd
import pytest

from hdl.features import ELEMENTS, TARGET_TOTAL
from hdl.models.export import export_onnx, onnx_predict, record_release, release_check, sha256
from hdl.models.heat_model import HeatModel

FAST = {"n_estimators": 30, "learning_rate": 0.2, "num_leaves": 15, "min_child_samples": 5, "verbose": -1, "n_jobs": 1}


@pytest.fixture(scope="module")
def data():
    rng = np.random.default_rng(0)
    n = 600
    df = pd.DataFrame(
        {
            "area": rng.uniform(100, 400, n),
            "shgc": rng.choice([0.25, 0.35, 0.6, 0.8], n),  # few distinct values, like real glass options
            "orient": np.cos(np.radians(rng.choice([0, 45, 90, 135, 180, 225, 270, 315], n))),
            "kind": rng.choice(["Brick", "CMU", "Wood"], n),
        }
    )
    for i, e in enumerate(ELEMENTS):
        df[f"heat_{e}"] = df.area * (i + 1) * df.shgc + 50 * df.orient + rng.normal(0, 5, n)
    df[TARGET_TOTAL] = df[[f"heat_{e}" for e in ELEMENTS]].sum(axis=1)
    model = HeatModel(["area", "shgc", "orient"], ["kind"], {"kind": ["Brick", "CMU", "Wood"]}, FAST, 0)
    model.ranges = {c: [float(df[c].min()), float(df[c].max())] for c in model.numeric}
    return df, model.fit(df)


def test_breakdown_and_total_agree(data):
    df, model = data
    assert model.predict_total(df) == pytest.approx(model.predict_elements(df).sum(axis=1).to_numpy())


def test_save_and_load_give_identical_predictions(data, tmp_path):
    df, model = data
    model.save(tmp_path)
    loaded = HeatModel.load(tmp_path)
    assert loaded.inputs == model.inputs
    np.testing.assert_array_equal(loaded.predict_elements(df).to_numpy(), model.predict_elements(df).to_numpy())


def test_onnx_export_reproduces_python(data, tmp_path):
    df, model = data
    export_onnx(model, tmp_path, list(model.models))
    x = model.encode(df)
    got = onnx_predict(tmp_path, x.to_numpy(np.float32), list(model.models))
    for target, booster in model.models.items():
        # single-precision rounding of the summed leaves only; a flipped split would show as a large gap
        np.testing.assert_allclose(got[target], booster.predict(x), rtol=1e-6, atol=0.01, err_msg=target)


def test_exporting_twice_gives_identical_files(data, tmp_path):
    _, model = data
    first = export_onnx(model, tmp_path / "a", list(model.models))
    second = export_onnx(model, tmp_path / "b", list(model.models))
    assert {t: sha256(p) for t, p in first.items()} == {t: sha256(p) for t, p in second.items()}


def test_the_release_check_passes_matching_files_and_fails_others(data, tmp_path):
    df, model = data
    targets = [f"heat_{e}" for e in ELEMENTS]
    export_onnx(model, tmp_path, targets)
    assert release_check(model, tmp_path, df, targets, limit=0.01)["passed"]
    other = HeatModel(model.numeric, model.categorical, model.categories, FAST | {"n_estimators": 5}, 1)
    other.fit(df)
    export_onnx(other, tmp_path, targets[:1])  # one shipped file now comes from a different model
    check = release_check(model, tmp_path, df, targets, limit=0.01)
    assert not check["passed"]
    assert check["max_gap"][targets[0]] > 0.01 and check["max_gap"][targets[1]] <= 0.01


def test_the_release_record_holds_each_files_fingerprint(data, tmp_path):
    _, model = data
    model.save(tmp_path)
    files = list(export_onnx(model, tmp_path, list(model.models)).values())
    record = record_release(tmp_path, files, {"git_commit": "abc"})
    assert record["onnx_sha256"] == {p.name: sha256(p) for p in files}
    assert record["git_commit"] == "abc" and set(record["versions"]) == {"lightgbm", "onnxmltools", "onnxruntime"}


def test_exported_files_do_not_depend_on_the_process(data, tmp_path):
    """Exports in two processes with different string-hash seeds give byte-identical files."""
    import os
    import subprocess
    import sys

    _, model = data
    model.save(tmp_path / "model")
    script = (
        "import sys; from pathlib import Path; from hdl.models.heat_model import HeatModel; "
        "from hdl.models.export import export_onnx; m = HeatModel.load(Path(sys.argv[1])); "
        "export_onnx(m, Path(sys.argv[2]), list(m.models))"
    )
    digests = []
    for seed in ("1", "2"):
        out = tmp_path / f"seed{seed}"
        env = os.environ | {"PYTHONHASHSEED": seed}
        subprocess.run([sys.executable, "-c", script, str(tmp_path / "model"), str(out)], env=env, check=True)
        digests.append({p.name: sha256(p) for p in sorted(out.glob("*.onnx"))})
    assert digests[0] == digests[1] and len(digests[0]) == len(model.models)
