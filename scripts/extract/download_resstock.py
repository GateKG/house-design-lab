"""Reproducible downloader for NREL ResStock 2025 Release 1 (AMY2018) data used by House Design Lab.

Downloads (public, no credentials, from the OEDI data lake on AWS S3):
  * data_dictionary.tsv, enumeration_dictionary.tsv, upgrades_lookup.json,
    README_resstock_2025_1.pdf, Column Name Crosswalk.csv  -> data/raw/resstock/
  * baseline (upgrade0) metadata_and_annual_results parquet for hot states
  * selected envelope / AC upgrade parquet files for upgrade states
  * AMY2018 hourly county weather CSVs for counties with hot-climate single-family homes
    -> data/raw/resstock/   (git-ignored; large)

Usage:
  python download_resstock.py                 # default states / upgrades
  python download_resstock.py --states AZ TX --upgrade-states AZ --dry-run

Files already present with the same size are skipped. Content-Length is checked
before download and the run aborts if the planned total exceeds --max-gb.
Licence of the data: CC BY 4.0 (NREL / OEDI).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

BASE = (
    "https://oedi-data-lake.s3.amazonaws.com/nrel-pds-building-stock/"
    "end-use-load-profiles-for-us-building-stock/2025/resstock_amy2018_release_1"
)
PROJECT = Path(__file__).resolve().parents[2]
DICT_DIR = PROJECT / "data" / "raw" / "resstock"
CACHE_DIR = PROJECT / "data" / "raw" / "resstock"

DOC_FILES = [
    "data_dictionary.tsv",
    "enumeration_dictionary.tsv",
    "upgrades_lookup.json",
    "README_resstock_2025_1.pdf",
    "Column Name Crosswalk.csv",
]
# Hot states (IECC zones 1A-3B present). Baseline files are 4-55 MB each.
DEFAULT_STATES = ["AZ", "TX", "FL", "NV", "LA", "NM", "GA", "CA", "AL", "MS", "SC", "OK"]
# Envelope + AC upgrades relevant to homeowner design decisions (see upgrades_lookup.json)
DEFAULT_UPGRADES = [3, 11, 12, 13, 14, 15, 16, 17, 29, 30]
DEFAULT_UPGRADE_STATES = ["AZ"]


def state_url(state: str, upgrade: int) -> str:
    return f"{BASE}/metadata_and_annual_results/by_state/full/parquet/state={state}/{state}_upgrade{upgrade}.parquet"


def head_size(url: str) -> int:
    r = requests.head(url, timeout=60)
    r.raise_for_status()
    return int(r.headers.get("Content-Length", 0))


def download(url: str, dest: Path, expected: int) -> None:
    if dest.exists() and dest.stat().st_size == expected:
        print(f"  skip (exists) {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    tmp.replace(dest)
    print(f"  ok   {dest.name} ({expected / 1e6:.1f} MB)")


HOT_ZONES = ["1A", "2A", "2B", "3B"]


def weather_plan(states: list[str]) -> list[tuple[str, Path]]:
    """County AMY2018 weather (hourly CSV, ~0.5 MB each) for counties that contain
    hot-climate single-family detached homes. Needs the baseline files first, so the
    baseline files are downloaded here if missing."""
    import pandas as pd

    out = []
    for s in states:
        f = CACHE_DIR / "baseline" / f"{s}_upgrade0.parquet"
        if not f.exists():
            download(state_url(s, 0), f, head_size(state_url(s, 0)))
        df = pd.read_parquet(
            f, columns=["in.county", "in.geometry_building_type_recs", "in.ashrae_iecc_climate_zone_2004"]
        )
        m = (df["in.geometry_building_type_recs"] == "Single-Family Detached") & df[
            "in.ashrae_iecc_climate_zone_2004"
        ].isin(HOT_ZONES)
        for c in sorted(df.loc[m, "in.county"].unique()):
            out.append((f"{BASE}/weather/state={s}/{c}_2018.csv", CACHE_DIR / "weather" / f"{c}_2018.csv"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--states", nargs="+", default=DEFAULT_STATES)
    ap.add_argument("--upgrade-states", nargs="*", default=DEFAULT_UPGRADE_STATES)
    ap.add_argument("--upgrades", nargs="*", type=int, default=DEFAULT_UPGRADES)
    ap.add_argument("--max-gb", type=float, default=4.0)
    ap.add_argument("--workers", type=int, default=16, help="parallel HTTP connections")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--no-weather", action="store_true", help="skip the AMY2018 county weather CSVs for hot single-family counties"
    )
    a = ap.parse_args(argv)

    plan: list[tuple[str, Path]] = []
    for f in DOC_FILES:
        plan.append((f"{BASE}/{requests.utils.quote(f)}", DICT_DIR / f))
    for s in a.states:
        plan.append((state_url(s, 0), CACHE_DIR / "baseline" / f"{s}_upgrade0.parquet"))
    for s in a.upgrade_states:
        for u in a.upgrades:
            plan.append((state_url(s, u), CACHE_DIR / "upgrades" / f"{s}_upgrade{u}.parquet"))

    if not a.no_weather:
        plan += weather_plan(a.states)

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(a.workers) as ex:
        sizes = list(ex.map(lambda pd_: head_size(pd_[0]), plan))
    total = sum(sizes)
    print(f"Planned: {len(plan)} files, {total / 1e9:.2f} GB")
    if total > a.max_gb * 1e9:
        print(f"ABORT: exceeds --max-gb {a.max_gb}")
        return 1
    if a.dry_run:
        for (url, _dest), s in zip(plan, sizes, strict=True):
            print(f"  {s / 1e6:8.1f} MB  {url}")
        return 0
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(lambda args: download(*args), [(u, d, s) for (u, d), s in zip(plan, sizes, strict=True)]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
