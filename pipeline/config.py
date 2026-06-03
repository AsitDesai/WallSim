"""Pipeline configuration.

Loads .env from the repo root, patches sys.path so MiroFish backend
modules are importable as `from app.services.X import Y`, and exposes
all pipeline-relevant settings as typed class attributes.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Locate repo root (parent of this file's directory)
# ---------------------------------------------------------------------------
_PIPELINE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PIPELINE_DIR.parent
_BACKEND_DIR = _REPO_ROOT / "backend"

# Load .env before anything else so os.environ is populated
_env_path = _REPO_ROOT / ".env"
if _env_path.exists():
    with open(_env_path, encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _key, _, _val = _line.partition("=")
            os.environ.setdefault(_key.strip(), _val.strip())

# Add backend/ to sys.path so `from app.services.X import Y` works
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))


class Config:
    # ---- LLM ----------------------------------------------------------------
    LLM_API_KEY: str = os.environ.get("LLM_API_KEY", "")
    LLM_BASE_URL: str = os.environ.get("LLM_BASE_URL", "")
    LLM_MODEL_NAME: str = os.environ.get("LLM_MODEL_NAME", "")

    # ---- Zep ----------------------------------------------------------------
    ZEP_API_KEY: str = os.environ.get("ZEP_API_KEY", "")
    ZEP_API_URL: str = os.environ.get("ZEP_API_URL", "")  # empty → Zep Cloud

    # ---- Pipeline data directory --------------------------------------------
    # All pipeline state, snapshots, and reports live here.
    # Default: <repo_root>/pipeline_data
    PIPELINE_DATA_DIR: Path = Path(
        os.environ.get("PIPELINE_DATA_DIR", str(_REPO_ROOT / "pipeline_data"))
    )

    # ---- Simulation defaults ------------------------------------------------
    SIM_MAX_ROUNDS: int = int(os.environ.get("SIM_MAX_ROUNDS", "100"))
    SIM_NUM_AGENTS: int = int(os.environ.get("SIM_NUM_AGENTS", "200"))

    # ---- Scheduler ----------------------------------------------------------
    # Cron expression for the daily Tier-2 run (default: 2:00 AM)
    SCHEDULER_HOUR: int = int(os.environ.get("SCHEDULER_HOUR", "2"))
    SCHEDULER_MINUTE: int = int(os.environ.get("SCHEDULER_MINUTE", "0"))

    # ---- Paths (derived) ----------------------------------------------------
    REPO_ROOT: Path = _REPO_ROOT
    BACKEND_DIR: Path = _BACKEND_DIR
