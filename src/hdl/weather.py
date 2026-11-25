"""Weather stations: one typical-year file per climate zone (Climate.OneBuilding.org TMYx 2011-2025).

For a villa's `location` this gives the EnergyPlus weather file, the station's site details and the
climate descriptors the models use. The 0.4% cooling design day the villa is sized on is picked by
design_day.py, which reads these files (this module does not import it).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from . import config
from .design import option_values, schema

WEATHER_DIR = config.DATA_DIR / "weather"
# A station not in the ASHRAE tables -> the nearest station that is, whose published design day it borrows
# (design_day.py; tests/test_design_day.py checks the distance). Fixed here so the choice never depends on
# which weather files happen to be present.
LENDERS = {"al_dhafra": "abu_dhabi"}


def locations() -> list[str]:
    """The villa locations (climate zones) the design schema offers, in schema order."""
    return list(schema()["properties"]["location"]["enum"])


def stem(location: str) -> str:
    """Name, without extension, of the location's weather files (.epw and .ddy)."""
    return option_values("location", location)["weather"]


def epw_path(location: str) -> Path:
    """The location's typical-year weather file (.epw)."""
    return WEATHER_DIR / f"{stem(location)}.epw"


def ddy_path(location: str) -> Path:
    """The location's design-day file (.ddy)."""
    return WEATHER_DIR / f"{stem(location)}.ddy"


def available(location: str) -> bool:
    """True when the zone can be simulated: its .epw and .ddy files, and its design-day lender's .ddy."""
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
def climate(location: str) -> dict[str, float]:
    """Climate descriptors with the US models' `tmy3_` prefix (same formulas as their training data)."""
    from .climate import climate_stats, read_epw

    return {f"tmy3_{k}": v for k, v in climate_stats(read_epw(epw_path(location))).items()}
