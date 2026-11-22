"""Unit tests: model inputs never include simulation outputs; categories encode the same way every time."""

import math

import pandas as pd

from hdl import features as F
from hdl.models.heat_model import HeatModel


def test_no_simulation_output_is_a_model_input():
    assert not [c for c in F.FEATURES if c.startswith(F.OUTPUT_STEMS)]


def test_inputs_are_unique_and_every_element_has_components():
    assert len(F.FEATURES) == len(set(F.FEATURES))
    assert set(F.ELEMENT_COMPONENTS) == set(F.ELEMENTS)
    assert all(F.ELEMENT_COMPONENTS[e] for e in F.ELEMENTS)


def test_category_codes_are_fixed_and_unknowns_become_missing():
    model = HeatModel(numeric=["x"], categorical=["c"], categories={"c": ["Brick", "Wood"]})
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "c": ["Wood", "Brick", "Straw"]})
    enc = model.encode(df)
    assert enc["c"].iloc[0] == 1.0
    assert enc["c"].iloc[1] == 0.0
    assert math.isnan(enc["c"].iloc[2])
