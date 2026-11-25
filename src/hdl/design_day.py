"""Which ASHRAE 0.4% cooling design day a villa is sized on.

EnergyPlus sizes the air conditioner (the peak model's target) on the station's published ASHRAE 0.4%
cooling design day ("Ann Clg .4% Condns DB=>MWB" in its .ddy file). Al Hamra Aux AP, the station for
Al Dhafra, is not in the ASHRAE tables, so its .ddy file has no such day, and its own hours are a poor
basis for one: ten of its twelve typical months are reanalysis fill (the EPW header lists ERA5 and only
May and July carry whole-degree station readings), which smooths the daily highs. A day derived from
them came out about 1-2 C too mild. Al Dhafra villas are therefore sized on the published day of the
nearest station that has one, Abu Dhabi International Airport (data/weather/README.md).
"""

from __future__ import annotations

import math
from functools import cache

from . import weather

LABEL = "Ann Clg .4% Condns DB=>MWB"
LENDERS = weather.LENDERS  # a station without a published day -> the station whose day it borrows


def _ddy(location: str) -> str:
    return weather.ddy_path(location).read_text(encoding="latin-1")


def has_published_day(location: str) -> bool:
    """True if the station's .ddy file carries the published ASHRAE 0.4% cooling design day."""
    return any(LABEL in line.split("!")[0] for line in _ddy(location).splitlines())


def _distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = [(math.radians(x), math.radians(y)) for x, y in (a, b)]
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def nearest_published(location: str) -> str:
    """The nearest other station with a published day, by great-circle distance between EPW coordinates
    (how LENDERS was chosen)."""
    here = weather.site(location)[1:3]
    refs = [z for z in weather.locations() if z != location and weather.available(z) and has_published_day(z)]
    return min(refs, key=lambda z: _distance_km(here, weather.site(z)[1:3]))


@cache
def source(location: str) -> str:
    """The location whose published design day `location` uses: its own if its .ddy file has one, else
    its lender's (LENDERS)."""
    if has_published_day(location):
        return location
    lender = LENDERS.get(location)
    if lender is None or not has_published_day(lender):
        raise ValueError(f"{location} has no published design day and no station to borrow one from")
    return lender


@cache
def cooling_design_day(location: str) -> str:
    """The published ASHRAE 0.4% cooling design day a villa at `location` is sized on, as the
    SizingPeriod:DesignDay object copied unchanged from the source station's .ddy file: its own station's,
    or for a station not in the ASHRAE tables (Al Hamra, for Al Dhafra) its lender's."""
    from .sim.idf import ddy_cooling_design_day

    return ddy_cooling_design_day(_ddy(source(location)), LABEL)
