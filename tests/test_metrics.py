"""Unit tests: every metric against values worked out by hand."""

import math

import pandas as pd
import pytest

from hdl.models import metrics as M


def test_regression_metrics_match_hand_calculation():
    # errors +10 and -20 around a mean of 150
    r = M.regression([100, 200], [110, 180])
    assert r["rmse"] == pytest.approx(math.sqrt(250))
    assert r["cv_rmse_pct"] == pytest.approx(100 * math.sqrt(250) / 150)
    assert r["nmbe_pct"] == pytest.approx(100 * (10 - 20) / (2 * 150))
    assert r["r2"] == pytest.approx(1 - 500 / 5000)
    assert r["within_10pct"] == 1.0  # both homes exactly 10% off: the limit counts as within
    assert r["median_abs_pct_error"] == pytest.approx(10.0)


def test_shares_sum_to_one():
    s = M.shares(pd.DataFrame({"a": [1.0, 3.0], "b": [3.0, 1.0]}))
    assert s.sum(axis=1).tolist() == [1.0, 1.0]
    assert s.loc[0, "a"] == 0.25


def test_share_error_in_percentage_points():
    true = pd.DataFrame({"a": [50.0], "b": [50.0]})
    pred = pd.DataFrame({"a": [60.0], "b": [40.0]})
    r = M.share_error_pp(true, pred)
    assert r["mean_pp"] == pytest.approx(10.0)


def test_largest_source_accuracy_and_macro_f1():
    true = pd.DataFrame({"a": [3.0, 1.0], "b": [1.0, 3.0]})
    pred = pd.DataFrame({"a": [2.0, 2.0], "b": [1.0, 1.0]})
    r = M.largest_source(true, pred)
    assert r["accuracy"] == 0.5
    # class a: precision 1/2, recall 1 -> F1 2/3; class b: never predicted -> F1 0
    assert r["macro_f1"] == pytest.approx((2 / 3 + 0) / 2)


def test_top_k_hit():
    true = {"a": 5.0, "b": 3.0, "c": 1.0, "d": 0.0}
    pred = {"a": 1.0, "b": 4.0, "c": 3.0, "d": 2.0}
    assert not M.top_k_hit(true, pred, k=3)
    assert M.top_k_hit(true, pred, k=4)
    assert M.top_k_hit(true, {"a": 9.0, "b": 0.0, "c": 0.0, "d": 0.0}, k=1)


def test_wilson_interval_known_value():
    lo, hi = M.wilson_interval(9, 10)
    assert lo == pytest.approx(0.5958, abs=1e-3)
    assert hi == pytest.approx(0.9821, abs=1e-3)


def test_mean_std_uses_sample_standard_deviation():
    r = M.mean_std([1.0, 2.0, 3.0])
    assert r["mean"] == 2.0
    assert r["std"] == pytest.approx(1.0)
