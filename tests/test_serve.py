"""The served route: same answers as Python's golden cases, schema checks, docs, and a real HTTP round trip."""

import json
import socket
import threading
import time
import urllib.request

import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient

from hdl.design import defaults, owner_to_sim, sim_to_owner
from hdl.serve import Model, create_app, model_dir, outside_ranges

pytestmark = pytest.mark.skipif(not (model_dir() / "inputs.json").exists(), reason="no trained UAE model yet")


@pytest.fixture(scope="module")
def model():
    return Model()


@pytest.fixture(scope="module")
def client(model):
    return TestClient(create_app(model))


def test_health_schema_and_docs(client):
    assert client.get("/health").json()["status"] == "ok"
    body = client.get("/schema").json()
    assert "floor_area_m2" in body["design"]["properties"] and body["changes"]
    assert client.get("/docs").status_code == 200
    assert {"/predict", "/rank"} <= set(client.get("/openapi.json").json()["paths"])


def test_predictions_match_the_golden_cases(model, client):
    golden = json.loads((model.folder / "golden_cases.json").read_text(encoding="utf-8"))["cases"]
    for case in golden:  # simulator designs, sent as the owner names them
        r = client.post("/predict", json={"design": sim_to_owner(case["design"])})
        assert r.status_code == 200
        body = r.json()
        for element, per_m2 in case["expected_per_m2"].items():
            name = element.removeprefix("heat_").removesuffix("_m2")
            assert body["heat_kwh_per_m2"][name] == pytest.approx(per_m2, abs=0.01)
        if "expected_peak_kw_m2" in case:
            assert body["peak_kw"] == pytest.approx(case["expected_peak_kw_m2"] * case["floor_area_m2"], abs=0.01)
            assert body["ac_tons"] * 3.517 >= body["peak_kw"]


def test_the_encoding_matches_python_training(model):
    golden = json.loads((model.folder / "golden_cases.json").read_text(encoding="utf-8"))["cases"][0]
    from hdl.uae_model import design_features

    x = model.encode([design_features(golden["design"])])[0]
    want = np.array([np.nan if v is None else v for v in golden["inputs"].values()], dtype=np.float32)
    assert list(golden["inputs"]) == model.info["inputs"]
    np.testing.assert_array_equal(x, want)


def test_a_u_is_priced_as_the_simulated_villa_it_names(model, client):
    owner = defaults() | {"shape": "u", "front_faces": "N", "glass_front_pct": 30, "glass_right_pct": 45}
    r = client.post("/predict", json={"design": owner})
    assert r.status_code == 200
    assert r.json()["heat_kwh"]["total"] == pytest.approx(model.heat([owner_to_sim(owner)])[0]["total"], rel=1e-6)
    ranked = client.post("/rank", json={"design": owner}).json()
    assert ranked["heat_kwh"]["total"] == pytest.approx(r.json()["heat_kwh"]["total"], rel=1e-9)
    too_much = client.post("/predict", json={"design": owner | {"glass_front_pct": 40}})
    assert too_much.status_code == 422 and too_much.json()["detail"]["field"] == "glass_front_pct"


def test_bad_requests_are_refused_with_a_reason(client):
    assert client.post("/predict", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 422
    assert client.post("/predict", json={"villa": {}}).status_code == 422
    r = client.post("/predict", json={"design": defaults() | {"floors": 4}})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "floors"
    r = client.post("/predict", json={"design": defaults() | {"location": "atlantis"}})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "location"
    too_big = json.dumps({"design": defaults(), "pad": "x" * 70_000})
    assert client.post("/predict", content=too_big, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.get("/predict").status_code == 405
    assert client.get("/nothing").status_code == 404


def test_every_region_is_served_including_al_dhafra(client):
    r = client.post("/predict", json={"design": defaults() | {"location": "al_dhafra"}})
    assert r.status_code == 200 and r.json()["heat_kwh"]["total"] > 0 and r.json()["ac_tons"] > 0


def test_the_model_knows_every_region_the_api_serves(model):
    from hdl import weather

    served = {z for z in weather.locations() if weather.available(z)}
    assert served <= set(model.info["categories"]["location"])


def test_a_region_without_weather_data_is_refused(client, monkeypatch):
    from hdl import weather

    monkeypatch.setattr(weather, "available", lambda location: location != "al_dhafra")
    r = client.post("/predict", json={"design": defaults() | {"location": "al_dhafra"}})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "location"
    assert "weather" in r.json()["detail"]["error"].lower()


def test_ranking_scores_every_change_biggest_first(client):
    body = client.post("/rank", json={"design": defaults()}).json()
    savings = [o["saving_kwh"] for o in body["options"]]
    assert len(savings) == 20 and savings == sorted(savings, reverse=True)
    assert body["heat_kwh"]["total"] == pytest.approx(sum(v for k, v in body["heat_kwh"].items() if k != "total"))


def test_http_round_trip(model):
    with socket.socket() as s:  # a free port
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(model), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/predict",
            data=json.dumps({"design": defaults()}).encode(),
            headers={"Content-Type": "application/json", "Origin": "https://example.org"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
            assert r.status == 200 and r.headers["access-control-allow-origin"] == "*"
        assert body["heat_kwh"]["total"] > 0
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_a_large_body_is_refused_even_without_a_declared_length(client):
    def chunks():  # a streamed (chunked) body declares no Content-Length
        yield b'{"design": {}, "pad": "'
        for _ in range(10):
            yield b"x" * 10_000
        yield b'"}'

    r = client.post("/predict", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["detail"]["error"] == "The request is too large."


def test_body_errors_have_the_documented_shape(client):
    r = client.post("/predict", content=b"not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and set(r.json()["detail"]) == {"error", "field", "detail"}
    r = client.post("/predict", json={"villa": {}})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "design"


def test_the_openapi_contract_carries_the_design_schema_and_typed_answers(client):
    doc = client.get("/openapi.json").json()
    parts = doc["components"]["schemas"]
    assert parts["DesignRequest"]["properties"]["design"] == {"$ref": "#/components/schemas/Design"}
    assert parts["Design"]["properties"].keys() == defaults().keys()
    predict = doc["paths"]["/predict"]["post"]["responses"]
    assert predict["200"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Prediction"}
    assert {"413", "422"} <= set(predict)
    assert predict["422"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorBody"}


def test_a_value_past_an_end_of_its_range_by_less_than_the_slack_is_in_range_by_more_is_out():
    """The website's rule and edge cases (web/src/test/model.test.ts): slack = 1e-6 x max(1, |min|, |max|)."""
    area = {"floor_area_m2": [250.0, 1200.0]}  # slack 1e-6 x 1200 = 0.0012 m2 at both ends
    assert outside_ranges({"floor_area_m2": 1200.0011}, area) == []
    assert outside_ranges({"floor_area_m2": 249.9989}, area) == []
    for value in (1200.0013, 249.9987):
        want = [{"input": "floor_area_m2", "value": value, "min": 250.0, "max": 1200.0}]
        assert outside_ranges({"floor_area_m2": value}, area) == want
    air = {"ach": [0.2, 0.5]}  # ends below 1 still get 1e-6
    assert outside_ranges({"ach": 0.5000009}, air) == []
    assert outside_ranges({"ach": 0.5000011}, air) == [{"input": "ach", "value": 0.5000011, "min": 0.2, "max": 0.5}]


def test_health_reports_the_fingerprints_of_the_files_it_serves(client, model):
    meta = json.loads((model.folder / "model.json").read_text(encoding="utf-8"))
    assert client.get("/health").json()["model_files_sha256"] == meta.get("release", {}).get("onnx_sha256")


def test_serving_loads_no_training_libraries():
    import subprocess
    import sys

    code = "import sys, hdl.serve; print(sorted(m for m in {} if m in sys.modules))".format(
        ("duckdb", "lightgbm", "mlflow", "optuna", "sklearn", "onnxmltools", "scipy")
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


@pytest.mark.parametrize("field", ["floor_area_m2", "glass_front_pct"])
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_numbers_that_are_not_finite_are_refused(client, field, value):
    """JSON allows NaN and Infinity, which pass the schema's range checks; the API must refuse them by name."""
    body = json.dumps({"design": defaults() | {field: 0}}).replace(f'"{field}": 0', f'"{field}": {value}')
    for route in ("/predict", "/rank"):
        r = client.post(route, content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (route, r.text)
        assert r.json()["detail"]["field"] == field
