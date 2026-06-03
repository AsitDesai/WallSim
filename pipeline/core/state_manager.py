"""Pipeline state persistence.

The canonical state file is <PIPELINE_DATA_DIR>/pipeline_state.json.
It records everything needed to resume or extend the pipeline:
  - graph_id: the Zep standalone graph UUID
  - entity_types: ontology entity/edge types set on the graph
  - processed_files: hash → metadata mapping (via file_tracker)
  - last_run: ISO timestamp of the last Tier-2 run
  - daily_runs: list of per-run metadata dicts
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_STATE_FILE = "pipeline_state.json"


class StateManager:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._path = data_dir / _STATE_FILE
        self._state: dict[str, Any] = self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        if self._path.exists():
            try:
                return json.loads(self._path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return {}
        return {}

    def save(self) -> None:
        self._path.write_text(json.dumps(self._state, indent=2, ensure_ascii=False), encoding="utf-8")

    # ------------------------------------------------------------------
    # Graph identity
    # ------------------------------------------------------------------
    @property
    def graph_id(self) -> str | None:
        return self._state.get("graph_id")

    @graph_id.setter
    def graph_id(self, value: str) -> None:
        self._state["graph_id"] = value

    # ------------------------------------------------------------------
    # Ontology / entity types
    # ------------------------------------------------------------------
    @property
    def entity_types(self) -> list[str]:
        return self._state.get("entity_types", [])

    @entity_types.setter
    def entity_types(self, value: list[str]) -> None:
        self._state["entity_types"] = value

    # ------------------------------------------------------------------
    # Processed files (delegated to file_tracker entries stored here)
    # ------------------------------------------------------------------
    @property
    def processed_files(self) -> dict[str, Any]:
        return self._state.setdefault("processed_files", {})

    def mark_file_processed(self, file_hash: str, metadata: dict[str, Any]) -> None:
        self.processed_files[file_hash] = {**metadata, "processed_at": _now()}

    def is_file_processed(self, file_hash: str) -> bool:
        return file_hash in self.processed_files

    # ------------------------------------------------------------------
    # Daily run log
    # ------------------------------------------------------------------
    def record_run(self, run_meta: dict[str, Any]) -> None:
        runs = self._state.setdefault("daily_runs", [])
        runs.append({**run_meta, "timestamp": _now()})
        self._state["last_run"] = _now()

    @property
    def last_run(self) -> str | None:
        return self._state.get("last_run")

    # ------------------------------------------------------------------
    # Raw access (for ad-hoc fields)
    # ------------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._state[key] = value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
