"""Ingest step — parse documents and add them to the Zep graph.

Called by both tier1_bootstrap (initial world build) and tier2_daily
(incremental daily updates). Skips files already recorded in state.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

from pipeline.config import Config
from pipeline.core.file_tracker import file_hash
from pipeline.core.state_manager import StateManager

# MiroFish backend imports (available because pipeline.config patches sys.path)
from app.utils.file_parser import FileParser
from app.services.graph_builder import GraphBuilderService

logger = logging.getLogger("pipeline.ingest")


def ingest_documents(
    file_paths: list[Path],
    graph_id: str,
    state: StateManager,
    *,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
    batch_size: int = 3,
    force: bool = False,
    progress_callback: Callable | None = None,
) -> list[Path]:
    """Parse and ingest *file_paths* into *graph_id*, skipping already-processed files.

    Returns the list of files that were actually ingested this call.
    """
    builder = GraphBuilderService(api_key=Config.ZEP_API_KEY)
    ingested: list[Path] = []

    for path in file_paths:
        fhash = file_hash(path)

        if not force and state.is_file_processed(fhash):
            logger.info("Skipping already-ingested file: %s", path.name)
            continue

        logger.info("Ingesting %s …", path.name)
        try:
            text = FileParser.extract_text(str(path))
            if not text.strip():
                logger.warning("Empty text extracted from %s, skipping", path.name)
                continue

            episode_uuids = builder.ingest_into_existing_graph(
                graph_id=graph_id,
                text=text,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                batch_size=batch_size,
                progress_callback=progress_callback,
            )

            state.mark_file_processed(fhash, {
                "path": str(path),
                "name": path.name,
                "size": path.stat().st_size,
                "episodes": len(episode_uuids),
            })
            state.save()
            ingested.append(path)
            logger.info("Ingested %s → %d episodes", path.name, len(episode_uuids))

        except Exception:
            logger.exception("Failed to ingest %s", path.name)
            # Continue with remaining files — partial ingestion is better than none

    return ingested
