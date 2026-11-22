"""How well do heat models trained on US homes carry over to UAE villas?

Truth: the Abu Dhabi villa test set (EnergyPlus 26.2, Abu Dhabi weather; `data/uae_testset/`).
The US model never saw these villas, nor any UAE data. Each villa is described in the US model's
terms by `hdl.transfer` (assumptions listed there) and scored with the shipped ONNX files.

The same three targets as on US homes:
1. yearly heat within 10% (CV(RMSE) of the total, plus the share of villas within 10%);
2. the element letting in the most heat named correctly;
3. the change that truly cuts the most heat among the model's top 3 for that villa.
Also reported: the systematic bias (NMBE), whether villas are put in the right order (Spearman),
and for each kind of change, how the predicted cut compares with the simulated cut.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, spearmanr

from .. import climate, transfer
from ..design import change_catalog
from ..features import ELEMENTS
from ..models import metrics as M
from ..models.onnx_model import OnnxHeatModel
from ..sim.testset import read_results

PARTS = [f"heat_{e}" for e in ELEMENTS]


def true_elements(annual: dict) -> dict[str, float]:
    """EnergyPlus heat by element, grouped like the US data (kWh a year)."""
    return {
        "heat_windows": sum(annual[f"windows_{o}"] for o in "NESW"),
        "heat_walls": sum(annual[f"walls_{o}"] for o in "NESW"),
        "heat_roof": annual["roof"],
        "heat_floor": annual["ground_floor"],
        "heat_air": annual["infiltration_sensible"] + annual["infiltration_latent"],
        "heat_ducts": 0.0,  # ducts run inside the cooled space
        "heat_indoor": annual["internal_total"] + annual["internal_mass"] + annual["interzone"] + annual["partition"],
    }


def load_runs(path) -> pd.DataFrame:
    recs = [r for r in read_results(path).values() if r.get("qa_passed")]
    rows = []
    for r in recs:
        row = {"run_id": r["run_id"], "villa_id": r["villa_id"], "change_id": r["change_id"] or "base"}
        row.update(true_elements(r["annual_kwh"]))
        row["heat_total"] = r["cooling_kwh"]
        row["design"] = r["design"]
        rows.append(row)
    return pd.DataFrame(rows).sort_values("run_id").reset_index(drop=True)


def predict(runs: pd.DataFrame, model: OnnxHeatModel) -> pd.DataFrame:
    clim = climate.abu_dhabi()
    feats = transfer.us_feature_frame(list(runs["design"]), clim)
    pred = model.predict_elements(feats)
    pred.columns = [f"pred_{c}" for c in pred.columns]
    out = pd.concat([runs, pred], axis=1)
    out["pred_total"] = out[[f"pred_{p}" for p in PARTS]].sum(axis=1)
    out["out_of_range"] = [transfer.out_of_range(r, model.ranges) for r in feats.to_dict("records")]
    return out


def ranking(df: pd.DataFrame) -> dict:
    base = df[df.change_id == "base"].set_index("villa_id")
    changes = df[df.change_id != "base"].copy()
    changes["true_cut"] = changes["villa_id"].map(base["heat_total"]) - changes["heat_total"]
    changes["pred_cut"] = changes["villa_id"].map(base["pred_total"]) - changes["pred_total"]
    changes["true_cut_pct"] = changes["true_cut"] / changes["villa_id"].map(base["heat_total"])
    hits, hits_fixed, top1, top1_fixed, taus, n = [], [], [], [], [], []
    for villa, g in changes.groupby("villa_id"):
        if len(g) < 4:
            continue
        others = changes[changes.villa_id != villa]
        rule = others.groupby("change_id")["true_cut_pct"].median()  # rule of thumb from the other villas
        true_cut = dict(zip(g.change_id, g.true_cut, strict=True))
        pred_cut = dict(zip(g.change_id, g.pred_cut, strict=True))
        fixed = {c: rule.get(c, 0.0) for c in g.change_id}
        hits.append(M.top_k_hit(true_cut, pred_cut, 3))
        hits_fixed.append(M.top_k_hit(true_cut, fixed, 3))
        top1.append(M.top_k_hit(true_cut, pred_cut, 1))
        top1_fixed.append(M.top_k_hit(true_cut, fixed, 1))
        taus.append(kendalltau(g.true_cut, g.pred_cut).statistic)
        n.append(len(g))
    labels = {c["id"]: c["label"] for c in change_catalog()}
    per_change = (
        changes.groupby("change_id")
        .apply(
            lambda g: pd.Series(
                {
                    "label": labels.get(g.name, g.name),
                    "villas": len(g),
                    "true_cut_median_pct": 100 * g.true_cut_pct.median(),
                    "pred_cut_median_pct": 100 * (g.pred_cut / g.villa_id.map(base["heat_total"])).median(),
                    "sign_agreement": float((np.sign(g.true_cut) == np.sign(g.pred_cut)).mean()),
                }
            ),
            include_groups=False,
        )
        .sort_values("true_cut_median_pct", ascending=False)
    )
    k = len(hits)
    return {
        "villas": k,
        "changes_per_villa_mean": float(np.mean(n)),
        "target3_top3_hit": float(np.mean(hits)),
        "target3_top3_hit_ci95": M.wilson_interval(int(np.sum(hits)), k),
        "top1_hit": float(np.mean(top1)),
        "rule_of_thumb_top3_hit": float(np.mean(hits_fixed)),
        "rule_of_thumb_top1_hit": float(np.mean(top1_fixed)),
        "random_order_top3_expected": float(np.mean([min(3, m) / m for m in n])),
        "kendall_tau_mean": float(np.nanmean(taus)),
        "per_change": per_change.reset_index().to_dict("records"),
    }


def run(results_path, model: OnnxHeatModel | None = None) -> dict:
    model = model or OnnxHeatModel()
    df = predict(load_runs(results_path), model)
    base = df[df.change_id == "base"]
    pred_parts = base[[f"pred_{p}" for p in PARTS]].set_axis(PARTS, axis=1)
    by_shape = {
        s: M.regression(g.heat_total, g.pred_total) for s, g in base.groupby(base["design"].map(lambda d: d["shape"]))
    }
    flagged = base["out_of_range"].map(len) > 0
    return {
        "villas": int(len(base)),
        "runs_scored": int(len(df)),
        "target1_total": M.regression(base.heat_total, base.pred_total),
        "target1_all_runs": M.regression(df.heat_total, df.pred_total),
        "villa_order_spearman": float(spearmanr(base.heat_total, base.pred_total).statistic),
        "target2_largest_source": M.largest_source(base[PARTS], pred_parts),
        "share_error": M.share_error_pp(base[PARTS], pred_parts),
        "true_shares_mean": M.shares(base[PARTS]).mean().round(4).to_dict(),
        "pred_shares_mean": M.shares(pred_parts).mean().round(4).to_dict(),
        "target3": ranking(df),
        "by_shape": {
            s: {k: v for k, v in r.items() if k in ("cv_rmse_pct", "nmbe_pct", "n")} for s, r in by_shape.items()
        },
        "villas_with_inputs_outside_training": float(flagged.mean()),
        "inputs_most_often_outside": pd.Series([c for f in base["out_of_range"] for c in f])
        .value_counts()
        .head(8)
        .to_dict(),
    }
