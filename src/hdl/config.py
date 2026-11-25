"""Project paths and settings.

Settings come from environment variables, or from a `.env` file at the repository
root (copy `.env.example`). Nothing secret is stored or needed.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("HDL_ROOT", Path(__file__).resolve().parents[2]))
SCHEMA_DIR = ROOT / "schema"
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
WEATHER_EPW = DATA_DIR / "weather" / "ARE_AZ_Abu.Dhabi.Intl.AP.412170_TMYx.2011-2025.epw"


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


_DOTENV = _read_dotenv(ROOT / ".env")


def setting(name: str, default: str | None = None) -> str | None:
    """Return an environment variable, else the value in .env, else `default`."""
    return os.environ.get(name) or _DOTENV.get(name) or default


def energyplus_exe() -> Path:
    """Path to the EnergyPlus executable; raises a clear error when it is not configured."""
    folder = setting("HDL_ENERGYPLUS_DIR")
    if not folder:
        raise RuntimeError("EnergyPlus is not configured: set HDL_ENERGYPLUS_DIR (see .env.example).")
    exe = Path(folder) / ("energyplus.exe" if os.name == "nt" else "energyplus")
    if not exe.exists():
        raise RuntimeError(f"EnergyPlus executable not found: {exe}")
    return exe


def energyplus_available() -> bool:
    """True when EnergyPlus is configured and its executable is found."""
    try:
        energyplus_exe()
    except RuntimeError:
        return False
    return True


def runs_dir() -> Path:
    """Scratch folder for simulation run files (created if missing)."""
    folder = Path(setting("HDL_RUNS_DIR") or Path(tempfile.gettempdir()) / "hdl_eplus_runs")
    folder.mkdir(parents=True, exist_ok=True)
    return folder
