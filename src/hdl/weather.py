"""Weather stations: one typical-year file per climate zone (Climate.OneBuilding.org TMYx 2011-2025).

For a villa's `location` this gives the EnergyPlus weather file, the station's site details, its
0.4% cooling design day (for a station without a published one, the nearest station's: design_day.py)
and the climate descriptors the models use.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from . import config
from .design import option_values, schema

WEATHER_DIR = config.DATA_DIR / "weather"


def locations() -> list[str]:
    return list(schema()["properties"]["location"]["enum"])


def stem(location: str) -> str:
    return option_values("location", location)["weather"]


def epw_path(location: str) -> Path:
    return WEATHER_DIR / f"{stem(location)}.epw"


def ddy_path(location: str) -> Path:
    return WEATHER_DIR / f"{stem(location)}.ddy"


def available(location: str) -> bool:
    """True when the zone can be simulated: its .epw and .ddy files, and its design-day lender's .ddy."""
    from .design_day import LENDERS

    lender = LENDERS.get(location)
    own = epw_path(location).exists() and ddy_path(location).exists()
    return own and (lender is None or ddy_path(lender).exists())


@cache
def site(location: str) -> tuple:
    """(name, latitude, longitude, time zone, elevation) from the EPW header, for Site:Location."""
    header = epw_path(location).read_text(encoding="latin-1").splitlines()[0].split(",")
    _, city, _state, _country, _src, wmo, lat, lon, tz, elev = header[:10]
    return (f"{city} {wmo}", float(lat), float(lon), float(tz), float(elev))


@cache
def cooling_design_day(location: str) -> str:
    """The published ASHRAE 0.4% cooling design day the villa is sized on: its station's, or for a
    station not in the ASHRAE tables (Al Hamra, for Al Dhafra) the nearest station's (design_day.py)."""
    from . import design_day

    return design_day.cooling_design_day(location)


@cache
def climate(location: str) -> dict[str, float]:
    """Climate descriptors with the US models' `tmy3_` prefix (same formulas as their training data)."""
    from .climate import climate_stats, read_epw

    return {f"tmy3_{k}": v for k, v in climate_stats(read_epw(epw_path(location))).items()}
