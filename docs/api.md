# API contract

`uv run hdl serve` (or the Docker image) serves the UAE heat model at http://127.0.0.1:8000. FastAPI
publishes the same contract interactively at `/docs` and as OpenAPI JSON at `/openapi.json`. The API and
the website run the same ONNX files (`models/uae_heat/`), and tests check that both reproduce the
model's golden cases.

## Requests

Every `POST` takes a JSON body `{"design": {...}}` with the 19 fields of
[`schema/design.schema.json`](../schema/design.schema.json) (`GET /schema` returns it, with the change
catalogue). [`examples/default_villa.json`](../examples/default_villa.json) is a complete example.
Bodies over 64 KB are refused.

| Endpoint | Returns |
|---|---|
| `GET /health` | `status`, the model folder, the heat elements, and the release check (`parity.json`) |
| `GET /schema` | `design` (the JSON schema) and `changes` (the change catalogue) |
| `POST /predict` | the heat a year by element and in total (`heat_kwh`, `heat_kwh_per_m2`), the design-day peak cooling load (`peak_kw`) and AC size in half-ton steps (`ac_tons`), and any inputs outside the training ranges (`outside_training`) |
| `POST /rank` | the heat now (`heat_kwh`) and every single change that fits (`options`, biggest cut first: `change`, `label`, `cost` free or paid, `heat_kwh`, `saving_kwh`, `saving_pct`), plus `outside_training` |

Units: kWh of heat removed by the air conditioner in a typical year; kW for the peak load; tons of
refrigeration (3.517 kW) for the AC size.

## Errors

| Status | When | Body |
|---|---|---|
| 422 | the body is not JSON, has no `design`, or the design breaks the schema | `detail.error`, `detail.field`, `detail.detail` (for schema errors) |
| 422 | the region has no weather data (every region has it now; the check guards future regions) | `detail.error`, `detail.field` = `location` |
| 413 | the body is over 64 KB | `detail.error` |
| 404 / 405 | unknown path / wrong method | FastAPI's default body |

## Example

```
curl -X POST http://127.0.0.1:8000/rank -H "Content-Type: application/json" -d @examples/default_villa.json
```

The answer starts with `{"heat_kwh": {"windows": …, "walls": …, …, "total": …}, "options": [{"change":
…, "label": …, "cost": …, "saving_kwh": …, "saving_pct": …}, …]}`.
