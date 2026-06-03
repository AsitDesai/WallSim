"""Seed generator — extract today's key event from new daily documents.

Reads the freshly-ingested daily documents, calls the LLM to extract a
structured "seed event" (headline, entities, market impact), and writes
seed_event.json to the pipeline data directory.

The seed event is used by the state_injector to prime agent profiles and
by the sim_runner to generate the initial post that kicks off the sim.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline.config import Config
from pipeline.core.state_manager import StateManager

from app.utils.file_parser import FileParser
from app.utils.llm_client import LLMClient

logger = logging.getLogger("pipeline.seed_generator")

_SEED_FILE = "seed_event.json"

_SYSTEM_PROMPT = """You are a financial news analyst. Given one or more news articles or research documents,
extract the single most market-relevant event for today's simulation.

Return a JSON object with exactly these keys:
{
  "headline": "<one-sentence summary of the main event>",
  "entities": ["<entity name 1>", "<entity name 2>", ...],
  "market_impact": "<brief description of expected market/social reaction>",
  "sentiment": "positive" | "negative" | "neutral",
  "keywords": ["<keyword1>", "<keyword2>", ...]
}

Be concise. The headline should be suitable as an opening social-media post."""


def generate_seed(
    daily_files: list[Path],
    state: StateManager,
    data_dir: Path,
) -> dict:
    """Extract a seed event from *daily_files* and write seed_event.json.

    Returns the seed event dict.
    """
    if not daily_files:
        logger.warning("No daily files provided — using empty seed event")
        seed = {
            "headline": "No new events today.",
            "entities": [],
            "market_impact": "N/A",
            "sentiment": "neutral",
            "keywords": [],
        }
        _write(seed, data_dir)
        return seed

    # Combine texts (truncated to avoid token overflow)
    combined = ""
    for path in daily_files:
        try:
            text = FileParser.extract_text(str(path))
            combined += f"\n\n--- {path.name} ---\n{text[:3000]}"
        except Exception:
            logger.warning("Could not read %s", path.name)

    combined = combined[:12000]  # guard against very large inputs

    llm = LLMClient()
    logger.info("Calling LLM to extract seed event from %d docs …", len(daily_files))
    try:
        seed = llm.chat_json(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": f"Documents:\n{combined}\n\nExtract the seed event."},
            ],
            temperature=0.2,
        )
    except Exception:
        logger.exception("LLM seed extraction failed, using fallback")
        seed = {
            "headline": f"Market update from {daily_files[0].name}",
            "entities": [],
            "market_impact": "Unknown",
            "sentiment": "neutral",
            "keywords": [],
        }

    # Ensure all required keys exist
    for key in ("headline", "entities", "market_impact", "sentiment", "keywords"):
        seed.setdefault(key, [] if key in ("entities", "keywords") else "")

    _write(seed, data_dir)
    state.set("last_seed_event", seed)
    state.save()
    logger.info("Seed event: %s", seed.get("headline", ""))
    return seed


def _write(seed: dict, data_dir: Path) -> None:
    path = data_dir / _SEED_FILE
    path.write_text(json.dumps(seed, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote %s", path)
