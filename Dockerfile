# The served route: the UAE heat model behind the JSON API in src/hdl/serve.py.
#   docker build -t house-design-lab-api .
#   docker run --rm -p 8000:8000 house-design-lab-api
#   curl -X POST localhost:8000/predict -H "Content-Type: application/json" -d @examples/default_villa.json
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy MLFLOW_DISABLE_AGENT_HINT=1 PYTHONUNBUFFERED=1
WORKDIR /app

# dependencies first (exact versions from uv.lock), so code changes do not reinstall them
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY schema ./schema
COPY data/weather ./data/weather
COPY data/reference ./data/reference
COPY models/uae_heat ./models/uae_heat
RUN uv sync --locked --no-dev

EXPOSE 8000
USER nobody
HEALTHCHECK --interval=30s --timeout=5s CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["/app/.venv/bin/hdl", "serve", "--host", "0.0.0.0", "--port", "8000"]
