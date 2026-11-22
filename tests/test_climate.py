"""Unit tests: climate descriptors, checked on a made-up constant climate and on the Abu Dhabi file."""

import pandas as pd
import pytest

from hdl import climate


def test_constant_climate_gives_hand_calculated_degree_days():
    hours = pd.date_range("2001-01-01", periods=8760, freq="h")
    w = pd.DataFrame({"date_time": hours, "t": 28.0, "rh": 50.0, "ghi": 100.0, "wind": 3.0})
    s = climate.climate_stats(w)
    assert s["cdd18"] == pytest.approx((28.0 - 18.3) * 365)
    assert s["hdd18"] == 0.0
    assert s["cdh26"] == pytest.approx(2.0 * 8760)
    assert s["ghi_annual_kwh_m2"] == pytest.approx(876.0)


def test_abu_dhabi_weather_file_is_read_whole_and_looks_like_abu_dhabi():
    w = climate.read_epw(climate.config.WEATHER_EPW)
    assert len(w) == 8760
    s = climate.abu_dhabi()
    assert 3_800 < s["tmy3_cdd18"] < 4_100  # far above the hottest US home in the training data (2,941)
    assert 35.0 < s["tmy3_t_mean_jja"] < 37.0
    assert 2_100 < s["tmy3_ghi_annual_kwh_m2"] < 2_350
