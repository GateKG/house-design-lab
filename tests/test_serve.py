"""The served route: same answers as Python's golden cases, schema checks, and a real HTTP round trip."""

import json
import threading
import urllib.request

import numpy as np
import pytest

from hdl.design import defaults
from hdl.serve import Model, handle, model_dir, serve

pytestmark = pytest.mark.skipif(not (model_dir() / "inputs.json").exists(), reason="no trained UAE model yet")


@pytest.fixture(scope="module")
def model():
    return Model()


def post(model, path, payload):
    return handle(model, "POST", path, json.dumps(payload).encode())


def test_health_and_schema(model):
    status, body = handle(model, "GET", "/health")
    assert status == 200 and body["status"] == "ok"
    status, body = handle(model, "GET", "/schema")
    assert status == 200 and "floor_area_m2" in body["design"]["properties"] and body["changes"]


def test_predictions_match_the_golden_cases(model):
    golden = json.loads((model.folder / "golden_cases.json").read_text(encoding="utf-8"))["cases"]
    for case in golden:
        status, body = post(model, "/predict", {"design": case["design"]})
        assert status == 200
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


def test_bad_requests_are_refused_with_a_reason(model):
    assert handle(model, "POST", "/predict", b"not json")[0] == 400
    assert post(model, "/predict", {"villa": {}})[0] == 400
    status, body = post(model, "/predict", {"design": defaults() | {"floors": 4}})
    assert status == 422 and body["field"] == "floors"
    assert handle(model, "GET", "/predict")[0] == 405
    assert handle(model, "GET", "/nothing")[0] == 404


def test_ranking_scores_every_change_biggest_first(model):
    status, body = post(model, "/rank", {"design": defaults()})
    assert status == 200
    savings = [o["saving_kwh"] for o in body["options"]]
    assert len(savings) == 22 and savings == sorted(savings, reverse=True)
    assert body["heat_kwh"]["total"] == pytest.approx(sum(v for k, v in body["heat_kwh"].items() if k != "total"))


def test_http_round_trip(model):
    server = serve(port=0, model=model)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/predict"
        req = urllib.request.Request(url, data=json.dumps({"design": defaults()}).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
            assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == "*"
        assert body["heat_kwh"]["total"] > 0
    finally:
        server.shutdown()
