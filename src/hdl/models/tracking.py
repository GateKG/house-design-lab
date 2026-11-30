"""Experiment tracking with MLflow (local, free, no account).

Every training or evaluation run is logged with its parameters, metrics and code version,
so any number in the report can be traced to the run that produced it. Runs are stored in
`mlruns/` (not committed); summaries with run IDs are committed under `results/`.
Browse them with: `uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager

from .. import config

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")


def git_commit() -> str:
    """The current commit hash, plus "+uncommitted" if tracked files have changes; "unknown" if git cannot run.

    Files under results/ are outputs, so rewriting one (as each evaluation command does) does not mark the
    code as changed."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.ROOT, capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)results"],
            cwd=config.ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return out.stdout.strip() + ("+uncommitted" if dirty.stdout.strip() else "")
    except Exception:  # noqa: BLE001
        return "unknown"


@contextmanager
def run(experiment: str, name: str, params: dict | None = None):
    """Start an MLflow run; yields a logger with `.metrics(dict)`, the run id and the code version.

    The code version (`git_commit`) is read when the run starts, so edits made while a long run is going
    cannot change what it records."""
    import mlflow

    folder = config.ROOT / "mlruns"
    folder.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(folder / 'mlflow.db').as_posix()}")
    mlflow.set_experiment(experiment)
    commit = git_commit()
    with mlflow.start_run(run_name=name) as active:
        mlflow.set_tag("git_commit", commit)
        if params:
            mlflow.log_params({k: str(v)[:250] for k, v in params.items()})
        yield _Logger(mlflow, active.info.run_id, commit)


class _Logger:
    def __init__(self, mlflow, run_id: str, git_commit: str):
        self._mlflow = mlflow
        self.run_id = run_id
        self.git_commit = git_commit

    def metrics(self, values: dict, prefix: str = "") -> None:
        flat = {f"{prefix}{k}": float(v) for k, v in values.items() if isinstance(v, (int, float))}
        if flat:
            self._mlflow.log_metrics(flat)
