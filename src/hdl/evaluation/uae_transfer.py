"""How well does the heat model trained on US homes carry over to UAE villas?

Truth: the UAE villa test set (EnergyPlus 26.2, each villa in its own climate zone; `data/uae_testset/`).
The US model never saw these villas, nor any UAE data. Each villa is described in the US model's terms
by `hdl.transfer` (assumptions listed there) and scored with the shipped ONNX files, then graded by
`uae_scores.score`, exactly like the UAE model. The US model also predicts heat carried by ducts; the
villas' ducts run inside the cooled space, so their true duct heat is zero.
"""

from __future__ import annotations

import pandas as pd

from .. import transfer
from ..models.onnx_model import OnnxHeatModel
from ..uae_model import ELEMENTS, load_table
from .uae_scores import score


def run(results_path, model: OnnxHeatModel | None = None) -> dict:
    """Score the US model on the UAE test villas, and how often their inputs fall outside its training ranges."""
    model = model or OnnxHeatModel()
    df = load_table(results_path)
    feats = transfer.us_feature_frame(list(df["design"]))
    pred = model.predict_elements(feats)
    for e in ELEMENTS:
        df[f"pred_heat_{e}"] = pred[f"heat_{e}"].to_numpy()
    df["heat_ducts"] = 0.0
    df["pred_heat_ducts"] = pred["heat_ducts"].to_numpy()
    df["pred_total"] = pred.sum(axis=1).to_numpy()
    res = score(df, ELEMENTS + ["ducts"])
    base = df["change_id"] == "base"
    flags = [transfer.out_of_range(r, model.ranges) for r in feats[base.to_numpy()].to_dict("records")]
    res["villas_with_inputs_outside_training"] = float(sum(bool(f) for f in flags) / max(len(flags), 1))
    res["inputs_most_often_outside"] = pd.Series([c for f in flags for c in f]).value_counts().head(8).to_dict()
    return res
