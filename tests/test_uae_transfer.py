"""Unit tests: the per-villa ranking score shared by the US-transfer and UAE-model evaluations."""

import pandas as pd

from hdl.evaluation.uae_scores import ranking


def _villa(villa, base_true, base_pred, changes):
    rows = [{"villa_id": villa, "change_id": "base", "heat_total": base_true, "pred_total": base_pred}]
    for cid, true_after, pred_after in changes:
        rows.append({"villa_id": villa, "change_id": cid, "heat_total": true_after, "pred_total": pred_after})
    return rows


def test_ranking_scores_a_partly_wrong_model():
    # the model ranks "a" first for both villas; truth: "a" is best in v1, "d" is best in v2 (model puts d last)
    changes1 = [("a", 50, 50), ("b", 80, 70), ("c", 90, 80), ("d", 95, 90)]
    changes2 = [("a", 90, 50), ("b", 92, 70), ("c", 94, 80), ("d", 40, 99)]
    df = pd.DataFrame(_villa("v1", 100, 100, changes1) + _villa("v2", 100, 100, changes2))
    r = ranking(df)
    assert r["villas"] == 2
    assert r["target3_top3_hit"] == 0.5
    assert r["top1_hit"] == 0.5
    assert r["random_order_top3_expected"] == 0.75
    assert {c["change_id"] for c in r["per_change"]} == {"a", "b", "c", "d"}
