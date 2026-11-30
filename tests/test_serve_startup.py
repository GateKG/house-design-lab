"""The API's start-up checks: it serves a model folder only if the model knows every plan shape and region the design
schema allows and every ONNX file is the released one; otherwise `hdl serve` stops before it answers anything."""

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hdl import cli
from hdl.data.manifest import sha256
from hdl.design import schema
from hdl.serve import Model, ModelCheckError, create_app, model_dir

pytestmark = pytest.mark.skipif(not (model_dir() / "inputs.json").exists(), reason="no trained UAE model yet")


@pytest.fixture(scope="module")
def model():
    return Model()


def _copy(tmp_path: Path) -> Path:
    """A copy of the served model folder with only what serving reads (no LightGBM text files)."""
    return Path(shutil.copytree(model_dir(), tmp_path / "model", ignore=shutil.ignore_patterns("*.txt", "peak")))


def _edit_json(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def test_every_schema_shape_and_region_is_a_category_of_the_shipped_model():
    known = json.loads((model_dir() / "inputs.json").read_text(encoding="utf-8"))["categories"]
    for name in ("shape", "location"):
        assert set(schema()["properties"][name]["enum"]) <= set(known[name]), name


def test_health_reports_the_hashes_of_the_files_served_which_are_the_released_ones(model, monkeypatch):
    record = json.loads((model.folder / "model.json").read_text(encoding="utf-8"))["release"]["onnx_sha256"]
    client = TestClient(create_app(model))
    assert client.get("/health").json()["model_files_sha256"] == record
    assert record == {name: sha256(model.folder / name) for name in record}
    monkeypatch.setattr(model, "files_sha256", {})  # computed at start-up: the record is not read again
    assert client.get("/health").json()["model_files_sha256"] == record


def test_a_model_that_lacks_a_schema_category_is_refused(tmp_path):
    folder = _copy(tmp_path)
    _edit_json(folder / "inputs.json", lambda info: info["categories"]["location"].remove("al_dhafra"))
    with pytest.raises(ModelCheckError, match="lacks categories the design schema allows: location al_dhafra"):
        Model(folder)


def test_a_model_file_whose_bytes_changed_is_refused(tmp_path):
    folder = _copy(tmp_path)
    path = folder / "heat_roof_m2.onnx"
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF  # one byte, same size
    path.write_bytes(bytes(data))
    with pytest.raises(ModelCheckError, match="heat_roof_m2.onnx has SHA-256"):
        Model(folder)


def test_hdl_serve_stops_before_serving_a_folder_without_a_release_record(tmp_path, monkeypatch):
    import uvicorn

    folder = _copy(tmp_path)
    _edit_json(folder / "model.json", lambda meta: meta.pop("release"))
    monkeypatch.setenv("HDL_MODEL_DIR", str(folder))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("the server started"))
    with pytest.raises(SystemExit, match="Not serving: .*has no release record"):
        cli.main(["serve"])
