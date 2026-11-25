"""Build the model tables from the source extracts with SQL (DuckDB).

Inputs, in `data/source/` (provenance, versions and licences in `data/README.md`):
- resstock_component_loads_hot.parquet: US homes in hot climates with their cooling heat split into
  20 components (ResStock v3.0.0 component loads, typical-year TMY3 weather).
- resstock_hot_sfd.parquet: the same kind of homes in ResStock 2025 Release 1 (2018 weather).
- resstock_upgrades_AZ.parquet: Arizona homes from 2025 Release 1 re-simulated with single upgrades.

Outputs, in `data/processed/`:
- us_homes.parquet: one row per home: model inputs, heat by element (7 groups) and total heat.
- az_upgrades.parquet: one row per (home, single upgrade that applies): heat before and after.

Running twice gives byte-identical outputs (checked by `tests/test_data_build.py`).
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from .. import config
from ..constants import ORIENT_DECIMALS
from ..features import CATEGORICAL, ELEMENT_COMPONENTS, NUMERIC

SOURCE = config.DATA_DIR / "source"
PROCESSED = config.DATA_DIR / "processed"

# Single upgrades in the Arizona set that change how much heat enters the home (upgrade id -> label).
# Upgrade 3 (a more efficient air conditioner) changes the electricity, not the heat; it is kept out of
# the ranking and used as a physics check instead.
HEAT_UPGRADES = {
    11: "Air sealing with drill-and-fill wall insulation",
    12: "Attic floor insulation (R-60)",
    13: "Duct sealing and insulation",
    14: "Drill-and-fill wall insulation with air sealing",
    17: "ENERGY STAR windows",
    29: "General air sealing",
}


ROUNDED = {"orient_sin", "orient_cos"}


def _q(path: Path) -> str:
    return "'" + path.as_posix().replace("'", "''") + "'"


def us_homes_sql(source: Path) -> str:
    """SQL for us_homes.parquet: one row per hot-climate home, with its model inputs and its heat by
    element and in total (kWh a year)."""
    elements = ",\n  ".join(
        "(" + " + ".join(f"COALESCE(cl_{c}_kwh, 0)" for c in comps) + f") AS heat_{e}"
        for e, comps in ELEMENT_COMPONENTS.items()
    )
    # sin/cos of the orientation are rounded so that, for example, cos(90 deg) is exactly 0 instead of
    # 6e-17: browser models compare in single precision, and such noise flips splits at zero.
    numeric = ",\n  ".join(
        f"ROUND(CAST({c} AS DOUBLE), {ORIENT_DECIMALS}) AS {c}" if c in ROUNDED else f"CAST({c} AS DOUBLE) AS {c}"
        for c in NUMERIC
    )
    categorical = ",\n  ".join(f"CAST({c} AS VARCHAR) AS {c}" for c in CATEGORICAL)
    return f"""
SELECT
  CAST(bldg_id AS BIGINT) AS bldg_id, state, county, iecc_zone, ba_climate_zone,
  {numeric},
  {categorical},
  {elements},
  CAST(cool_load_delivered_kwh AS DOUBLE) AS heat_total
FROM read_parquet({_q(source / "resstock_component_loads_hot.parquet")})
WHERE hot_core AND cool_load_delivered_kwh > 0
ORDER BY bldg_id
"""


def az_upgrades_sql(source: Path) -> str:
    """SQL for az_upgrades.parquet: one row per Arizona home and heat upgrade that applies, with its
    heat before and after (kWh a year)."""
    ids = ", ".join(str(i) for i in sorted(HEAT_UPGRADES))
    return f"""
SELECT
  u.bldg_id, u.upgrade, u.upgrade_name,
  b.cool_load_kwh AS heat_before,
  u.cool_load_kwh AS heat_after,
  b.cool_load_kwh - u.cool_load_kwh AS heat_cut,
  u.set_windows, u.set_insulation_wall, u.set_insulation_ceiling, u.set_infiltration,
  u.set_infiltration_reduction, u.set_duct_leakage_and_insulation
FROM read_parquet({_q(source / "resstock_upgrades_AZ.parquet")}) AS u
JOIN read_parquet({_q(source / "resstock_hot_sfd.parquet")}) AS b USING (bldg_id)
WHERE u.applicable AND u.single_measure AND u.upgrade IN ({ids}) AND b.cool_load_kwh > 0
ORDER BY u.bldg_id, u.upgrade
"""


def ac_upgrade_heat_change_sql(source: Path) -> str:
    """Median relative heat change of the air-conditioner efficiency upgrade (should be about zero)."""
    return f"""
SELECT median(abs(u.cool_load_kwh - b.cool_load_kwh) / b.cool_load_kwh) AS median_rel_change, count(*) AS n
FROM read_parquet({_q(source / "resstock_upgrades_AZ.parquet")}) AS u
JOIN read_parquet({_q(source / "resstock_hot_sfd.parquet")}) AS b USING (bldg_id)
WHERE u.applicable AND u.upgrade = 3 AND b.cool_load_kwh > 0
"""


def build(source: Path = SOURCE, out: Path = PROCESSED) -> dict[str, Path]:
    """Run the SQL builds and write the processed tables. Returns their paths."""
    out.mkdir(parents=True, exist_ok=True)
    paths = {"us_homes": out / "us_homes.parquet", "az_upgrades": out / "az_upgrades.parquet"}
    with duckdb.connect() as con:
        con.execute("SET threads TO 1")  # single thread keeps the row order and file bytes reproducible
        for name, sql in (("us_homes", us_homes_sql(source)), ("az_upgrades", az_upgrades_sql(source))):
            con.execute(f"COPY ({sql}) TO {_q(paths[name])} (FORMAT PARQUET, COMPRESSION ZSTD)")
    return paths
