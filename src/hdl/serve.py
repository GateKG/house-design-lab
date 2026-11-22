"""The served route: the UAE heat model behind a small JSON-over-HTTP API.

The website runs the model in the visitor's browser; this API runs the very same ONNX files on a server,
for other programs and for browsers that cannot run the model. It needs only the standard library and
onnxruntime. Every request is checked against the design schema before the model sees it.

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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jsonschema
import numpy as np
import onnxruntime as ort

from . import config, weather
from .design import change_catalog, schema, validate, variants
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


def _design(body: bytes) -> tuple[dict | None, tuple[int, dict] | None]:
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError:
        return None, (400, {"error": "The body is not JSON."})
    design = payload.get("design") if isinstance(payload, dict) else None
    if not isinstance(design, dict):
        return None, (400, {"error": 'Send {"design": {...}}; GET /schema lists the fields.'})
    try:
        validate(design)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "design"
        return None, (422, {"error": "The design breaks the schema.", "field": where, "detail": e.message})
    if not weather.available(design["location"]):
        return None, (422, {"error": f"No weather data for {design['location']} yet.", "field": "location"})
    return design, None


def handle(model: Model, method: str, path: str, body: bytes = b"") -> tuple[int, dict]:
    """One request -> (HTTP status, JSON payload). Kept free of sockets so tests can call it directly."""
    path = path.split("?", 1)[0].rstrip("/") or "/"
    if method == "GET" and path == "/health":
        return 200, {"status": "ok", "model": model.folder.name, "elements": ELEMENTS, "release_check": model.release}
    if method == "GET" and path == "/schema":
        return 200, {"design": schema(), "changes": list(change_catalog())}
    if path not in ("/predict", "/rank"):
        return 404, {"error": f"No such endpoint: {path}"}
    if method != "POST":
        return 405, {"error": f"Use POST for {path}."}
    design, problem = _design(body)
    if problem:
        return problem
    area = float(design["floor_area_m2"])
    if path == "/predict":
        heat = model.heat([design])[0]
        peak = model.peak_kw(design)
        return 200, {
            "heat_kwh": heat,
            "heat_kwh_per_m2": {k: v / area for k, v in heat.items()},
            "peak_kw": peak,
            "ac_tons": None if peak is None else math.ceil(peak / KW_PER_TON * 2) / 2,
            "outside_training": model.outside_training(design),
        }
    changed = variants(design)
    heats = model.heat([design] + [d for _, d in changed])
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
    return 200, {"heat_kwh": heats[0], "options": options, "outside_training": model.outside_training(design)}


class _Handler(BaseHTTPRequestHandler):
    model: Model  # set by serve()
    server_version = "HouseDesignLab/1.0"

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # CORS preflight from browsers
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        self._send(*handle(self.model, "GET", self.path))

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY_BYTES:
            self._send(413, {"error": "The request is too large."})
            return
        self._send(*handle(self.model, "POST", self.path, self.rfile.read(size)))


def serve(host: str = "127.0.0.1", port: int = 8000, model: Model | None = None) -> ThreadingHTTPServer:
    """A ready server (call `serve_forever()` on it). Port 0 picks a free port."""
    handler = type("Handler", (_Handler,), {"model": model or Model()})
    return ThreadingHTTPServer((host, port), handler)
