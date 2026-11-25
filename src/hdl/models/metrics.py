"""Evaluation metrics. Each one is checked against hand-computed values in `tests/test_metrics.py`."""

from __future__ import annotations

import numpy as np
import pandas as pd


def regression(y, p) -> dict[str, float]:
    """CV(RMSE) and NMBE (ASHRAE Guideline 14 formulas), R2, and the share of homes within 10%."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = p - y
    mean = y.mean()
    rmse = float(np.sqrt(np.mean(err**2)))
    rel = np.abs(err) / np.abs(y)
    spread = float(np.sum((y - mean) ** 2))
    return {
        "n": int(len(y)),
        "mean": float(mean),
        "rmse": rmse,
        "cv_rmse_pct": 100.0 * rmse / mean,
        "nmbe_pct": 100.0 * err.sum() / (len(y) * mean),
        "r2": float(1.0 - np.sum(err**2) / spread) if spread > 0 else float("nan"),  # undefined for one value
        "median_abs_pct_error": 100.0 * float(np.median(rel)),
        "within_10pct": float(np.mean(rel <= 0.10)),
    }


def shares(parts: pd.DataFrame) -> pd.DataFrame:
    """Each element's share of the summed heat (rows sum to 1)."""
    total = parts.sum(axis=1).replace(0, np.nan)
    return parts.div(total, axis=0)


def share_error_pp(true_parts: pd.DataFrame, pred_parts: pd.DataFrame, min_total: float = 0.0) -> dict[str, float]:
    """Error in the shares a user sees, in percentage points (mean, median, 90th percentile over homes).

    Homes whose true yearly heat is below `min_total` are left out: when a home barely needs cooling,
    elements that remove heat (negative values) make its shares meaningless.
    """
    keep = true_parts.sum(axis=1) >= min_total
    t, p = true_parts[keep], pred_parts.set_axis(true_parts.columns, axis=1)[keep]
    per_home = ((shares(p) - shares(t)).abs() * 100.0).mean(axis=1)
    return {
        "mean_pp": float(per_home.mean()),
        "median_pp": float(per_home.median()),
        "p90_pp": float(per_home.quantile(0.9)),
        "homes_scored": int(keep.sum()),
        "homes_left_out": int((~keep).sum()),
    }


def largest_source(true_parts: pd.DataFrame, pred_parts: pd.DataFrame) -> dict:
    """How often the element letting in the most heat is named correctly; macro F1 over elements."""
    t = true_parts.idxmax(axis=1).to_numpy()
    p = pred_parts.set_axis(true_parts.columns, axis=1).idxmax(axis=1).to_numpy()
    labels = sorted(set(t) | set(p))
    f1s = []
    for lab in labels:
        tp = np.sum((p == lab) & (t == lab))
        fp = np.sum((p == lab) & (t != lab))
        fn = np.sum((p != lab) & (t == lab))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    counts = pd.Series(t).value_counts(normalize=True).round(4).to_dict()
    return {"accuracy": float(np.mean(t == p)), "macro_f1": float(np.mean(f1s)), "true_class_shares": counts}


def top_k_hit(true_cut: dict[str, float], pred_cut: dict[str, float], k: int = 3) -> bool:
    """Is the change with the largest true heat cut among the k changes predicted to cut the most?"""
    best = max(true_cut, key=true_cut.__getitem__)
    ranked = sorted(pred_cut, key=pred_cut.__getitem__, reverse=True)[:k]
    return best in ranked


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion."""
    if n == 0:
        return (float("nan"), float("nan"))
    phat = successes / n
    denom = 1 + z**2 / n
    centre = (phat + z**2 / (2 * n)) / denom
    half = z * np.sqrt(phat * (1 - phat) / n + z**2 / (4 * n**2)) / denom
    return (float(centre - half), float(centre + half))


def mean_std(values: list[float]) -> dict[str, float]:
    """Mean and standard deviation (sample; 0 for a single value) of a list of scores, and their count."""
    a = np.asarray(values, float)
    return {"mean": float(a.mean()), "std": float(a.std(ddof=1)) if len(a) > 1 else 0.0, "runs": int(len(a))}
