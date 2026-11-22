"""Score any heat model on the UAE villa test set: the proposal's three targets, plus breakdowns.

Input: one row per test run with the truth (`heat_<element>`, `heat_total`, kWh a year), the model's
predictions (`pred_heat_<element>`, `pred_total`), `villa_id`, `change_id` ("base" for the villa
itself) and `design`. Used for the US model (transfer) and the UAE model alike, so both are judged
on exactly the same villas and rules.

1. Yearly heat within 10%: CV(RMSE) of the total over the test villas, and the share within 10%.
2. Largest heat source named correctly (accuracy, macro F1).
3. The change that truly cuts the most heat is among the model's top 3 for that villa; compared with a
   rule of thumb (each change's median cut on the other villas) and with a random order.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, spearmanr

from ..design import change_catalog
from ..models import metrics as M


def ranking(df: pd.DataFrame, min_changes: int = 4) -> dict:
    base = df[df.change_id == "base"].set_index("villa_id")
    changes = df[(df.change_id != "base") & df.villa_id.isin(base.index)].copy()
    base_true = changes["villa_id"].map(base["heat_total"])
    changes["true_cut"] = base_true - changes["heat_total"]
    changes["pred_cut"] = changes["villa_id"].map(base["pred_total"]) - changes["pred_total"]
    changes["true_cut_pct"] = changes["true_cut"] / base_true
    changes["pred_cut_pct"] = changes["pred_cut"] / base_true
    hits, hits_rule, top1, top1_rule, taus, n = [], [], [], [], [], []
    for villa, g in changes.groupby("villa_id"):
        if len(g) < min_changes:
            continue
        others = changes[changes.villa_id != villa]
        rule = others.groupby("change_id")["true_cut_pct"].median()
        true_cut = dict(zip(g.change_id, g.true_cut, strict=True))
        pred_cut = dict(zip(g.change_id, g.pred_cut, strict=True))
        fixed = {c: rule.get(c, 0.0) for c in g.change_id}
        hits.append(M.top_k_hit(true_cut, pred_cut, 3))
        hits_rule.append(M.top_k_hit(true_cut, fixed, 3))
        top1.append(M.top_k_hit(true_cut, pred_cut, 1))
        top1_rule.append(M.top_k_hit(true_cut, fixed, 1))
        taus.append(kendalltau(g.true_cut, g.pred_cut).statistic)
        n.append(len(g))
    labels = {c["id"]: c["label"] for c in change_catalog()}
    per_change = [
        {
            "change_id": cid,
            "label": labels.get(cid, cid),
            "villas": int(len(g)),
            "true_cut_median_pct": float(100 * g.true_cut_pct.median()),
            "pred_cut_median_pct": float(100 * g.pred_cut_pct.median()),
            "cut_error_median_pp": float(100 * (g.pred_cut_pct - g.true_cut_pct).abs().median()),
            "sign_agreement": float((np.sign(g.true_cut) == np.sign(g.pred_cut)).mean()),
        }
        for cid, g in changes.groupby("change_id")
    ]
    per_change.sort(key=lambda r: -r["true_cut_median_pct"])
    k = len(hits)
    if k == 0:
        return {"villas": 0}
    return {
        "villas": k,
        "changes_per_villa_mean": float(np.mean(n)),
        "target3_top3_hit": float(np.mean(hits)),
        "target3_top3_hit_ci95": M.wilson_interval(int(np.sum(hits)), k),
        "top1_hit": float(np.mean(top1)),
        "rule_of_thumb_top3_hit": float(np.mean(hits_rule)),
        "rule_of_thumb_top1_hit": float(np.mean(top1_rule)),
        "random_order_top3_expected": float(np.mean([min(3, m) / m for m in n])),
        "kendall_tau_mean": float(np.nanmean(taus)),
        "cut_error_median_pp": float(100 * (changes.pred_cut_pct - changes.true_cut_pct).abs().median()),
        "per_change": per_change,
    }


def score(df: pd.DataFrame, elements: list[str]) -> dict:
    """All scores for one model on the test runs in `df` (see the module docstring for the columns)."""
    parts = [f"heat_{e}" for e in elements]
    preds = [f"pred_heat_{e}" for e in elements]
    base = df[df.change_id == "base"]
    pred_parts = base[preds].set_axis(parts, axis=1)
    zone = base["design"].map(lambda d: d["location"])
    shape = base["design"].map(lambda d: d["shape"])

    def short(r):
        return {k: r[k] for k in ("n", "cv_rmse_pct", "nmbe_pct", "within_10pct")}

    return {
        "villas": int(len(base)),
        "runs_scored": int(len(df)),
        "target1_total": M.regression(base.heat_total, base.pred_total),
        "target1_all_runs": M.regression(df.heat_total, df.pred_total),
        "villa_order_spearman": float(spearmanr(base.heat_total, base.pred_total).statistic),
        "target2_largest_source": M.largest_source(base[parts], pred_parts),
        "share_error": M.share_error_pp(base[parts], pred_parts),
        "true_shares_mean": M.shares(base[parts]).mean().round(4).to_dict(),
        "pred_shares_mean": M.shares(pred_parts).mean().round(4).to_dict(),
        "target3": ranking(df),
        "by_zone": {z: short(M.regression(g.heat_total, g.pred_total)) for z, g in base.groupby(zone)},
        "by_shape": {s: short(M.regression(g.heat_total, g.pred_total)) for s, g in base.groupby(shape)},
    }
