"""Smoke tests of the US evaluations on a small slice of the committed data, with small models: targets 1 and 2 on
ResStock homes (`hdl evaluate-us`) and target 3 on the Arizona upgrade runs (`hdl evaluate-us-ranking`) run end to
end and give scores of the right shape. Skipped when a data file is missing."""

import math

import numpy as np
import pandas as pd
import pytest

from hdl import config
from hdl.models import heat_model

US_HOMES = config.DATA_DIR / "processed" / "us_homes.parquet"
HOT_HOMES = config.DATA_DIR / "source" / "resstock_hot_sfd.parquet"
AZ_UPGRADES = config.DATA_DIR / "processed" / "az_upgrades.parquet"


@pytest.fixture(autouse=True)
def small_models(monkeypatch):
    """Few trees on one thread: these tests check the evaluation code, not the scores."""
    for key, value in {"n_estimators": 30, "learning_rate": 0.2, "n_jobs": 1}.items():
        monkeypatch.setitem(heat_model.PARAMS, key, value)


def _read(path):
    if not path.exists():
        pytest.skip(f"{path.relative_to(config.ROOT)} is missing (uv run hdl data builds data/processed)")
    return pd.read_parquet(path)


def test_targets_1_and_2_run_on_a_slice_of_us_homes():
    from hdl.evaluation import us_breakdown as B

    df = _read(US_HOMES).sample(600, random_state=0).reset_index(drop=True)
    arizona = int((df["state"] == "AZ").sum())
    res = B.run(df, log=lambda *_: None)
    assert len(res["runs"]) == len(B.SEEDS)
    for r in res["runs"]:
        assert (r["n_train"], r["n_test"]) == (480, 120)
        assert 0 < r["target1_total"]["cv_rmse_pct"] < r["baselines"]["mean"]["cv_rmse_pct"]
        assert 0 <= r["target2_largest_source"]["accuracy"] <= 1
        assert set(r["per_element_rmse_pct_of_mean_total"]) == set(B.ELEMENTS)
    summary = res["summary"]
    assert all(math.isfinite(s["mean"]) and math.isfinite(s["std"]) for s in summary.values())
    assert summary["baseline_mean_cv_rmse_pct"]["mean"] > summary["target1_cv_rmse_pct"]["mean"]
    harder = res["harder_splits"]
    assert harder["leave_arizona_out"]["n_test"] == arizona
    hot = harder["hottest_20pct_unseen"]
    assert hot["cdd18_range_train"][1] < hot["cdd18_range_test"][0]  # every test home is hotter than any seen


def test_target_3_runs_on_a_slice_of_the_arizona_upgrades():
    from hdl.evaluation import us_ranking as R

    base, upgrades = _read(HOT_HOMES), _read(AZ_UPGRADES)
    cooled = set(base.loc[base["cool_load_kwh"] > 0, "bldg_id"])
    arizona = sorted(set(upgrades["bldg_id"]) & cooled)[:60]
    ups = upgrades[upgrades["bldg_id"].isin(arizona)]
    others = base[~base["bldg_id"].isin(upgrades["bldg_id"])].sample(300, random_state=0)
    res = R.run(pd.concat([base[base["bldg_id"].isin(arizona)], others], ignore_index=True), ups, log=lambda *_: None)
    per_home = ups.groupby("bldg_id").size()
    assert res["homes"] == int((per_home >= 2).sum())
    assert res["upgrades_per_home_mean"] == pytest.approx(per_home[per_home >= 2].mean())
    assert set(res["upgrades"]) == {str(u) for u in ups["upgrade"].unique()}
    for key in ("target3_top3_hit", "top1_hit", "fixed_order_top3_hit", "fixed_order_top1_hit"):
        assert 0 <= res[key] <= 1, key
    assert res["top1_hit"] <= res["target3_top3_hit"]
    low, high = res["target3_top3_hit_ci95"]
    assert low <= res["target3_top3_hit"] <= high
    assert -1 <= res["kendall_tau_mean"] <= 1


def test_an_upgrade_sets_what_nrel_recorded_for_it():
    from hdl.evaluation import us_ranking as R

    base, upgrades = _read(HOT_HOMES), _read(AZ_UPGRADES)
    ups = upgrades[upgrades["set_insulation_ceiling"].notna()].head(20)
    after = R.apply_upgrade(base, ups)
    want = ups["set_insulation_ceiling"].str.replace("R-", "").astype(float).to_numpy()
    np.testing.assert_array_equal(after["top_insulation_r_ip"].to_numpy(), want)
