"""Which design changes matter most for heat in UAE villas: straight from the simulations, not the model.

Uses the test set: villas whose region, age, plan shape and size follow the real UAE villa stock (other
choices assumed or random), each simulated as built and with every single change that fits it. For each
change: the median cut in yearly heat, its spread, and how often it is the best change for a villa. For each
heat element: its median share of the heat, overall and by region.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..design import change_catalog
from ..uae_model import ELEMENTS


def findings(df: pd.DataFrame) -> dict:
    """Each change's cut in yearly heat (median and spread) and each element's share of the heat, overall
    and by region, from the test runs in `df`."""
    base = df[df["change_id"] == "base"].set_index("villa_id")
    changes = df[(df["change_id"] != "base") & df["villa_id"].isin(base.index)].copy()
    before = changes["villa_id"].map(base["heat_total"])
    changes["cut_pct"] = 100 * (before - changes["heat_total"]) / before
    changes["cut_kwh_m2"] = (before - changes["heat_total"]) / changes["floor_area_m2"]
    catalogue = {c["id"]: c for c in change_catalog()}
    changes["cost"] = changes["change_id"].map(lambda c: catalogue[c]["cost"])

    best = changes.loc[changes.groupby("villa_id")["cut_pct"].idxmax()]
    best_free = changes[changes["cost"] == "free"]
    best_free = best_free.loc[best_free.groupby("villa_id")["cut_pct"].idxmax()]
    villas = int(changes["villa_id"].nunique())

    per_change = []
    for cid, g in changes.groupby("change_id"):
        per_change.append(
            {
                "change_id": cid,
                "label": catalogue[cid]["label"],
                "cost": catalogue[cid]["cost"],
                "villas": int(len(g)),
                "cut_pct_median": float(g["cut_pct"].median()),
                "cut_pct_p25": float(g["cut_pct"].quantile(0.25)),
                "cut_pct_p75": float(g["cut_pct"].quantile(0.75)),
                "cut_kwh_per_m2_median": float(g["cut_kwh_m2"].median()),
                "best_for_share": float((best["change_id"] == cid).sum() / villas),
                "best_free_for_share": float((best_free["change_id"] == cid).sum() / villas)
                if g["cost"].iloc[0] == "free"
                else 0.0,
                "adds_heat_share": float((g["cut_pct"] < 0).mean()),
            }
        )
    per_change.sort(key=lambda r: -r["cut_pct_median"])

    shares = base[[f"heat_{e}" for e in ELEMENTS]].div(base["heat_total"], axis=0) * 100
    shares.columns = ELEMENTS
    largest = shares.idxmax(axis=1)
    return {
        "villas": villas,
        "runs": int(len(changes) + len(base)),
        "heat_kwh_per_m2_median": float((base["heat_total"] / base["floor_area_m2"]).median()),
        "element_share_pct_median": {e: float(shares[e].median()) for e in ELEMENTS},
        "largest_source_share": {e: float((largest == e).mean()) for e in ELEMENTS},
        "by_region": {
            z: {
                "villas": int(len(g)),
                "heat_kwh_per_m2_median": float((g["heat_total"] / g["floor_area_m2"]).median()),
                "element_share_pct_median": {e: float(shares.loc[g.index, e].median()) for e in ELEMENTS},
            }
            for z, g in base.groupby("location")
        },
        "best_change_cut_pct_median": float(best["cut_pct"].median()),
        "best_free_change_cut_pct_median": float(best_free["cut_pct"].median()) if len(best_free) else float("nan"),
        "changes": per_change,
        "note": "EnergyPlus results of the test villas (data/uae_testset); no model is involved.",
    }


def top_lines(f: dict, n: int = 5) -> list[str]:
    """A few plain sentences for the console."""
    lines = [f"{f['villas']} villas: median {f['heat_kwh_per_m2_median']:.0f} kWh of heat per m2 a year"]
    for c in f["changes"][:n]:
        lines.append(
            f"  {c['label']}: median cut {c['cut_pct_median']:.1f}% ({c['cut_pct_p25']:.1f}-{c['cut_pct_p75']:.1f}%), "
            f"best change for {c['best_for_share']:.0%} of villas"
        )
    share = f["element_share_pct_median"]
    lines.append("  heat shares (median): " + ", ".join(f"{e} {share[e]:.0f}%" for e in np.array(ELEMENTS)))
    return lines
