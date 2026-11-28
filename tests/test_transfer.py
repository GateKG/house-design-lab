"""Unit tests: describing a UAE villa in the US models' terms, and the out-of-range warning."""

import math

import pytest

from hdl import design as dz
from hdl import features as F
from hdl import transfer as T

CLIMATE = {f"tmy3_{k}": 1.0 for k in ["cdd18", "hdd18", "cdh26", "t_mean", "t_mean_jja", "t_cool_design_0p4",
                                       "w_mean_jja_gkg", "rh_mean_jja", "ghi_annual_kwh_m2", "wind_mean"]}  # fmt: skip


def test_insulation_becomes_an_added_r_value():
    assert T.added_r_ip(2.2, T.BASE_WALL_R_SI) == pytest.approx(0.0)
    assert T.added_r_ip(0.32, T.BASE_WALL_R_SI) == pytest.approx((1 / 0.32 - 1 / 2.2) * 5.678)
    assert T.added_r_ip(0.14, T.BASE_ROOF_R_SI) > T.added_r_ip(0.30, T.BASE_ROOF_R_SI) > 0


def test_every_model_input_is_filled_for_a_villa():
    row = T.us_features(dz.defaults(), CLIMATE)
    assert set(F.FEATURES) <= set(row)


def test_glass_share_is_the_area_weighted_average():
    glass = {"glass_front_pct": 40, "glass_back_pct": 20, "glass_left_pct": 20, "glass_right_pct": 20}
    row = T.us_features(dz.defaults() | glass, CLIMATE)
    assert 0.20 < row["wwr"] < 0.40
    assert row["window_solar_aperture_m2"] == pytest.approx(row["window_area_m2"] * 0.80)


def test_front_direction_becomes_the_orientation_angle():
    row = T.us_features(dz.defaults() | {"front_faces": "W"}, CLIMATE)
    assert row["orient_sin"] == pytest.approx(-1.0)
    assert row["orient_cos"] == pytest.approx(0.0, abs=1e-12)


def test_a_courtyard_has_more_wall_per_m2_than_a_box():
    box = T.us_features(dz.defaults() | {"shape": "box"}, CLIMATE)
    court = T.us_features(dz.defaults() | {"shape": "courtyard"}, CLIMATE)
    assert court["envelope_to_floor"] > box["envelope_to_floor"]


def test_out_of_range_inputs_are_flagged():
    ranges = {"tmy3_cdd18": [0.0, 2941.0], "wwr": [0.06, 0.30]}
    assert T.out_of_range({"tmy3_cdd18": 3931.0, "wwr": 0.2}, ranges) == ["tmy3_cdd18"]
    assert T.out_of_range({"tmy3_cdd18": 2000.0, "wwr": math.nan}, ranges) == []


def test_the_us_model_gets_the_simulators_own_household():
    """The thermostat and the number of people match what every UAE EnergyPlus run used."""
    from hdl.sim import spec

    design = dz.defaults()
    simulated = spec.to_spec(design)
    row = T.us_features(design, CLIMATE)
    assert row["cooling_setpoint_c"] == simulated["cool_sp"] == 22.0
    assert row["occupants"] == pytest.approx(simulated["people_per_m2"] * row["floor_area_m2"])
    assert row["occupants"] == pytest.approx(9 / 365 * row["floor_area_m2"], rel=1e-3)
