"""Tier 1 — One-time world bootstrap CLI.

Usage:
    python -m pipeline.tier1_bootstrap \\
        --data-dir /path/to/docs \\
        --name "My World Graph" \\
        --simulation-context "Investment signal extraction from social media"

This script:
  1. Scans --data-dir for .pdf / .md / .txt files
  2. Generates an ontology from the documents via LLM
  3. Creates a new Zep standalone graph and sets the ontology
  4. Ingests all documents (chunked) and waits for Zep processing
  5. Runs the profile_updater to snapshot the entity list
  6. Writes pipeline_state.json with graph_id and metadata

After this completes, run tier2_daily.py daily to extend the world.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Bootstrap: import pipeline.config first so sys.path is patched
from pipeline.config import Config
from pipeline.core.logger import get_pipeline_logger
from pipeline.core.state_manager import StateManager
from pipeline.steps.ingest import ingest_documents
from pipeline.steps.profile_updater import update_profiles

from app.services.graph_builder import GraphBuilderService
from app.services.ontology_generator_en import OntologyGenerator
from app.utils.file_parser import FileParser

logger = get_pipeline_logger("pipeline.tier1", log_dir=Config.PIPELINE_DATA_DIR)

_SUPPORTED_EXTENSIONS = {".pdf", ".md", ".txt"}


def _collect_files(data_dir: Path) -> list[Path]:
    files = [p for p in data_dir.rglob("*") if p.suffix.lower() in _SUPPORTED_EXTENSIONS and p.is_file()]
    files.sort()
    return files


def run(
    data_dir: Path,
    graph_name: str,
    simulation_context: str,
    pipeline_data_dir: Path,
    force_rebuild: bool = False,
) -> str:
    """Run the full Tier-1 bootstrap. Returns the graph_id."""
    pipeline_data_dir.mkdir(parents=True, exist_ok=True)
    state = StateManager(pipeline_data_dir)

    if state.graph_id and not force_rebuild:
        logger.info("Graph already bootstrapped (graph_id=%s). Use --force to rebuild.", state.graph_id)
        return state.graph_id

    # ---- Collect files -------------------------------------------------------
    files = _collect_files(data_dir)
    if not files:
        logger.error("No .pdf/.md/.txt files found in %s", data_dir)
        sys.exit(1)
    logger.info("Found %d documents in %s", len(files), data_dir)

    # ---- Generate ontology ---------------------------------------------------
    logger.info("Generating ontology from %d documents …", len(files))
    texts = [FileParser.extract_text(str(f)) for f in files]
    ontology_gen = OntologyGenerator()
    ontology = ontology_gen.generate(
        document_texts=texts,
        simulation_requirement=simulation_context,
    )
    entity_types = [et["name"] for et in ontology.get("entity_types", [])]
    logger.info("Ontology: %d entity types, %d edge types",
                len(ontology.get("entity_types", [])),
                len(ontology.get("edge_types", [])))

    # ---- Create graph --------------------------------------------------------
    builder = GraphBuilderService(api_key=Config.ZEP_API_KEY)
    graph_id = builder.create_graph(name=graph_name)
    logger.info("Created graph: %s", graph_id)

    builder.set_ontology(graph_id, ontology)
    logger.info("Ontology set on graph.")

    # Persist early so a crash after graph creation is recoverable
    state.graph_id = graph_id
    state.entity_types = entity_types
    state.set("graph_name", graph_name)
    state.set("simulation_context", simulation_context)
    state.save()

    # ---- Ingest documents ----------------------------------------------------
    logger.info("Ingesting %d documents …", len(files))
    ingested = ingest_documents(
        file_paths=files,
        graph_id=graph_id,
        state=state,
        force=force_rebuild,
    )
    logger.info("Ingested %d / %d files.", len(ingested), len(files))

    # ---- Snapshot entity profiles --------------------------------------------
    logger.info("Building master_profiles.json …")
    result = update_profiles(graph_id=graph_id, state=state, data_dir=pipeline_data_dir)
    logger.info("Profile snapshot: %s", result["diff_summary"])

    logger.info("Bootstrap complete. graph_id=%s  State saved to %s", graph_id, pipeline_data_dir / "pipeline_state.json")
    return graph_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Tier-1: one-time world graph bootstrap")
    parser.add_argument("--data-dir", required=True, type=Path, help="Directory of foundational documents (.pdf/.md/.txt)")
    parser.add_argument("--name", default="MiroFish World Graph", help="Name for the Zep graph")
    parser.add_argument("--simulation-context", default="Social media opinion simulation for investment signal extraction",
                        help="Brief description of the simulation purpose (used for ontology generation)")
    parser.add_argument("--pipeline-data-dir", type=Path, default=Config.PIPELINE_DATA_DIR,
                        help="Where pipeline_state.json and snapshots are written")
    parser.add_argument("--force", action="store_true", help="Force rebuild even if a graph already exists")
    args = parser.parse_args()

    run(
        data_dir=args.data_dir,
        graph_name=args.name,
        simulation_context=args.simulation_context,
        pipeline_data_dir=args.pipeline_data_dir,
        force_rebuild=args.force,
    )


if __name__ == "__main__":
    main()
