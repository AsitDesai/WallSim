"""Profile updater — snapshot the current graph entity list.

After ingestion, the Zep graph may contain new entities. This step
reads all graph nodes and writes a master_profiles.json snapshot so
that downstream steps (state_injector, sim_runner) can inject
up-to-date world knowledge into agent profiles before each simulation.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pipeline.config import Config
from pipeline.core.entity_diff import diff_entities
from pipeline.core.state_manager import StateManager

from app.services.zep_tools import ZepToolsService

logger = logging.getLogger("pipeline.profile_updater")

_SNAPSHOT_FILE = "master_profiles.json"


def update_profiles(
    graph_id: str,
    state: StateManager,
    data_dir: Path,
) -> dict:
    """Read all graph nodes and write a fresh master_profiles.json snapshot.

    Returns a dict with keys: total_nodes, total_edges, entity_types, diff_summary.
    """
    tools = ZepToolsService(api_key=Config.ZEP_API_KEY)

    logger.info("Fetching all graph nodes from %s …", graph_id)
    nodes = tools.get_all_nodes(graph_id)
    edges = tools.get_all_edges(graph_id)

    # Build entity snapshot
    entity_names_before = set(state.get("entity_names", []))
    entity_names_after: set[str] = set()
    entity_records: list[dict] = []

    for node in nodes:
        entity_names_after.add(node.name)
        entity_records.append({
            "uuid": node.uuid,
            "name": node.name,
            "labels": node.labels,
            "summary": node.summary,
        })

    ediff = diff_entities(entity_names_before, entity_names_after)
    logger.info("Entity diff: %s", ediff.summary())

    # Persist snapshot
    snapshot_path = data_dir / _SNAPSHOT_FILE
    snapshot = {
        "graph_id": graph_id,
        "total_nodes": len(nodes),
        "total_edges": len(edges),
        "entities": entity_records,
    }
    snapshot_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Wrote %s (%d entities)", snapshot_path.name, len(entity_records))

    # Update state
    state.set("entity_names", sorted(entity_names_after))
    state.set("master_profiles_path", str(snapshot_path))
    state.save()

    return {
        "total_nodes": len(nodes),
        "total_edges": len(edges),
        "entity_types": list({lbl for n in nodes for lbl in n.labels if lbl not in ("Entity", "Node")}),
        "diff_summary": ediff.summary(),
    }
