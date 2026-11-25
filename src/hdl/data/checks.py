"""Data checks that stop the build when the data look wrong.

They follow the course checklist for any new table (shape, types, missing values, duplicates,
ranges, categories, leakage) and add physics checks on the source simulations.
"""

from __future__ import annotations

import pandas as pd

from ..features import CATEGORICAL, ELEMENTS, FEATURES, NUMERIC, OUTPUT_STEMS, TARGET_TOTAL, TARGETS

US_RANGES = {
    "floor_area_m2": (20, 2_500),
    "stories": (1, 4),
    "wwr": (0, 1),
    "window_u_si": (0.5, 8),
    "window_shgc": (0, 1),
    "wall_solar_abs": (0, 1),
    "roof_solar_abs": (0, 1),
    "infiltration_ach50": (0, 60),
    "cooling_setpoint_c": (15, 32),
    "tmy3_cdd18": (0, 5_000),
    "heat_total": (1, 500_000),
}


def _check(name: str, passed: bool, detail: str) -> dict:
    return {"check": name, "passed": bool(passed), "detail": detail}


def check_us_homes(df: pd.DataFrame) -> list[dict]:
    """Run the checklist on the US homes table; one result (check, passed, detail) per check."""
    out = [_check("shape: enough homes", len(df) >= 50_000, f"{len(df):,} homes x {df.shape[1]} columns")]
    missing_cols = sorted(set(FEATURES + TARGETS + [TARGET_TOTAL]) - set(df.columns))
    out.append(_check("shape: every model column present", not missing_cols, f"missing: {missing_cols}"))
    wrong_types = [c for c in NUMERIC if not pd.api.types.is_float_dtype(df[c])]
    wrong_types += [c for c in CATEGORICAL if not pd.api.types.is_string_dtype(df[c])]
    out.append(_check("types: numeric inputs are numbers, categories are text", not wrong_types, f"{wrong_types}"))
    target_nans = int(df[TARGETS + [TARGET_TOTAL]].isna().sum().sum())
    out.append(_check("missing: no missing heat values", target_nans == 0, f"{target_nans} missing"))
    worst = df[NUMERIC].isna().mean().sort_values(ascending=False)
    out.append(
        _check(
            "missing: no input more than 50% missing",
            worst.iloc[0] <= 0.5,
            f"most missing: {worst.index[0]} {worst.iloc[0]:.1%}",
        )
    )
    dups = int(df["bldg_id"].duplicated().sum())
    out.append(_check("duplicates: one row per home", dups == 0, f"{dups} duplicate homes"))
    bad = []
    for col, (lo, hi) in US_RANGES.items():
        s = df[col].dropna()
        if len(s) and (s.min() < lo or s.max() > hi):
            bad.append(f"{col} [{s.min():.3g}, {s.max():.3g}] outside [{lo}, {hi}]")
    out.append(_check("ranges: values inside physical limits", not bad, "; ".join(bad) or "all inside"))
    levels = {c: df[c].nunique() for c in CATEGORICAL}
    out.append(
        _check(
            "categories: every category has 1-40 levels",
            all(1 <= n <= 40 for n in levels.values()),
            ", ".join(f"{c}={n}" for c, n in levels.items()),
        )
    )
    leaks = [c for c in FEATURES if c.startswith(OUTPUT_STEMS)]
    out.append(_check("leakage: no simulation output used as an input", not leaks, f"{leaks}"))
    gap = (df[[f"heat_{e}" for e in ELEMENTS]].sum(axis=1) - df[TARGET_TOTAL]).abs() / df[TARGET_TOTAL]
    out.append(
        _check(
            "physics: heat elements add up to the total (median gap < 1%)",
            gap.median() < 0.01,
            f"median gap {gap.median():.2%}, 95th percentile {gap.quantile(0.95):.2%}",
        )
    )
    win_pos = (df["heat_windows"] > 0).mean()
    out.append(_check("physics: windows bring heat in for at least 95% of homes", win_pos >= 0.95, f"{win_pos:.1%}"))
    return out


def check_az_upgrades(df: pd.DataFrame, ac_median_change: float) -> list[dict]:
    """Run the checks on the Arizona upgrades table, given the AC upgrade's median heat change; one
    result per check."""
    out = [
        _check("shape: upgrade rows present", len(df) >= 10_000, f"{len(df):,} rows, {df.bldg_id.nunique():,} homes")
    ]
    dups = int(df.duplicated(["bldg_id", "upgrade"]).sum())
    out.append(_check("duplicates: one row per home and upgrade", dups == 0, f"{dups} duplicates"))
    nonpos = int(((df["heat_before"] <= 0) | (df["heat_after"] <= 0)).sum())
    out.append(_check("ranges: heat before and after is positive", nonpos == 0, f"{nonpos} rows not positive"))
    win = df[df["upgrade"] == 17]
    share = float((win["heat_cut"] > 0).mean())
    out.append(_check("physics: better windows cut heat in at least 90% of homes", share >= 0.9, f"{share:.1%}"))
    out.append(
        _check(
            "physics: a more efficient AC changes no heat (median change < 1%)",
            ac_median_change < 0.01,
            f"median change {ac_median_change:.3%}",
        )
    )
    return out
