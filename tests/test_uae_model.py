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
    s = E.model_peak_scores(peak, df)
    assert s["villas"] == len(df) and s["cv_rmse_pct"] < 10
    assert 0 <= s["same_ac_size_half_ton"] <= s["ac_size_within_half_ton"] <= 1


DETERMINISTIC = {"lightgbm": FAST | {"deterministic": True, "force_row_wise": True}, "seed": 0}
CONFIG = DETERMINISTIC | {"validation": {"share": 0.25, "seed": 0}}


def _runs(n: int = 40, seed: int = 5) -> pd.DataFrame:
    """Villas with four single-change runs each and made-up physics, shaped like load_table's output."""
    designs = sample_designs(n + 20, seed=seed, minimum_per_zone=0, mode="balanced")
    designs = [d for d in designs if weather.available(d["location"])][:n]
    rows = []
    for i, d in enumerate(designs):
        for cid, changed in [("base", d)] + [(c["id"], v) for c, v in dz.variants(d)[:4]]:
            rows.append(
                U.design_features(changed) | {"villa_id": f"s{seed}v{i:03d}", "change_id": cid, "design": changed}
            )
    df = pd.DataFrame(rows)
    rng = np.random.default_rng(seed)
    for i, e in enumerate(U.ELEMENTS):
        drive = 50 * df["sun_glass_W_per_floor"] * (i + 1) + 10 * df["roof_sun_per_floor"] + 5 * df["ua_wall_per_floor"]
        df[f"heat_{e}_m2"] = drive + rng.normal(0, 0.5, len(df))
        df[f"heat_{e}"] = df[f"heat_{e}_m2"] * df["floor_area_m2"]
    df[U.TOTAL] = df[U.TARGETS].sum(axis=1)
    df["heat_total"] = df[U.TOTAL] * df["floor_area_m2"]
    df["peak_kw"] = 0.05 * df["floor_area_m2"] * (1 + df["sun_glass_W_per_floor"])
    df[U.PEAK] = df["peak_kw"] / df["floor_area_m2"]
    df["run_id"] = df["villa_id"] + "_" + df["change_id"]
    return df


def test_training_is_deterministic():
    df = _runs(20)
    a = E.fit(df, DETERMINISTIC["lightgbm"], 0, U.TARGETS)
    b = E.fit(df, DETERMINISTIC["lightgbm"], 0, U.TARGETS)
    assert all(a.models[t].model_to_string() == b.models[t].model_to_string() for t in U.TARGETS)


def test_both_methods_get_the_same_tuning_budget_and_the_settings_are_kept():
    df = _runs(24)
    tr, va = U.villa_split(df, share=0.25, seed=0)
    res = E.tune(df.iloc[tr], df.iloc[va], trials=2, base_params=DETERMINISTIC["lightgbm"])
    assert res["lightgbm"]["trials"] == res["hist_gradient_boosting"]["trials"] == 2
    assert res["chosen_params"]["deterministic"] is True  # fixed settings survive tuning
    assert res["chosen_params"]["n_estimators"] == res["lightgbm"]["best_params"]["n_estimators"]


def test_train_release_then_score_the_shipped_files_without_training(tmp_path):
    from hdl.evaluation import uae_model_test as S

    train, test = _runs(40, seed=5), _runs(12, seed=6)
    res, final, peak = E.train_and_validate(train, CONFIG, log=lambda *_: None)
    assert res["val_villas"] == 10 and res["validation"]["villas"] == 10
    assert set(res["sum_vs_direct_total"]) == {"villas", "sum_of_elements", "direct_total"}
    parity = E.release(final, peak, train, tmp_path, {"git_commit": "test"})
    assert parity["passed"] and parity["rows_checked"] == len(train) + len(E.golden_designs())
    scores, pred = S.score_shipped(tmp_path, test)
    assert scores["model_files_sha256"] == parity["release"]["onnx_sha256"]
    assert len(scores["model_files_sha256"]) == len(U.ELEMENTS) + 1  # six elements and the peak load
    python = E.predict(final, test)  # the shipped ONNX files give the Python model's predictions
    np.testing.assert_allclose(pred["pred_total"], python["pred_total"], rtol=1e-5)
    quick = S.quick_scores(tmp_path, test)
    assert quick["test"]["target1_total"] == scores["test"]["target1_total"]
    assert set(scores["test"]["bootstrap"]["ci95"]) >= {"cv_rmse_pct", "top3_hit"}


def test_scoring_refuses_files_that_differ_from_the_release_record(tmp_path):
    from hdl.evaluation import uae_model_test as S

    train = _runs(24, seed=7)
    _, final, peak = E.train_and_validate(train, CONFIG, log=lambda *_: None)
    E.release(final, peak, train, tmp_path, {})
    with (tmp_path / "heat_roof_m2.onnx").open("ab") as f:
        f.write(b"\0")
    with pytest.raises(ValueError, match="heat_roof_m2.onnx"):
        S.verify_files(tmp_path)


def _villas(n: int, seed: int, per_m2) -> pd.DataFrame:
    """Villas with four single-change runs each, shaped like load_table's output, without noise: element i lets in
    per_m2(inputs, i) kWh a year per m2 of floor."""
    designs = sample_designs(n + 20, seed=seed, minimum_per_zone=0, mode="balanced")
    designs = [d for d in designs if weather.available(d["location"])][:n]
    df = pd.DataFrame(
        [
            U.design_features(changed) | {"villa_id": f"s{seed}v{i:03d}", "change_id": cid, "design": changed}
            for i, d in enumerate(designs)
            for cid, changed in [("base", d)] + [(c["id"], v) for c, v in dz.variants(d)[:4]]
        ]
    )
    for i, e in enumerate(U.ELEMENTS):
        df[f"heat_{e}_m2"] = per_m2(df, i)
        df[f"heat_{e}"] = df[f"heat_{e}_m2"] * df["floor_area_m2"]
    df[U.TOTAL] = df[U.TARGETS].sum(axis=1)
    df["heat_total"] = df[U.TOTAL] * df["floor_area_m2"]
    return df


# the region average gives every change of a villa the same heat, so their rank correlation is undefined (NaN)
NO_RANK_CORRELATION = pytest.mark.filterwarnings("ignore:Mean of empty slice:RuntimeWarning")


@NO_RANK_CORRELATION
def test_the_region_average_baseline_is_exact_when_heat_per_m2_depends_only_on_the_region():
    from hdl.evaluation.uae_model_test import baselines

    level = {z: 20.0 + 5 * k for k, z in enumerate(weather.locations())}

    def by_region(df, i):  # the windows let in the most heat in every region, the indoor gains the least
        return df["location"].map(level) * (6 - i)

    train, test = _villas(70, 5, by_region), _villas(21, 6, by_region)
    assert set(test["location"]) <= set(train["location"])
    # the averages are of the villas themselves: change runs, here with three times the heat, must not move them
    changes = train.change_id != "base"
    train.loc[changes, U.TARGETS] *= 3
    out = baselines(train, test)
    assert set(out) == {"region_average", "linear"}
    region = out["region_average"]
    assert region["villas"] == 21
    assert region["cv_rmse_pct"] == pytest.approx(0.0, abs=1e-9)
    assert region["nmbe_pct"] == pytest.approx(0.0, abs=1e-9)
    assert region["within_10pct"] == 1.0 and region["largest_source_accuracy"] == 1.0


@NO_RANK_CORRELATION
def test_the_linear_baseline_follows_heat_that_grows_linearly_with_the_inputs():
    from hdl.evaluation.uae_model_test import baselines

    def sun(df, i):  # sun on the glass and on the roof, the same in every region
        return 20 + 60 * (i + 1) * df["sun_glass_W_per_floor"] + 30 * df["roof_sun_per_floor"]

    out = baselines(_villas(60, 7, sun), _villas(24, 8, sun))
    assert out["linear"]["villas"] == out["region_average"]["villas"] == 24
    assert out["linear"]["cv_rmse_pct"] < 2.0
    assert out["linear"]["cv_rmse_pct"] < out["region_average"]["cv_rmse_pct"] / 3


def test_an_unseen_shape_keeps_each_villa_with_all_its_change_runs():
    """The change that rebuilds the plan as a compact box has another shape, but it is one of the villa's options
    (and often its best one), so it must stay in that villa's ranking."""
    h, box = dz.defaults() | {"shape": "h"}, dz.defaults() | {"shape": "box"}
    runs = pd.DataFrame(
        [
            {"villa_id": "v1", "change_id": "base", "design": h},
            {"villa_id": "v1", "change_id": "shape_box", "design": box},
            {"villa_id": "v1", "change_id": "turn_90", "design": h},
            {"villa_id": "v2", "change_id": "base", "design": box},
            {"villa_id": "v2", "change_id": "turn_90", "design": box},
        ]
    )
    part = E.villas_of_shape(runs, "h")
    assert list(part.change_id) == ["base", "shape_box", "turn_90"]
    assert set(part.villa_id) == {"v1"}


def test_the_free_change_loss_is_given_over_all_villas_and_over_wrong_picks_only():
    from hdl.evaluation.uae_scores import ranking

    true = {"turn_90": 4.0, "turn_180": 3.0, "turn_270": 2.0, "front_glass_less": 1.0}  # kWh cut by each change
    rows = []
    for v in range(10):
        pred = true | {"turn_180": 5.0} if v < 2 else true  # two villas: the second-best change is picked first
        rows.append({"villa_id": f"v{v}", "change_id": "base", "heat_total": 100.0, "pred_total": 100.0})
        rows += [
            {"villa_id": f"v{v}", "change_id": c, "heat_total": 100.0 - true[c], "pred_total": 100.0 - pred[c]}
            for c in true
        ]
    free = ranking(pd.DataFrame(rows))["free_changes"]
    assert free["villas"] == 10 and free["wrong_first_picks"] == 2
    assert free["loss_all_villas_median_pp"] == 0.0
    assert free["loss_wrong_picks_median_pp"] == pytest.approx(1.0)  # a 3% cut instead of 4%
    assert free["loss_max_pp"] == pytest.approx(1.0)
