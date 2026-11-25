"""Dataset manifest: what every data file is, its size, row count and SHA-256 fingerprint."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from .. import config


def sha256(path: Path) -> str:
    """SHA-256 fingerprint of a file, as a hex string."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _rows(path: Path) -> int | None:
    if path.suffix == ".parquet":
        return int(pd.read_parquet(path, columns=[]).shape[0]) if path.stat().st_size else 0
    if path.suffix == ".csv":
        return max(sum(1 for _ in path.open(encoding="utf-8", errors="replace")) - 1, 0)
    if path.suffix == ".jsonl":
        return sum(1 for line in path.open(encoding="utf-8") if line.strip())
    return None


def entry(path: Path) -> dict:
    """One file's manifest entry: path from the repository root, size in bytes, rows (None if not a table), SHA-256."""
    return {
        "path": path.relative_to(config.ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "rows": _rows(path),
        "sha256": sha256(path),
    }


def write_manifest(paths: list[Path], out: Path | None = None) -> dict:
    """Write the manifest of these files (sorted by path) to `out`, by default data/manifest.json, and return it."""
    out = out or config.DATA_DIR / "manifest.json"
    data = {"files": [entry(p) for p in sorted(paths)]}
    out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    return data
