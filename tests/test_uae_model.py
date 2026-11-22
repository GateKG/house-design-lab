"""Unit tests: the UAE model's physics inputs, the validation split, training and the shared scorer."""

import math

import numpy as np
import pandas as pd
import pytest

from hdl import design as dz
from hdl import uae_model as U
from hdl import weather
from hdl.evaluation import uae_model_eval as E
from hdl.evaluation.uae_scores import score
from hdl.sim.testset import sample_designs

FAST = {"n_estimators": 40, "learning_rate": 0.2, "num_leaves": 15, "min_child_samples": 5, "verbose": -1, "n_jobs": 1}


def test_inputs_are_finite_and_glass_adds_up_over_the_four_directions():
    f = U.design_features(dz.defaults())
    numbers = {k: v for k, v in f.items() if k not in U.CATEGORICAL}
    assert all(math.isfinite(v) for v in numbers.values())
    assert sum(f[f"glass_{o}_per_floor"] for o in "NESW") == pytest.approx(f["glass_per_floor"])
    assert f["sun_glass_W_per_floor"] == pytest.approx(f["glass_W_per_floor"] * f["glass_shgc"])
    assert set(U.CLIMATE) <= set(f)


def test_inputs_move_in_the_physical_direction():
    base = U.design_features(dz.defaults())
    more_glass = U.design_features(dz.defaults() | {"glass_front_pct": 50})
    shaded_roof = U.design_features(dz.defaults() | {"roof_shade": "full"})
    better_glass = U.design_features(dz.defaults() | {"glass_type": "lowe_solar"})
    courtyard = U.design_features(dz.defaults() | {"shape": "courtyard"})
    assert more_glass["glass_per_floor"] > base["glass_per_floor"]
    assert shaded_roof["roof_sun_per_floor"] == 0.0 < base["roof_sun_per_floor"]
    assert better_glass["sun_glass_W_per_floor"] < base["sun_glass_W_per_floor"]
    assert courtyard["envelope_to_floor"] > base["envelope_to_floor"]


def test_energyplus_heat_is_grouped_into_six_elements():
    annual = {f"windows_{o}": 10.0 for o in "NESW"} | {f"walls_{o}": 5.0 for o in "NESW"}
    annual |= {"roof": 7.0, "ground_floor": 3.0, "infiltration_sensible": 4.0, "infiltration_latent": 6.0}
    annual |= {"internal_total": 20.0, "internal_mass": -1.0, "interzone": 0.5, "partition": -0.5}
    g = U.true_elements(annual)
    assert g == {"windows": 40.0, "walls": 20.0, "roof": 7.0, "floor": 3.0, "air": 10.0, "indoor": 19.0}


def _table(n=120):
    designs = sample_designs(n + 20, seed=5, minimum_per_zone=0, mode="balanced")
    designs = [d for d in designs if weather.available(d["location"])][:n]  # zones with weather files
    rows = [U.design_features(d) for d in designs]
    df = pd.DataFrame(rows)
    rng = np.random.default_rng(0)
    for i, e in enumerate(U.ELEMENTS):  # made-up physics: each element per m2 follows one input
        df[f"heat_{e}_m2"] = (
            50 * df["sun_glass_W_per_floor"] * (i + 1) + 10 * df["roof_per_floor"] + rng.normal(0, 1, n)
        )
        df[f"heat_{e}"] = df[f"heat_{e}_m2"] * df["floor_area_m2"]
    df[U.TOTAL] = df[U.TARGETS].sum(axis=1)
    df["heat_total"] = df[U.TOTAL] * df["floor_area_m2"]
    df["villa_id"] = [f"t{i:03d}" for i in range(n)]
    df["change_id"] = "base"
    df["design"] = designs
    return df


def test_validation_split_keeps_each_villa_whole():
    df = _table()
    df = pd.concat([df, df.assign(change_id="turn_90")], ignore_index=True)
    tr, va = U.villa_split(df, share=0.2, seed=1)
    assert set(df.iloc[tr].villa_id).isdisjoint(set(df.iloc[va].villa_id))
    assert df.iloc[va].villa_id.nunique() == 24


def test_training_and_prediction_round_trip_in_kwh():
    df = _table()
    model = E.fit(df, FAST)
    out = E.predict(model, df)
    assert out["pred_total"].to_numpy() == pytest.approx(out[[f"pred_heat_{e}" for e in U.ELEMENTS]].sum(axis=1))
    assert np.corrcoef(out["pred_total"], out["heat_total"])[0, 1] > 0.9


def test_a_perfect_model_gets_perfect_scores():
    df = _table(40)
    df = df.assign(**{f"pred_heat_{e}": df[f"heat_{e}"] for e in U.ELEMENTS}, pred_total=df["heat_total"])
    changes = []
    for cut, cid in ((0.10, "a"), (0.05, "b"), (0.02, "c"), (0.01, "d")):
        part = df.copy()
        part["change_id"] = cid
        part["heat_total"] = part["pred_total"] = df["heat_total"] * (1 - cut)
        changes.append(part)
    s = score(pd.concat([df, *changes], ignore_index=True), U.ELEMENTS)
    assert s["target1_total"]["cv_rmse_pct"] == pytest.approx(0.0, abs=1e-9)
    assert s["target2_largest_source"]["accuracy"] == 1.0
    assert s["target3"]["target3_top3_hit"] == 1.0
    assert s["target3"]["top1_hit"] == 1.0


def test_the_peak_load_model_shares_the_heat_model_inputs_and_sizes_the_ac():
    df = _table()
    df["peak_kw"] = 0.05 * df["floor_area_m2"] * (1 + df["sun_glass_W_per_floor"])
    df[U.PEAK] = df["peak_kw"] / df["floor_area_m2"]
    heat = E.fit(df, FAST)
    peak = E.fit_peak(df, heat, FAST)
    assert peak.inputs == heat.inputs and peak.categories == heat.categories
    assert list(peak.models) == [U.PEAK]  # trained once, not again as a separate total
    s = E.peak_scores(peak, df)
    assert s["villas"] == len(df) and s["cv_rmse_pct"] < 10
    assert 0 <= s["same_ac_size_half_ton"] <= s["ac_size_within_half_ton"] <= 1
