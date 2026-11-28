"""The served route: the UAE heat model behind a JSON API (FastAPI).

The website runs the model in the visitor's browser; this API runs the very same ONNX files on a server, for
other programs. Every request is checked against the design schema before the model sees it. The interactive
documentation at /docs is the contract: the request carries the design schema itself, and every response and
error has a typed model, except GET /schema, which returns plain JSON.

    GET  /health    status, the model folder, its release check and the fingerprints of its files
    GET  /schema    the design schema and the change catalogue
    POST /predict   {"design": {...}} -> heat per element and in total (kWh a year), peak load and AC size
    POST /rank      {"design": {...}} -> the heat now and every single change, biggest cut first

Run it with `uv run hdl serve` (http://127.0.0.1:8000). `HDL_MODEL_DIR` picks another model folder. Serving
needs only the packages in the project's main dependencies (no training libraries).
"""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Literal

import jsonschema
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, weather
from .constants import ac_tons
from .design import change_catalog, defaults, schema, validate, variants
from .models.onnx_model import OnnxModel
from .uae_model import ELEMENTS, design_features

MAX_BODY_BYTES = 64 * 1024


def model_dir() -> Path:
    """The model folder the API serves: `HDL_MODEL_DIR` (environment or .env) if set, else models/uae_heat, from the
    repository root."""
    return config.ROOT / (config.setting("HDL_MODEL_DIR") or "models/uae_heat")


class Model:
    """The exported ONNX files of one model folder (heat per m2 by element, and the design-day peak)."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder or model_dir()
        self.onnx = OnnxModel(self.folder)
        self.info = json.loads((self.folder / "inputs.json").read_text(encoding="utf-8"))
        parity = self.folder / "parity.json"
        self.release = json.loads(parity.read_text(encoding="utf-8")) if parity.exists() else None
        meta = self.folder / "model.json"
        record = json.loads(meta.read_text(encoding="utf-8")).get("release", {}) if meta.exists() else {}
        self.files_sha256: dict[str, str] | None = record.get("onnx_sha256")

    def encode(self, rows: list[dict]):
        """Single-precision model matrix (the shared encoding in hdl.models.encoding)."""
        return self.onnx.encode(rows)

    def heat(self, designs: list[dict]) -> list[dict[str, float]]:
        """Heat per element and in total, kWh a year, for each design."""
        rows = pd.DataFrame([design_features(d) for d in designs])
        per_m2 = self.onnx.predict(rows)
        area = rows["floor_area_m2"].to_numpy(float) if self.onnx.per_m2 else 1.0
        out: list[dict[str, float]] = [{} for _ in designs]
        for target in self.onnx.elements:
            name = target.removeprefix("heat_").removesuffix("_m2")
            values = per_m2[target].to_numpy() * area
            for i, value in enumerate(values):
                out[i][name] = float(value)
        for h in out:
            h["total"] = sum(h[e] for e in ELEMENTS)
        return out

    def peak_kw(self, design: dict) -> float | None:
        """Cooling load at the hottest design hour (kW), or None when the model folder has no peak model."""
        if self.onnx.peak is None:
            return None
        row = pd.DataFrame([design_features(design)])
        per_m2 = float(self.onnx.predict(row, [self.onnx.peak]).to_numpy(dtype=float)[0, 0])
        return per_m2 * float(row["floor_area_m2"].to_numpy(dtype=float)[0])

    def outside_training(self, design: dict) -> list[dict]:
        """The design's inputs that lie outside the ranges the model learned, each with its value and range."""
        row = design_features(design)
        return [
            {"input": k, "value": float(row[k]), "min": lo, "max": hi}
            for k, (lo, hi) in self.info["ranges"].items()
            if not lo - 1e-9 <= float(row[k]) <= hi + 1e-9
        ]


# ---- the contract: request, responses and errors -------------------------------------------------------------


class DesignRequest(BaseModel):
    """The body of POST /predict and POST /rank: one villa design."""

    design: dict[str, Any] = Field(
        description="A villa design that follows the design schema (GET /schema; components/schemas/Design).",
        examples=[defaults()],
    )


class Heat(BaseModel):
    """Heat the air conditioner removes in a typical year, by element and in total (kWh, or kWh per m2)."""

    windows: float
    walls: float
    roof: float
    floor: float
    air: float
    indoor: float
    total: float = Field(description="The sum of the six elements.")


class OutsideTraining(BaseModel):
    """An input outside the range the model learned: its value and that range."""

    input: str
    value: float
    min: float
    max: float


class Prediction(BaseModel):
    """The answer to POST /predict: heat by element and in total, peak load, AC size, and inputs out of range."""

    heat_kwh: Heat = Field(description="Heat the air conditioner removes in a typical year, kWh.")
    heat_kwh_per_m2: Heat
    peak_kw: float | None = Field(description="Cooling load at the hottest design hour (0.4% design day), kW.")
    ac_tons: float | None = Field(description="Air-conditioner size, tons of refrigeration in half-ton steps.")
    outside_training: list[OutsideTraining] = Field(description="Inputs outside the ranges the model learned.")


class RankedChange(BaseModel):
    """One single change: its id, label and cost, the heat with it (kWh a year) and the saving (kWh and %)."""

    change: str
    label: str
    cost: Literal["free", "paid"]
    heat_kwh: float
    saving_kwh: float
    saving_pct: float


class Ranking(BaseModel):
    """The answer to POST /rank: the heat now and every single change that fits, biggest saving first."""

    heat_kwh: Heat
    options: list[RankedChange] = Field(description="Every single change that fits the design, biggest cut first.")
    outside_training: list[OutsideTraining]


class Health(BaseModel):
    """The answer to GET /health: the model folder served, its elements, release check and file fingerprints."""

    status: Literal["ok"]
    model: str
    elements: list[str]
    release_check: dict[str, Any] | None = Field(description="The release check (the model folder's parity.json).")
    model_files_sha256: dict[str, str] | None = Field(description="SHA-256 of each ONNX file, from model.json.")


class ErrorDetail(BaseModel):
    """What went wrong, the field at fault (when there is one), and any further detail."""

    error: str
    field: str | None = None
    detail: str | None = None


class ErrorBody(BaseModel):
    """The body of a 413 or 422 error."""

    detail: ErrorDetail


ERRORS: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorBody, "description": "The request body is over 64 KB."},
    422: {
        "model": ErrorBody,
        "description": "The body is not JSON, has no `design` object, the design breaks the schema, or its region "
        "has no weather data.",
    },
}


class BodySizeLimit:
    """Refuse request bodies over `max_bytes`, counting the bytes actually received (also for chunked bodies
    that declare no Content-Length)."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        """Answer 413 when a request declares or sends more than `max_bytes`; pass everything else on."""
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_bytes:
            response = JSONResponse({"detail": {"error": "The request is too large."}}, status_code=413)
            return await response(scope, receive, send)
        received = 0

        async def counted():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413, {"error": "The request is too large."})
            return message

        return await self.app(scope, counted, send)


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


def _openapi(app: FastAPI) -> dict:
    """FastAPI's OpenAPI document, with the design schema itself as the type of `design`."""
    if app.openapi_schema:
        return app.openapi_schema
    doc = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    design = {k: v for k, v in schema().items() if k not in ("$schema", "$id")}
    doc.setdefault("components", {}).setdefault("schemas", {})["Design"] = design
    request = doc["components"]["schemas"]["DesignRequest"]["properties"]["design"]
    request.clear()
    request.update({"$ref": "#/components/schemas/Design"})
    app.openapi_schema = doc
    return doc


def create_app(model: Model | None = None) -> FastAPI:
    """The API. The model folder is read once, on the first request that needs it (or passed in)."""
    app = FastAPI(
        title="House Design Lab API",
        version=_version(),
        description="Yearly cooling heat of a UAE villa by element, AC size, and every single change ranked "
        "by the heat it removes. A surrogate of EnergyPlus; the same model the website runs in the browser.",
    )
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])
    app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)
    app.openapi = lambda: _openapi(app)  # type: ignore[method-assign]  # FastAPI's documented override
    loaded: dict[str, Model] = {}

    def current() -> Model:
        if "model" not in loaded:
            loaded["model"] = model or Model()
        return loaded["model"]

    @app.exception_handler(RequestValidationError)
    async def bad_body(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = "/".join(str(p) for p in first.get("loc", ()) if p != "body") or "body"
        error = "The body must be JSON with a `design` object."
        return JSONResponse({"detail": {"error": error, "field": where, "detail": first.get("msg")}}, status_code=422)

    @app.get("/health", response_model=Health)
    def health() -> dict:
        m = current()
        return {
            "status": "ok",
            "model": m.folder.name,
            "elements": ELEMENTS,
            "release_check": m.release,
            "model_files_sha256": m.files_sha256,
        }

    @app.get("/schema")
    def design_schema() -> dict:
        return {"design": schema(), "changes": list(change_catalog())}

    @app.post("/predict", response_model=Prediction, responses=ERRORS)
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
            "ac_tons": None if peak is None else ac_tons(peak),
            "outside_training": m.outside_training(design),
        }

    @app.post("/rank", response_model=Ranking, responses=ERRORS)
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
