"""Findings: the change medians and 'best change' shares, on a tiny table with known answers."""

import pandas as pd
import pytest

from hdl.evaluation.findings import findings
from hdl.uae_model import ELEMENTS


def _villa(vid, base, cuts, location="dubai"):
    rows = [{"villa_id": vid, "change_id": "base", "heat_total": base}]
    rows += [{"villa_id": vid, "change_id": c, "heat_total": base * (1 - cut)} for c, cut in cuts.items()]
    for r in rows:
        r |= {"floor_area_m2": 100.0, "location": location}
        r |= {f"heat_{e}": r["heat_total"] / len(ELEMENTS) for e in ELEMENTS}
    return rows


def test_medians_and_best_change_shares():
    df = pd.DataFrame(
        _villa("a", 1000.0, {"glass_lowe_solar": 0.20, "turn_90": 0.05, "walls_light": -0.01})
        + _villa("b", 2000.0, {"glass_lowe_solar": 0.10, "turn_90": 0.15, "walls_light": 0.02}, "al_ain")
    )
    f = findings(df)
    by = {c["change_id"]: c for c in f["changes"]}
    assert f["villas"] == 2 and f["runs"] == 8
    assert by["glass_lowe_solar"]["cut_pct_median"] == pytest.approx(15.0)
    assert by["glass_lowe_solar"]["best_for_share"] == 0.5 and by["turn_90"]["best_for_share"] == 0.5
    assert by["turn_90"]["best_free_for_share"] == 1.0  # the only free change here
    assert by["walls_light"]["adds_heat_share"] == 0.5
    assert f["changes"][0]["change_id"] == "glass_lowe_solar"  # largest median cut first
    assert set(f["by_region"]) == {"dubai", "al_ain"}
