"""Climate descriptors from an hourly weather file.

The US heat models see climate as numbers (cooling degree-days, summer temperature and humidity,
sunshine), never as US place names. The same formulas are applied to each UAE station's weather
file, so a UAE villa is described to the models exactly as a US home was. The formulas match
`scripts/extract/build_resstock_subset.py::climate_stats`, which produced the training inputs.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config

EPW_COLUMNS = {6: "t", 8: "rh", 13: "ghi", 21: "wind"}  # dry bulb C, relative humidity %, W/m2, m/s


def read_epw(path: Path) -> pd.DataFrame:
    """Hourly weather from an EnergyPlus EPW file (8 header lines, 8,760 rows)."""
    raw = pd.read_csv(path, skiprows=8, header=None, usecols=[1, 2, 3, *EPW_COLUMNS])
    raw = raw.rename(columns={1: "month", 2: "day", 3: "hour", **EPW_COLUMNS})
    # typical-year files mix years; give every row the same non-leap year
    raw["date_time"] = pd.to_datetime({"year": 2001, "month": raw["month"], "day": raw["day"], "hour": raw["hour"] - 1})
    return raw


def climate_stats(w: pd.DataFrame) -> dict[str, float]:
    """Climate descriptors of hourly weather (`read_epw`): degree-days, summer heat and humidity, yearly sun, wind."""
    t, rh, ghi = w["t"], w["rh"], w["ghi"]
    psat = 6.112 * np.exp(17.62 * t / (243.12 + t))  # hPa, Magnus formula
    pv = rh / 100 * psat
    wg = 622 * pv / (1013.25 - pv)  # humidity ratio, g/kg, sea-level pressure
    tday = t.groupby(w["date_time"].dt.floor("D")).mean()
    jja = w["date_time"].dt.month.isin([6, 7, 8])
    return {
        "cdd18": float((tday - 18.3).clip(lower=0).sum()),
        "hdd18": float((18.3 - tday).clip(lower=0).sum()),
        "cdh26": float((t - 26).clip(lower=0).sum()),
        "t_mean": float(t.mean()),
        "t_mean_jja": float(t[jja].mean()),
        "t_cool_design_0p4": float(t.quantile(0.996)),
        "w_mean_jja_gkg": float(wg[jja].mean()),
        "rh_mean_jja": float(rh[jja].mean()),
        "ghi_annual_kwh_m2": float(ghi.sum() / 1000),
        "wind_mean": float(w["wind"].mean()),
    }


def abu_dhabi() -> dict[str, float]:
    """Climate descriptors of the Abu Dhabi typical-year weather file, with the US models' tmy3_ prefix."""
    return {f"tmy3_{k}": v for k, v in climate_stats(read_epw(config.WEATHER_EPW)).items()}
