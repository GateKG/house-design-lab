"""Unit tests: turning a design into an EnergyPlus model (no EnergyPlus needed)."""

import copy
import math

import pytest

from hdl import design as dz
from hdl.sim import geometry as geo
from hdl.sim import idf, spec
from hdl.sim.spec import north_axis, to_spec

GEOMETRY = dz.schema()["x-geometry"]
SHAPES = dz.schema()["properties"]["shape"]["enum"]


def test_every_plan_shape_has_its_sizes_in_the_schema():
    assert set(GEOMETRY["shapes"]) == set(SHAPES)


def test_storey_height_comes_from_the_schema():
    assert spec.FLOOR_HEIGHT_M == GEOMETRY["storey_height_m"]
    assert to_spec(dz.defaults())["floor_h"] == GEOMETRY["storey_height_m"]
    f = spec.features(dz.defaults())
    assert f["volume_m3"] == pytest.approx(f["floor_area_m2"] * GEOMETRY["storey_height_m"])


def test_plan_follows_a_changed_copy_of_the_schema(monkeypatch):
    shapes = copy.deepcopy(GEOMETRY["shapes"])
    shapes["long_box"]["aspect"] = 3.0
    shapes["l"]["depth"] |= {"min_m": 9.0, "max_m": 9.0}
    monkeypatch.setitem(GEOMETRY, "shapes", shapes)
    monkeypatch.setitem(dz.option_values("roof_room", "yes"), "area_fraction", 0.25)
    assert spec.shape_params("l", 300.0) == ("l", {"depth": 9.0})
    params = spec.massing_params(dz.defaults() | {"shape": "long_box", "floor_area_m2": 400, "roof_room": "yes"})
    assert params["shape_kw"] == {"aspect": 3.0, "long_axis": "y"}
    assert params["roof_room_m2"] == pytest.approx(0.25 * params["footprint_m2"])
    built = sum(r.area for level in idf.massing_levels(params) for r in level.values())
    assert built == pytest.approx(400, rel=1e-4)


@pytest.mark.parametrize(
    ("front", "axis"), [("W", 0.0), ("N", 90.0), ("E", 180.0), ("S", 270.0), ("NW", 45.0), ("SW", 315.0)]
)
def test_north_axis_turns_the_front_to_the_chosen_direction(front, axis):
    assert north_axis(front) == axis


@pytest.mark.parametrize("front", ["N", "E", "S", "W"])
def test_front_wall_ends_up_facing_the_chosen_direction(front):
    assert geo.true_orientation(geo.SIDE_AZ["W"], north_axis(front)) == front


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize(
    ("area", "floors", "upper", "room"),
    [(250, 1, 100, "none"), (700, 1, 100, "yes"), (250, 2, 100, "none"), (900, 2, 60, "yes"),
     (250, 3, 80, "none"), (1200, 3, 60, "yes")],
)  # fmt: skip
def test_every_shape_builds_at_every_size_and_height(shape, area, floors, upper, room):
    design = dz.defaults() | {
        "shape": shape, "floor_area_m2": area, "floors": floors, "upper_floor_pct": upper, "roof_room": room,
    }  # fmt: skip
    assert dz.is_valid(design)
    params = spec.massing_params(design)
    levels = idf.massing_levels(params)
    built = sum(r.area for level in levels for r in level.values())
    assert math.isclose(built, area, rel_tol=0.01)
    assert len(levels) == floors + (room == "yes")
    for lower, upper_level in zip(levels, levels[1:], strict=False):
        for i, r in upper_level.items():  # every upper block stands on the block below it
            below = lower[i]
            assert below.x0 - 1e-6 <= r.x0 and r.x1 <= below.x1 + 1e-6
            assert below.y0 - 1e-6 <= r.y0 and r.y1 <= below.y1 + 1e-6


def test_smaller_upper_floor_creates_a_roof_terrace():
    same = spec.features(dz.defaults() | {"floors": 2, "upper_floor_pct": 100})
    smaller = spec.features(dz.defaults() | {"floors": 2, "upper_floor_pct": 60})
    assert smaller["roof_area_m2"] > same["roof_area_m2"]
    assert smaller["footprint_m2"] > same["footprint_m2"]  # same floor area spread over a larger ground floor


def test_window_shares_match_the_design_on_every_side():
    design = dz.defaults() | {
        "shape": "box", "front_faces": "W", "glass_front_pct": 40, "glass_back_pct": 30,
        "glass_left_pct": 10, "glass_right_pct": 20,
    }  # fmt: skip
    f = spec.features(design)
    assert f["window_area_W_m2"] / f["wall_area_W_m2"] == pytest.approx(0.40)  # front
    assert f["window_area_E_m2"] / f["wall_area_E_m2"] == pytest.approx(0.30)  # back
    assert f["window_area_N_m2"] / f["wall_area_N_m2"] == pytest.approx(0.10)  # left, seen from the street
    assert f["window_area_S_m2"] / f["wall_area_S_m2"] == pytest.approx(0.20)  # right


def test_glass_insulation_and_roof_shade_reach_the_model():
    design = dz.defaults() | {"glass_type": "lowe_solar", "walls": "estidama", "air_tightness": "tight",
                              "roof_shade": "half"}  # fmt: skip
    s = to_spec(design)
    assert s["glazing"] == {"u": 1.8, "shgc": 0.30, "vt": 0.45}
    assert s["wall_u"] == 0.32
    assert s["infiltration_ach"] == 0.2
    text, meta = idf.build(s)
    assert "WindowMaterial:SimpleGlazingSystem,\n    Glass,\n    1.8,\n    0.3," in text
    roofs = [x for x in meta["surfaces"] if x["element"] == "roof"]
    assert text.count("Shading:Building:Detailed") == len(roofs)  # one canopy over every roof part


def test_interzone_floors_and_ceilings_come_in_matching_pairs():
    design = dz.defaults() | {"shape": "l", "floors": 3, "upper_floor_pct": 60, "roof_room": "yes"}
    text, _ = idf.build(to_spec(design))
    assert text.count("IntCeiling") == text.count("IntFloor")


@pytest.mark.parametrize("change", [{"design_day": "clm"}, {"ddy_object": None}, {"outputs": "full"}])
def test_a_spec_the_builder_cannot_write_is_refused(change):
    with pytest.raises(ValueError):
        idf.build(to_spec(dz.defaults()) | change)
