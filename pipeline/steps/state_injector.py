"""State injector — enrich agent profiles with graph context before simulation.

Reads master_profiles.json (entity snapshot from the Zep graph) and
seed_event.json (today's key event), then writes pre_run_profiles.json.

Each agent profile gets a "--- Prior Context ---" block appended to its
`persona` / `bio` field so that OASIS agents start the simulation aware
of the current world state and today's event.

The injected block is intentionally short (~200 tokens) to avoid bloating
the 131k context limit across 1500+ agents.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline.core.state_manager import StateManager

logger = logging.getLogger("pipeline.state_injector")

_PRE_RUN_FILE = "pre_run_profiles.json"
_CONTEXT_TEMPLATE = (
    "\n\n--- Prior Context ---\n"
    "Today's key event: {headline}\n"
    "Market sentiment: {sentiment}\n"
    "Relevant entities: {entities}\n"
    "Expected impact: {market_impact}"
)


def inject_state(
    state: StateManager,
    data_dir: Path,
) -> Path:
    """Append seed-event context to each agent profile and write pre_run_profiles.json.

    Returns the path to the written file.
    """
    # Load master profiles
    profiles_path = Path(state.get("master_profiles_path", data_dir / "master_profiles.json"))
    if not profiles_path.exists():
        raise FileNotFoundError(f"master_profiles.json not found at {profiles_path}")

    snapshot = json.loads(profiles_path.read_text(encoding="utf-8"))
    entities = snapshot.get("entities", [])

    # Load seed event
    seed_path = data_dir / "seed_event.json"
    seed: dict = {}
    if seed_path.exists():
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
    else:
        logger.warning("seed_event.json not found — injecting empty context")

    context_block = _CONTEXT_TEMPLATE.format(
        headline=seed.get("headline", "No event"),
        sentiment=seed.get("sentiment", "neutral"),
        entities=", ".join(seed.get("entities", [])[:5]) or "N/A",
        market_impact=seed.get("market_impact", "Unknown"),
    )

    # Enrich entity records
    enriched = []
    for entity in entities:
        enriched_entity = dict(entity)
        summary = enriched_entity.get("summary", "") or ""
        enriched_entity["summary"] = summary + context_block
        enriched.append(enriched_entity)

    out = {
        "graph_id": snapshot.get("graph_id", ""),
        "total_nodes": len(enriched),
        "seed_headline": seed.get("headline", ""),
        "entities": enriched,
    }

    out_path = data_dir / _PRE_RUN_FILE
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote %s (%d enriched profiles)", out_path.name, len(enriched))

    state.set("pre_run_profiles_path", str(out_path))
    state.save()
    return out_path
