"""Unit tests: turning a design into an EnergyPlus model (no EnergyPlus needed)."""

import math

import pytest

from hdl import design as dz
from hdl.sim import geometry as geo
from hdl.sim import idf
from hdl.sim.spec import north_axis, to_spec


@pytest.mark.parametrize(
    ("front", "axis"), [("W", 0.0), ("N", 90.0), ("E", 180.0), ("S", 270.0), ("NW", 45.0), ("SW", 315.0)]
)
def test_north_axis_turns_the_front_to_the_chosen_direction(front, axis):
    assert north_axis(front) == axis


@pytest.mark.parametrize("front", ["N", "E", "S", "W"])
def test_front_wall_ends_up_facing_the_chosen_direction(front):
    assert geo.true_orientation(geo.SIDE_AZ["W"], north_axis(front)) == front


@pytest.mark.parametrize("shape", ["box", "long_box", "l", "u", "courtyard"])
@pytest.mark.parametrize(("area", "floors"), [(250, 2), (900, 2), (250, 1), (600, 1)])
def test_every_shape_builds_at_every_size(shape, area, floors):
    design = dz.defaults() | {"shape": shape, "floor_area_m2": area, "floors": floors}
    text, meta = idf.build(to_spec(design))
    assert math.isclose(meta["floor_area_m2"], area, rel_tol=1e-9)
    assert text.count("\nZone,") + text.startswith("Zone,") >= floors
    assert "FenestrationSurface:Detailed" in text


def test_window_shares_match_the_design():
    design = dz.defaults() | {"shape": "box", "front_faces": "W", "glass_front_pct": 40, "glass_other_pct": 20}
    _, meta = idf.build(to_spec(design))
    f = meta["features"]
    assert f["window_area_W_m2"] / f["wall_area_W_m2"] == pytest.approx(0.40)
    assert f["window_area_N_m2"] / f["wall_area_N_m2"] == pytest.approx(0.20)


def test_glass_and_insulation_reach_the_model():
    design = dz.defaults() | {"glass_type": "lowe_solar", "walls": "estidama", "air_tightness": "tight"}
    spec = to_spec(design)
    assert spec["glazing"] == {"u": 1.8, "shgc": 0.30, "vt": 0.45}
    assert spec["wall_u"] == 0.32
    assert spec["infiltration_ach"] == 0.2
    text, _ = idf.build(spec)
    assert "WindowMaterial:SimpleGlazingSystem,\n    Glass,\n    1.8,\n    0.3," in text
