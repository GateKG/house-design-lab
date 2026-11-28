# API contract

`uv run hdl serve` (or the Docker image) serves the UAE heat model at http://127.0.0.1:8000. The OpenAPI
document at `/openapi.json` (interactive at `/docs`) is the contract: the request's `design` is typed by the
design schema itself (`components/schemas/Design`), and every answer and error has a typed model, except `GET /schema`, which returns plain JSON. The API
and the website run the same ONNX files (`models/uae_heat/`); tests check that both reproduce the model's
golden cases and that the website ranks changes exactly as the API does.

## Requests

Every `POST` takes a JSON body `{"design": {...}}` with the 19 fields of
[`schema/design.schema.json`](../schema/design.schema.json) (`GET /schema` returns it, with the change
catalogue). [`examples/default_villa.json`](../examples/default_villa.json) is a complete example.
Bodies over 64 KB are refused, counting the bytes actually received (also for chunked bodies that declare
no length).

| Endpoint | Returns |
|---|---|
| `GET /health` | `status`, the model folder, the heat elements, the release check (`parity.json`) and the SHA-256 of each served ONNX file (`model_files_sha256`, from `model.json`) |
| `GET /schema` | `design` (the JSON schema) and `changes` (the change catalogue) |
| `POST /predict` | the heat a year by element and in total (`heat_kwh`, `heat_kwh_per_m2`), the design-day peak cooling load (`peak_kw`) and AC size in half-ton steps (`ac_tons`), and any inputs outside the training ranges (`outside_training`) |
| `POST /rank` | the heat now (`heat_kwh`) and every single change that fits (`options`, biggest cut first: `change`, `label`, `cost` free or paid, `heat_kwh`, `saving_kwh`, `saving_pct`), plus `outside_training` |

Units: kWh of heat removed by the air conditioner in a typical year; kW for the peak load; tons of
refrigeration (3.517 kW) for the AC size.

## Errors

Every refusal of a request body has the same shape, `{"detail": {"error": ..., "field": ..., "detail": ...}}`
(`field` and `detail` where they apply):

| Status | When | `detail` |
|---|---|---|
| 422 | the body is not JSON, or has no `design` object | `error`, `field` (where the body failed), `detail` (the parser's message) |
| 422 | the design breaks the schema | `error`, `field` (the failing field), `detail` (the schema's message) |
| 422 | the region has no weather data (every region has it now; the check guards future regions) | `error`, `field` = `location` |
| 413 | the body is over 64 KB | `error` |
| 404 / 405 | unknown path / wrong method | FastAPI's default body |

## Example

```
curl -X POST http://127.0.0.1:8000/rank -H "Content-Type: application/json" -d @examples/default_villa.json
```

The answer starts with `{"heat_kwh": {"windows": …, "walls": …, …, "total": …}, "options": [{"change":
…, "label": …, "cost": …, "heat_kwh": …, "saving_kwh": …, "saving_pct": …}, …]}`.

## Serving footprint

The API needs only the project's main dependencies (FastAPI, Uvicorn, jsonschema, NumPy, pandas, pydantic,
onnxruntime); the Docker image installs exactly those (`uv sync --locked --no-default-groups`), and a test
checks that serving imports no training library. The API is built and smoke-tested in CI but not hosted.
