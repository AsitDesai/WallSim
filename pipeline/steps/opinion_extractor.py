"""Opinion extractor — parse simulation action logs and extract opinion shifts.

Reads twitter/actions.jsonl and reddit/actions.jsonl from the simulation
output directory, filters for CREATE_POST and COMMENT actions, and writes
a structured opinion_shifts.jsonl file to the pipeline data directory.

Each line in opinion_shifts.jsonl is a JSON object:
  {
    "simulation_id": "...",
    "platform": "twitter" | "reddit",
    "round": 42,
    "agent_id": 7,
    "agent_name": "...",
    "action_type": "CREATE_POST" | "COMMENT",
    "content": "the post/comment text",
    "sentiment": "positive" | "negative" | "neutral",   # simple keyword heuristic
  }
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from app.services.simulation_runner import SimulationRunner

logger = logging.getLogger("pipeline.opinion_extractor")

_OPINION_ACTIONS = {"CREATE_POST", "COMMENT", "QUOTE_POST", "REPOST"}
_POSITIVE_WORDS = {"rise", "surge", "gain", "up", "bullish", "positive", "growth", "rally", "boom", "strong"}
_NEGATIVE_WORDS = {"fall", "drop", "crash", "down", "bearish", "negative", "loss", "slump", "weak", "risk"}

_OUTPUT_FILE = "opinion_shifts.jsonl"


def _simple_sentiment(text: str) -> str:
    t = text.lower()
    pos = sum(1 for w in _POSITIVE_WORDS if w in t)
    neg = sum(1 for w in _NEGATIVE_WORDS if w in t)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def _load_platform_actions(sim_dir: Path, platform: str) -> list[dict]:
    log_path = sim_dir / platform / "actions.jsonl"
    if not log_path.exists():
        logger.warning("actions.jsonl not found: %s", log_path)
        return []
    entries = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return entries


def extract(simulation_id: str, data_dir: Path) -> list[dict]:
    """Parse action logs and write opinion_shifts.jsonl. Returns the list of shifts."""
    sim_dir = Path(SimulationRunner.RUN_STATE_DIR) / simulation_id
    if not sim_dir.exists():
        logger.warning("Simulation directory not found: %s", sim_dir)
        return []

    shifts: list[dict] = []

    for platform in ("twitter", "reddit"):
        entries = _load_platform_actions(sim_dir, platform)
        for entry in entries:
            action_type = entry.get("action_type", "")
            if action_type not in _OPINION_ACTIONS:
                continue

            args = entry.get("action_args", {})
            content = (
                args.get("content", "")
                or args.get("post_content", "")
                or args.get("comment_content", "")
                or args.get("quote_content", "")
                or ""
            )
            if not content:
                continue

            shift = {
                "simulation_id": simulation_id,
                "platform": platform,
                "round": entry.get("round", 0),
                "agent_id": entry.get("agent_id", -1),
                "agent_name": entry.get("agent_name", ""),
                "action_type": action_type,
                "content": content[:500],
                "sentiment": _simple_sentiment(content),
            }
            shifts.append(shift)

    # Append to opinion_shifts.jsonl (accumulates across daily runs)
    out_path = data_dir / _OUTPUT_FILE
    with open(out_path, "a", encoding="utf-8") as f:
        for shift in shifts:
            f.write(json.dumps(shift, ensure_ascii=False) + "\n")

    logger.info("Extracted %d opinion shifts from simulation %s", len(shifts), simulation_id)
    return shifts
