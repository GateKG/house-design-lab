"""Unit tests: the shared villa schema and the catalogue of single changes."""

import jsonschema
import pytest

from hdl import design as dz


def test_default_design_is_valid():
    assert dz.is_valid(dz.defaults())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("floor_area_m2", 200),
        ("floor_area_m2", 1300),
        ("shape", "triangle"),
        ("front_faces", "up"),
        ("glass_front_pct", 60),
        ("glass_back_pct", 0),
        ("floors", 4),
        ("upper_floor_pct", 50),
        ("roof_shade", "solar"),
        ("glass_type", "triple"),
        ("air_tightness", "sealed"),
    ],
)
def test_schema_rejects_values_outside_the_options(field, value):
    design = dz.defaults() | {field: value}
    with pytest.raises(jsonschema.ValidationError):
        dz.validate(design)


def test_unknown_fields_are_rejected():
    assert not dz.is_valid(dz.defaults() | {"pool": True})


def test_missing_fields_are_rejected():
    design = dz.defaults()
    del design["roof"]
    assert not dz.is_valid(design)


def test_single_storey_villas_are_capped_and_have_no_upper_floor_setting():
    single = dz.defaults() | {"floors": 1}
    assert not dz.is_valid(single | {"floor_area_m2": 750})
    assert dz.is_valid(single | {"floor_area_m2": 700})
    assert not dz.is_valid(single | {"upper_floor_pct": 60})


def test_physical_values_come_from_the_schema():
    phys = dz.physical(dz.defaults() | {"glass_type": "lowe_solar", "walls": "estidama", "air_tightness": "tight"})
    assert phys["glass_u"] == 1.8
    assert phys["glass_shgc"] == 0.30
    assert phys["wall_u"] == 0.32
    assert phys["ach"] == 0.2


def test_rotation_wraps_round_the_compass():
    assert dz.rotate("W", 90) == "N"
    assert dz.rotate("NW", 90) == "NE"
    assert dz.rotate("S", 180) == "N"
    assert dz.rotate("E", 270) == "N"
    with pytest.raises(ValueError):
        dz.rotate("N", 30)


def test_change_ids_are_unique_and_tagged_free_or_paid():
    catalogue = dz.change_catalog()
    ids = [c["id"] for c in catalogue]
    assert len(ids) == len(set(ids))
    assert {c["cost"] for c in catalogue} == {"free", "paid"}


def test_an_older_villa_gets_every_relevant_change():
    ids = [c["id"] for c, _ in dz.variants(dz.defaults())]
    assert "glass_lowe_solar" in ids
    assert "walls_estidama" in ids
    assert "turn_90" in ids
    assert "shape_box" not in ids  # it is already a compact box
    assert len(ids) == 20


def test_each_change_alters_only_what_it_says():
    base = dz.defaults()
    for change, new in dz.variants(base):
        altered = {k for k in base if base[k] != new[k]}
        if "rotate" in change["op"]:
            assert altered == {"front_faces"}
        else:
            assert altered == set(change["op"].get("set", {})) | set(change["op"].get("add", {}))
        assert dz.is_valid(new)
    assert base == dz.defaults()  # the input design is never modified


def test_changes_that_would_break_the_schema_are_skipped():
    design = dz.defaults() | {"glass_front_pct": 15, "glass_back_pct": 10, "glass_left_pct": 10}
    ids = {c["id"] for c, _ in dz.variants(design)}
    assert "front_glass_less" not in ids
    assert "back_glass_less" not in ids
    assert "side_glass_less" not in ids  # both sides need room for 10 points less


def test_a_fully_upgraded_villa_only_has_design_moves_left():
    upgraded = dz.defaults() | {
        "glass_type": "lowe_solar",
        "walls": "estidama",
        "roof": "estidama",
        "wall_colour": "light",
        "roof_colour": "light",
        "shading": "deep",
        "roof_shade": "full",
        "air_tightness": "tight",
    }
    ids = {c["id"] for c, _ in dz.variants(upgraded)}
    assert ids == {"front_glass_less", "back_glass_less", "side_glass_less", "turn_90", "turn_180", "turn_270"}


def test_a_t_u_or_h_is_named_from_its_north_side():
    owner = dz.defaults() | {"shape": "u", "front_faces": "N", "glass_front_pct": 30, "glass_back_pct": 15}
    owner |= {"glass_left_pct": 45, "glass_right_pct": 10}
    sim = dz.owner_to_sim(owner)
    assert sim["front_faces"] == "W"  # the open side faces north: the plan's west side faces west
    assert (sim["glass_left_pct"], sim["glass_right_pct"], sim["glass_back_pct"], sim["glass_front_pct"]) == (
        30,
        15,
        45,
        10,
    )
    assert dz.sim_to_owner(sim) == owner
    assert dz.owner_to_sim(dz.defaults()) == dz.defaults()  # a box keeps the simulator's names
    assert {s for s in dz.schema()["properties"]["shape"]["enum"] if dz.front_is_north(s)} == {"l", "t", "u", "h", "z"}


def test_each_side_of_a_u_takes_the_range_its_simulated_side_had():
    owner = dz.defaults() | {"shape": "u", "glass_front_pct": 35, "glass_left_pct": 20, "glass_right_pct": 45}
    dz.owner_validate(owner)
    with pytest.raises(jsonschema.ValidationError) as e:
        dz.owner_validate(owner | {"glass_front_pct": 40})
    assert e.value.relative_path[0] == "glass_front_pct"
    assert all(dz.is_valid(dz.owner_to_sim(new)) for _, new in dz.owner_variants(owner))
