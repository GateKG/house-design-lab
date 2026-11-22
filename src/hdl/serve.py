"""The served route: the UAE heat model behind a JSON API (FastAPI).

The website runs the model in the visitor's browser; this API runs the very same ONNX files on a server,
for other programs and for browsers that cannot run the model. Every request is checked against the
design schema before the model sees it. Interactive documentation is at /docs.

    GET  /health    status, model folder and the model's release check
    GET  /schema    the design schema and the change catalogue
    POST /predict   {"design": {...}} -> heat per element and in total (kWh a year), peak load and AC size
    POST /rank      {"design": {...}} -> the heat now and every single change, biggest cut first

Run it with `uv run hdl serve` (http://127.0.0.1:8000). `HDL_MODEL_DIR` picks another model folder.
"""

from __future__ import annotations

import json
import math
import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import jsonschema
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, weather
from .design import change_catalog, defaults, schema, validate, variants
from .uae_model import ELEMENTS, design_features

MAX_BODY_BYTES = 64 * 1024
KW_PER_TON = 3.517  # one ton of refrigeration


def model_dir() -> Path:
    return config.ROOT / os.environ.get("HDL_MODEL_DIR", "models/uae_heat")


class Model:
    """The exported ONNX files of one model folder, with Python's input encoding (HeatModel.encode)."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder or model_dir()
        self.info = json.loads((self.folder / "inputs.json").read_text(encoding="utf-8"))
        self.sessions = {
            e: ort.InferenceSession(str(self.folder / f"{e}.onnx"), providers=["CPUExecutionProvider"])
            for e in self.info["elements"]
        }
        self.peak = None
        if self.info.get("peak"):  # the design-day peak cooling load, kW per m2 (sizes the AC)
            path = self.folder / f"{self.info['peak']}.onnx"
            self.peak = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        parity = self.folder / "parity.json"
        self.release = json.loads(parity.read_text(encoding="utf-8")) if parity.exists() else None

    def encode(self, rows: list[dict]) -> np.ndarray:
        """Single-precision model matrix; categories become their position in the training list."""
        x = np.empty((len(rows), len(self.info["inputs"])), dtype=np.float32)
        for j, name in enumerate(self.info["inputs"]):
            cats = self.info["categories"].get(name)
            for i, row in enumerate(rows):
                if cats is None:
                    x[i, j] = row[name]
                else:
                    x[i, j] = cats.index(str(row[name])) if str(row[name]) in cats else np.nan
        return x

    def heat(self, designs: list[dict]) -> list[dict[str, float]]:
        """Heat per element and in total, kWh a year, for each design."""
        rows = [design_features(d) for d in designs]
        x = self.encode(rows)
        out: list[dict[str, float]] = [{} for _ in rows]
        for element, session in self.sessions.items():
            y = session.run(None, {session.get_inputs()[0].name: x})[0].ravel()
            name = element.removeprefix("heat_").removesuffix("_m2")
            for i, row in enumerate(rows):
                out[i][name] = float(y[i]) * (float(row["floor_area_m2"]) if self.info.get("per_m2") else 1.0)
        for h in out:
            h["total"] = sum(h[e] for e in ELEMENTS)
        return out

    def peak_kw(self, design: dict) -> float | None:
        """Cooling load at the hottest design hour (kW), or None when the model folder has no peak model."""
        if self.peak is None:
            return None
        row = design_features(design)
        y = self.peak.run(None, {self.peak.get_inputs()[0].name: self.encode([row])})[0].ravel()
        return float(y[0]) * float(row["floor_area_m2"])

    def outside_training(self, design: dict) -> list[dict]:
        row = design_features(design)
        return [
            {"input": k, "value": float(row[k]), "min": lo, "max": hi}
            for k, (lo, hi) in self.info["ranges"].items()
            if not lo - 1e-9 <= float(row[k]) <= hi + 1e-9
        ]


class DesignRequest(BaseModel):
    design: dict[str, Any] = Field(
        description="A villa design. GET /schema lists every field, its options and limits.",
        examples=[defaults()],
    )


def _checked(design: dict) -> dict:
    """The design if it fits the schema and its region has weather data; otherwise a 422 with the reason."""
    try:
        validate(design)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "design"
        raise HTTPException(422, {"error": "The design breaks the schema.", "field": where, "detail": e.message}) from e
    if not weather.available(design["location"]):
        raise HTTPException(422, {"error": f"No weather data for {design['location']} yet.", "field": "location"})
    return design


def _version() -> str:
    try:
        return version("house-design-lab")
    except PackageNotFoundError:
        return "0+unknown"


def create_app(model: Model | None = None) -> FastAPI:
    """The API. The model folder is read once, on the first request that needs it (or passed in)."""
    app = FastAPI(
        title="House Design Lab API",
        version=_version(),
        description="Yearly cooling heat of a UAE villa by element, AC size, and every single change ranked "
        "by the heat it removes. A surrogate of EnergyPlus; the same model the website runs in the browser.",
    )
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])
    loaded: dict[str, Model] = {}

    def current() -> Model:
        if "model" not in loaded:
            loaded["model"] = model or Model()
        return loaded["model"]

    @app.middleware("http")
    async def limit_size(request: Request, call_next):
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            return JSONResponse({"detail": {"error": "The request is too large."}}, status_code=413)
        return await call_next(request)

    @app.get("/health")
    def health() -> dict:
        m = current()
        return {"status": "ok", "model": m.folder.name, "elements": ELEMENTS, "release_check": m.release}

    @app.get("/schema")
    def design_schema() -> dict:
        return {"design": schema(), "changes": list(change_catalog())}

    @app.post("/predict")
    def predict(req: DesignRequest) -> dict:
        design = _checked(req.design)
        m = current()
        heat = m.heat([design])[0]
        area = float(design["floor_area_m2"])
        peak = m.peak_kw(design)
        return {
            "heat_kwh": heat,
            "heat_kwh_per_m2": {k: v / area for k, v in heat.items()},
            "peak_kw": peak,
            "ac_tons": None if peak is None else math.ceil(peak / KW_PER_TON * 2) / 2,
            "outside_training": m.outside_training(design),
        }

    @app.post("/rank")
    def rank(req: DesignRequest) -> dict:
        design = _checked(req.design)
        m = current()
        changed = variants(design)
        heats = m.heat([design] + [d for _, d in changed])
        base = heats[0]["total"]
        options = [
            {
                "change": c["id"],
                "label": c["label"],
                "cost": c["cost"],
                "heat_kwh": h["total"],
                "saving_kwh": base - h["total"],
                "saving_pct": 100 * (base - h["total"]) / base,
            }
            for (c, _), h in zip(changed, heats[1:], strict=True)
        ]
        options.sort(key=lambda o: -o["saving_kwh"])
        return {"heat_kwh": heats[0], "options": options, "outside_training": m.outside_training(design)}

    return app
