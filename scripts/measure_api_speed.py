"""Time the JSON API on this machine and save results/api_speed.json.

Starts `hdl serve` as a fresh process and times how long it takes to answer GET /health (the cold start: starting
Python, importing the packages and the start-up checks, which hash and open the seven ONNX files), then the first
ranking. Then it sends the default villa (examples/default_villa.json) to POST /predict and POST /rank one request at
a time (200 each after 10 warm-up requests: median and 95th percentile), and finally 400 rankings from 8 clients at
once (rankings a second).
One server process with one worker, on localhost, so the times leave out the network.

    uv run python scripts/measure_api_speed.py
"""

from __future__ import annotations

import json
import platform
import statistics
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from hdl import config
from hdl.models.tracking import git_commit

PORT = 8799
URL = f"http://127.0.0.1:{PORT}"
BODY = (config.ROOT / "examples" / "default_villa.json").read_bytes()


def post(path: str) -> float:
    """One request; its round trip in milliseconds."""
    req = urllib.request.Request(URL + path, data=BODY, headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    return (time.perf_counter() - started) * 1000


def wait_for_health(started: float, limit_s: float = 120) -> float:
    """Seconds from `started` until GET /health answers."""
    while time.perf_counter() - started < limit_s:
        try:
            with urllib.request.urlopen(URL + "/health", timeout=2) as r:
                if r.status == 200:
                    return time.perf_counter() - started
        except OSError:
            time.sleep(0.02)
    raise RuntimeError(f"the API did not answer /health within {limit_s} s")


def latency(path: str, n: int = 200, warm_up: int = 10) -> dict[str, float | int]:
    """Median and 95th percentile of n requests sent one at a time."""
    for _ in range(warm_up):
        post(path)
    ms = [post(path) for _ in range(n)]
    return {
        "requests": n,
        "ms_median": round(statistics.median(ms), 2),
        "ms_p95": round(statistics.quantiles(ms, n=20)[18], 2),
    }


def throughput(path: str, clients: int = 8, total: int = 400) -> dict[str, float | int]:
    """Requests a second with `clients` sending at once."""
    started = time.perf_counter()
    with ThreadPoolExecutor(clients) as pool:
        list(pool.map(lambda _: post(path), range(total)))
    seconds = time.perf_counter() - started
    return {"clients": clients, "requests": total, "per_second": round(total / seconds, 1)}


def cpu_name() -> str:
    """The processor's marketing name, where the system gives it."""
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            return next(line.split(":", 1)[1].strip() for line in f if line.startswith("model name"))
    except (OSError, StopIteration):
        return platform.processor() or "unknown"


def main() -> None:
    """Start the API, time it and save the results."""
    started = time.perf_counter()
    server = subprocess.Popen(
        [sys.executable, "-c", "from hdl.cli import main; main()", "serve", "--port", str(PORT)],
        cwd=config.ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        cold_start = wait_for_health(started)
        first_rank_ms = post("/rank")  # the first prediction (the ONNX files were opened at start-up)
        out = {
            "description": __doc__.split("\n\n")[0] + " " + " ".join(__doc__.split("\n\n")[1].split()),
            "cold_start_s": round(cold_start, 2),
            "first_rank_s": round(first_rank_ms / 1000, 2),
            "predict": latency("/predict"),
            "rank": latency("/rank"),
            "rank_concurrent": throughput("/rank"),
            "python": platform.python_version(),
            "cpu": cpu_name(),
            "system": f"{platform.system()} {platform.release()}",
            "code_version": git_commit(),
            "date": date.today().isoformat(),
        }
    finally:
        server.terminate()
        server.wait(timeout=30)
    path = config.RESULTS_DIR / "api_speed.json"
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
