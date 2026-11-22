"""Unit tests: grouping EnergyPlus heat like the US data, and the per-villa ranking score."""

import pandas as pd
import pytest

from hdl.evaluation import uae_transfer as U


def test_energyplus_heat_is_grouped_like_the_us_data():
    annual = {f"windows_{o}": 10.0 for o in "NESW"} | {f"walls_{o}": 5.0 for o in "NESW"}
    annual |= {"roof": 7.0, "ground_floor": 3.0, "infiltration_sensible": 4.0, "infiltration_latent": 6.0}
    annual |= {"internal_total": 20.0, "internal_mass": -1.0, "interzone": 0.5, "partition": -0.5}
    g = U.true_elements(annual)
    assert g["heat_windows"] == 40.0
    assert g["heat_walls"] == 20.0
    assert g["heat_air"] == 10.0  # leaking air: temperature and humidity
    assert g["heat_ducts"] == 0.0  # ducts are inside the cooled space
    assert g["heat_indoor"] == pytest.approx(19.0)


def _villa(villa, base_true, base_pred, changes):
    rows = [{"villa_id": villa, "change_id": "base", "heat_total": base_true, "pred_total": base_pred}]
    for cid, true_after, pred_after in changes:
        rows.append({"villa_id": villa, "change_id": cid, "heat_total": true_after, "pred_total": pred_after})
    return rows


def test_ranking_scores_a_perfect_and_a_wrong_model():
    # model ranks "a" first for both villas; truth: "a" is best in v1, "d" is best in v2 (model puts d last)
    changes1 = [("a", 50, 50), ("b", 80, 70), ("c", 90, 80), ("d", 95, 90)]
    changes2 = [("a", 90, 50), ("b", 92, 70), ("c", 94, 80), ("d", 40, 99)]
    df = pd.DataFrame(_villa("v1", 100, 100, changes1) + _villa("v2", 100, 100, changes2))
    r = U.ranking(df)
    assert r["villas"] == 2
    assert r["target3_top3_hit"] == 0.5
    assert r["top1_hit"] == 0.5
    assert r["random_order_top3_expected"] == 0.75
