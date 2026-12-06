"""The served route: the UAE heat model behind a JSON API (FastAPI).

The website runs the model in the visitor's browser; this API runs the very same ONNX files on a server, for
other programs. Every request is checked against the design schema before the model sees it. The interactive
documentation at /docs is the contract: the request carries the design schema itself, and every response and
error has a typed model, except GET /schema, which returns plain JSON.

    GET  /health    status, the model folder, its release check and the SHA-256 of the files it serves
    GET  /schema    the design schema and the change catalogue
    POST /predict   {"design": {...}} -> heat per element and in total (kWh a year), peak load and AC size
    POST /rank      {"design": {...}} -> the heat now and every single change, biggest cut first

Run it with `uv run hdl serve` (http://127.0.0.1:8000). `HDL_MODEL_DIR` picks another model folder. The model
folder is checked at start-up (see `Model`); the API refuses to start on one that fails a check. Serving
needs only the packages in the project's main dependencies (no training libraries).
"""

from __future__ import annotations

import json
import math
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
from .data.manifest import sha256
from .design import change_catalog, defaults, owner_to_sim, owner_validate, owner_variants, schema
from .models.onnx_model import OnnxModel
from .uae_model import CATEGORICAL, ELEMENTS, design_features

MAX_BODY_BYTES = 64 * 1024


def model_dir() -> Path:
    """The model folder the API serves: `HDL_MODEL_DIR` (environment or .env) if set, else models/uae_heat, from the
    repository root."""
    return config.ROOT / (config.setting("HDL_MODEL_DIR") or "models/uae_heat")


class ModelCheckError(RuntimeError):
    """A model folder failed a start-up check, so the API refuses to serve it."""


def outside_ranges(row: dict, ranges: dict[str, list[float]]) -> list[dict]:
    """The inputs of `row` outside their training range, each with its value and that range.

    A value counts as outside only beyond a slack of 1e-6 x max(1, |min|, |max|), the website's rule
    (web/src/domain/model.ts), so the API and the website flag the same inputs."""
    out = []
    for name, (lo, hi) in ranges.items():
        value = float(row[name])
        slack = 1e-6 * max(1.0, abs(lo), abs(hi))
        if value < lo - slack or value > hi + slack:
            out.append({"input": name, "value": value, "min": lo, "max": hi})
    return out


class Model:
    """The exported ONNX files of one model folder (heat per m2 by element, and the design-day peak).

    Loading a folder checks it before anything is served and raises `ModelCheckError` if a check fails: the model
    knows every plan shape and location the design schema allows, every ONNX file it serves has the SHA-256 in the
    release record (model.json), and every ONNX session opens."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder or model_dir()
        self.onnx = OnnxModel(self.folder)
        self.info = json.loads((self.folder / "inputs.json").read_text(encoding="utf-8"))
        parity = self.folder / "parity.json"
        self.release = json.loads(parity.read_text(encoding="utf-8")) if parity.exists() else None
        meta = self.folder / "model.json"
        record = json.loads(meta.read_text(encoding="utf-8")).get("release", {}) if meta.exists() else {}
        self.files_sha256: dict[str, str] | None = record.get("onnx_sha256")  # as recorded at release
        self._check_categories()
        self.served_sha256 = self._check_files()  # as computed from the files now served (GET /health)
        self.sessions = self._open_sessions()

    def _check_categories(self) -> None:
        """Refuse a model that lacks a plan shape or location the schema allows (it would read one it never saw as
        its first category; see hdl.models.encoding)."""
        props = schema()["properties"]
        known = self.onnx.categories
        missing = {name: [v for v in props[name]["enum"] if v not in known.get(name, [])] for name in CATEGORICAL}
        if any(missing.values()):
            listed = "; ".join(f"{name} {', '.join(values)}" for name, values in missing.items() if values)
            raise ModelCheckError(f"{self.folder / 'inputs.json'} lacks categories the design schema allows: {listed}")

    def _check_files(self) -> dict[str, str]:
        """SHA-256 of every ONNX file served, by file name; the folder is refused unless they equal the release
        record in model.json, file for file."""
        recorded = self.files_sha256 or {}
        if not recorded:
            raise ModelCheckError(f"{self.folder / 'model.json'} has no release record (release.onnx_sha256)")
        files = {path.name: path for path in self.onnx.files.values()}
        problems = [f"{name} is recorded but not served" for name in recorded if name not in files]
        served: dict[str, str] = {}
        for name, path in sorted(files.items()):
            if not path.exists():
                problems.append(f"{name} is missing")
            elif name not in recorded:
                problems.append(f"{name} has no recorded SHA-256")
            else:
                served[name] = sha256(path)
                if served[name] != recorded[name]:
                    problems.append(f"{name} has SHA-256 {served[name]}, the record says {recorded[name]}")
        if problems:
            where = f"the model files in {self.folder} do not match the release record in model.json"
            raise ModelCheckError(f"{where}: {'; '.join(problems)}")
        return served

    def _open_sessions(self) -> dict[str, Any]:
        """Every ONNX session, opened now, so a file that does not load stops the start rather than a request."""
        try:
            return self.onnx.sessions
        except Exception as e:  # onnxruntime raises its own error types
            raise ModelCheckError(f"an ONNX file in {self.folder} does not open: {e}") from e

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
        return outside_ranges(design_features(design), self.info["ranges"])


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
    model_files_sha256: dict[str, str] = Field(
        description="SHA-256 of each ONNX file served, computed from the files at start-up (the API does not start "
        "unless they equal the release record in model.json)."
    )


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
    """The design if it fits the schema and its region has weather data; otherwise a 422 with the reason.

    JSON allows NaN and Infinity, which every range check in the schema lets through, so numbers that are not
    finite are refused first."""
    for field, value in design.items():
        if isinstance(value, float) and not math.isfinite(value):
            raise HTTPException(422, {"error": "A number is not finite.", "field": field, "detail": f"{value}"})
    try:
        owner_validate(design)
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
    """The API for `model` (by default the folder `model_dir()` names, loaded and checked now, so a folder that fails
    a start-up check stops the start)."""
    m = model or Model()
    app = FastAPI(
        title="House Design Lab API",
        version=_version(),
        description="Yearly cooling heat of a UAE villa by element, AC size, and every single change ranked "
        "by the heat it removes. A surrogate of EnergyPlus; the same model the website runs in the browser.",
    )
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])
    app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)
    app.openapi = lambda: _openapi(app)  # type: ignore[method-assign]  # FastAPI's documented override

    @app.exception_handler(RequestValidationError)
    async def bad_body(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = "/".join(str(p) for p in first.get("loc", ()) if p != "body") or "body"
        error = "The body must be JSON with a `design` object."
        return JSONResponse({"detail": {"error": error, "field": where, "detail": first.get("msg")}}, status_code=422)

    @app.get("/health", response_model=Health)
    def health() -> dict:
        return {
            "status": "ok",
            "model": m.folder.name,
            "elements": ELEMENTS,
            "release_check": m.release,
            "model_files_sha256": m.served_sha256,
        }

    @app.get("/schema")
    def design_schema() -> dict:
        return {"design": schema(), "changes": list(change_catalog())}

    @app.post("/predict", response_model=Prediction, responses=ERRORS)
    def predict(req: DesignRequest) -> dict:
        design = owner_to_sim(_checked(req.design))  # priced in the simulator's names (hdl.design.owner_to_sim)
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
        changed = owner_variants(design)
        heats = m.heat([owner_to_sim(d) for d in [design] + [d for _, d in changed]])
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
        return {"heat_kwh": heats[0], "options": options, "outside_training": m.outside_training(owner_to_sim(design))}

    return app
