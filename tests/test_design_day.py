"""Which published ASHRAE 0.4% cooling design day each region's villas are sized on."""

import pandas as pd

from hdl import design_day as dd
from hdl import weather
from hdl.sim.idf import ddy_cooling_design_day


def test_six_stations_carry_their_own_published_day_and_al_hamra_does_not():
    assert {z: dd.has_published_day(z) for z in weather.locations()} == {
        z: z != "al_dhafra" for z in weather.locations()
    }


def test_every_other_region_is_sized_on_its_own_station_day():
    for z in weather.locations():
        if z == "al_dhafra":
            continue
        assert dd.source(z) == z
        own = ddy_cooling_design_day(weather.ddy_path(z).read_text(encoding="latin-1"))
        assert weather.cooling_design_day(z) == own


def test_al_dhafra_is_sized_on_the_nearest_published_day():
    assert dd.LENDERS == {"al_dhafra": "abu_dhabi"}
    assert dd.nearest_published("al_dhafra") == "abu_dhabi"  # about 225 km east; the next is over 300 km
    assert dd.source("al_dhafra") == "abu_dhabi"
    day = weather.cooling_design_day("al_dhafra")
    assert day == weather.cooling_design_day("abu_dhabi")
    assert "Abu.Dhabi.Intl.AP Ann Clg .4% Condns DB=>MWB" in day and "45.2" in day


def test_a_zone_whose_lender_lacks_its_design_day_file_is_not_available(monkeypatch):
    real = weather.ddy_path
    monkeypatch.setattr(weather, "ddy_path", lambda z: real(z).with_suffix(".missing") if z == "abu_dhabi" else real(z))
    assert not weather.available("al_dhafra")  # deferred, never sized on a farther station
    assert weather.available("dubai")


def test_the_published_day_is_copied_whole_past_a_semicolon_in_a_comment():
    day = weather.cooling_design_day("abu_dhabi")  # its wind-direction comment holds "{Degrees; N=0, S=180}"
    last_line_code = day.rstrip().splitlines()[-1].split("!")[0].rstrip()
    assert day.strip().startswith("SizingPeriod:DesignDay,") and last_line_code.endswith(";")
    assert "ASHRAETau2017" in day and "0.774" in day and "1.423" in day


def test_al_hamra_hours_are_mostly_reanalysis_fill_which_is_why_its_own_hours_are_not_used():
    """Station reports carry whole-degree temperatures; ERA5 fill does not. At Al Hamra only May and
    July look like station reports, at Abu Dhabi every month does (data/weather/README.md)."""

    def whole_degree_share_by_month(location):
        df = pd.read_csv(weather.epw_path(location), skiprows=8, header=None, usecols=[1, 6, 7])
        df.columns = ["month", "db", "dp"]
        return ((df["db"] % 1 == 0) & (df["dp"] % 1 == 0)).groupby(df["month"]).mean()

    hamra, abu_dhabi = whole_degree_share_by_month("al_dhafra"), whole_degree_share_by_month("abu_dhabi")
    assert sorted(hamra[hamra > 0.2].index) == [5, 7]
    assert (abu_dhabi > 0.2).all()
