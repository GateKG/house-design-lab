"""Score any heat model on the UAE villa test set: the proposal's three targets, plus breakdowns.

Input: one row per test run with the truth (`heat_<element>`, `heat_total`, kWh a year), the model's
predictions (`pred_heat_<element>`, `pred_total`), `villa_id`, `change_id` ("base" for the villa
itself) and `design`. Used for the US and Egyptian models (transfer) and the UAE model alike, so all are
judged on exactly the same villas and rules.

1. Yearly heat within 10%: CV(RMSE) of the total over the test villas, and the share within 10%.
   CV(RMSE) is the root-mean-square error divided by the mean (ASHRAE Guideline 14; its limit for a
   calibrated yearly model is 15%); NMBE, the bias, is the summed error divided by the summed truth.
2. Largest heat source named correctly (accuracy, macro F1).
3. The change that truly cuts the most heat is among the model's top 3 for that villa; compared with a
   rule of thumb (each change's median cut on the other villas) and with a random order. Also scored:
   the same among the free changes only (what an owner with no budget sees), with the heat lost by a
   wrong first pick, and with each set of options that replace one another (the glass types, say)
   shown only by the option the model rates best, as the website could show them.
Intervals: 95% bootstrap intervals over villas (1,000 resamples) for the headline scores.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, spearmanr

from ..design import change_catalog
from ..models import metrics as M

BOOTSTRAP_RESAMPLES = 1000


def exclusive_groups() -> dict[str, str]:
    """change id -> its group, for groups whose options replace one another (every option sets the same
    fields, or every option turns the house); groups like colour (walls or roof) are left out."""
    by_group: dict[str, list[dict]] = {}
    for c in change_catalog():
        by_group.setdefault(c["group"], []).append(c)
    out = {}
    for group, changes in by_group.items():
        touched = {
            tuple(sorted(c["op"].get("set", {}))) + (("rotate",) if "rotate" in c["op"] else ()) for c in changes
        }
        if len(changes) > 1 and len(touched) == 1 and not any("add" in c["op"] for c in changes):
            out.update({c["id"]: group for c in changes})
    return out


def free_changes() -> set[str]:
    """Ids of the changes that cost nothing."""
    return {c["id"] for c in change_catalog() if c["cost"] == "free"}


def _villa_ranking(g: pd.DataFrame, rule: pd.Series, free: set[str], exclusive: dict[str, str]) -> dict:
    """Ranking results for one villa's change runs (`true_cut`, `pred_cut` in kWh, `base_true` in kWh)."""
    true_cut = dict(zip(g.change_id, g.true_cut, strict=True))
    pred_cut = dict(zip(g.change_id, g.pred_cut, strict=True))
    fixed = {c: rule.get(c, 0.0) for c in g.change_id}
    best = max(true_cut, key=true_cut.__getitem__)
    # each set of options that replace one another, shown only by the option the model rates best
    shown: dict[str, str] = {}
    for c in sorted(pred_cut, key=pred_cut.__getitem__, reverse=True):
        shown.setdefault(exclusive.get(c, c), c)
    shown_order = sorted(shown.values(), key=pred_cut.__getitem__, reverse=True)
    row = {
        "changes": len(g),
        "top3": M.top_k_hit(true_cut, pred_cut, 3),
        "top1": M.top_k_hit(true_cut, pred_cut, 1),
        "rule_top3": M.top_k_hit(true_cut, fixed, 3),
        "rule_top1": M.top_k_hit(true_cut, fixed, 1),
        "grouped_top3": best in shown_order[:3],
        "kendall_tau": kendalltau(g.true_cut, g.pred_cut).statistic,
    }
    free_true = {c: v for c, v in true_cut.items() if c in free}
    if len(free_true) >= 2:
        free_pred = {c: pred_cut[c] for c in free_true}
        pick = max(free_pred, key=free_pred.__getitem__)
        base = float(g.base_true.iloc[0])
        row |= {
            "free_changes": len(free_true),
            "free_top1": M.top_k_hit(free_true, free_pred, 1),
            "free_top3": M.top_k_hit(free_true, free_pred, 3),
            "free_loss_pp": 100.0 * (max(free_true.values()) - free_true[pick]) / base,
        }
    return row


def villa_rankings(df: pd.DataFrame, min_changes: int = 4) -> pd.DataFrame:
    """One row per villa with at least `min_changes` change runs: whether each ranking found the best change."""
    base = df[df.change_id == "base"].set_index("villa_id")
    changes = df[(df.change_id != "base") & df.villa_id.isin(base.index)].copy()
    changes["base_true"] = changes["villa_id"].map(base["heat_total"])
    changes["true_cut"] = changes["base_true"] - changes["heat_total"]
    changes["pred_cut"] = changes["villa_id"].map(base["pred_total"]) - changes["pred_total"]
    changes["true_cut_pct"] = changes["true_cut"] / changes["base_true"]
    free, exclusive = free_changes(), exclusive_groups()
    rows = []
    for villa, g in changes.groupby("villa_id"):
        if len(g) < min_changes:
            continue
        rule = changes[changes.villa_id != villa].groupby("change_id")["true_cut_pct"].median()
        rows.append({"villa_id": villa} | _villa_ranking(g, rule, free, exclusive))
    return pd.DataFrame(rows)


def ranking(df: pd.DataFrame, min_changes: int = 4) -> dict:
    """Target 3 on villas with at least `min_changes` change runs: top-3 and top-1 hits against the rule of
    thumb and a random order, the same among free changes only, and each change's true and predicted cut."""
    villas = villa_rankings(df, min_changes)
    k = len(villas)
    if k == 0:
        return {"villas": 0}
    base = df[df.change_id == "base"].set_index("villa_id")
    changes = df[(df.change_id != "base") & df.villa_id.isin(base.index)].copy()
    base_true = changes["villa_id"].map(base["heat_total"])
    changes["true_cut"] = base_true - changes["heat_total"]
    changes["pred_cut"] = changes["villa_id"].map(base["pred_total"]) - changes["pred_total"]
    changes["true_cut_pct"] = changes["true_cut"] / base_true
    changes["pred_cut_pct"] = changes["pred_cut"] / base_true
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
    n = villas["changes"].to_numpy()
    out = {
        "villas": k,
        "changes_per_villa_mean": float(np.mean(n)),
        "target3_top3_hit": float(villas.top3.mean()),
        "target3_top3_hit_ci95": M.wilson_interval(int(villas.top3.sum()), k),
        "top1_hit": float(villas.top1.mean()),
        "rule_of_thumb_top3_hit": float(villas.rule_top3.mean()),
        "rule_of_thumb_top1_hit": float(villas.rule_top1.mean()),
        "random_order_top3_expected": float(np.mean([min(3, m) / m for m in n])),
        "grouped_options_top3_hit": float(villas.grouped_top3.mean()),
        "kendall_tau_mean": float(np.nanmean(villas.kendall_tau)),
        "cut_error_median_pp": float(100 * (changes.pred_cut_pct - changes.true_cut_pct).abs().median()),
    }
    if "free_top1" in villas:
        fv = villas.dropna(subset=["free_top1"])
        wrong = fv.free_loss_pp[~fv.free_top1.astype(bool)]
        # heat lost by taking the model's first free change instead of the best one, in points of the villa's
        # yearly heat: over all villas (0 where the first pick is right), then over the wrong first picks only
        out["free_changes"] = {
            "villas": int(len(fv)),
            "changes_per_villa_mean": float(fv.free_changes.mean()),
            "top1_hit": float(fv.free_top1.astype(bool).mean()),
            "top3_hit": float(fv.free_top3.astype(bool).mean()),
            "loss_all_villas_median_pp": float(fv.free_loss_pp.median()),
            "loss_all_villas_p95_pp": float(fv.free_loss_pp.quantile(0.95)),
            "loss_max_pp": float(fv.free_loss_pp.max()),
            "wrong_first_picks": int(len(wrong)),
            "loss_wrong_picks_median_pp": float(wrong.median()) if len(wrong) else 0.0,
            "loss_wrong_picks_p95_pp": float(wrong.quantile(0.95)) if len(wrong) else 0.0,
        }
    return out | {"per_change": per_change}


def bootstrap(df: pd.DataFrame, elements: list[str], resamples: int = BOOTSTRAP_RESAMPLES, seed: int = 0) -> dict:
    """95% intervals (2.5th and 97.5th percentiles over `resamples` resamples of the villas, with replacement)."""
    base = df[df.change_id == "base"].sort_values("villa_id")
    y, p = base.heat_total.to_numpy(float), base.pred_total.to_numpy(float)
    t = base[[f"heat_{e}" for e in elements]].to_numpy().argmax(axis=1)
    q = base[[f"pred_heat_{e}" for e in elements]].to_numpy().argmax(axis=1)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(base), size=(resamples, len(base)))
    yy, err = y[idx], p[idx] - y[idx]
    stats = {
        "cv_rmse_pct": 100 * np.sqrt((err**2).mean(axis=1)) / yy.mean(axis=1),
        "nmbe_pct": 100 * err.sum(axis=1) / yy.sum(axis=1),
        "within_10pct": (np.abs(err) / np.abs(yy) <= 0.10).mean(axis=1),
        "largest_source_accuracy": (t == q)[idx].mean(axis=1),
    }
    villas = villa_rankings(df)
    if len(villas):
        j = rng.integers(0, len(villas), size=(resamples, len(villas)))
        for col in ("top3", "top1"):
            stats[f"{col}_hit"] = villas[col].to_numpy(float)[j].mean(axis=1)
        if "free_top1" in villas:
            fv = villas.dropna(subset=["free_top1"])
            jf = rng.integers(0, len(fv), size=(resamples, len(fv)))
            stats["free_top1_hit"] = fv.free_top1.to_numpy(float)[jf].mean(axis=1)
    out = {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in stats.items()}
    return {"resamples": resamples, "seed": seed, "ci95": out}


def score(df: pd.DataFrame, elements: list[str], intervals: bool = False) -> dict:
    """All scores for one model on the test runs in `df` (see the module docstring for the columns)."""
    parts = [f"heat_{e}" for e in elements]
    preds = [f"pred_heat_{e}" for e in elements]
    base = df[df.change_id == "base"]
    pred_parts = base[preds].set_axis(parts, axis=1)
    zone = base["design"].map(lambda d: d["location"])
    shape = base["design"].map(lambda d: d["shape"])

    def short(r):
        return {k: r[k] for k in ("n", "cv_rmse_pct", "nmbe_pct", "within_10pct")}

    out = {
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
    if intervals:
        out["bootstrap"] = bootstrap(df, elements)
    return out
