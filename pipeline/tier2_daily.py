"""Tier 2 — Daily automated pipeline (2 AM → 8:30 AM).

Orchestrates the full daily intelligence cycle:
  Step 1:  Scan for new daily documents
  Step 2:  Ingest new docs into existing Zep graph
  Step 3:  Update entity profile snapshot
  Step 4:  Generate seed event from today's docs
  Step 5:  Inject seed context into agent profiles
  Step 6:  Prepare + launch simulation
  Step 7:  Wait for simulation to complete
  Step 8:  Extract opinion shifts
  Step 9:  Build investment signal report
  Step 10: Archive run artifacts

Usage:
    python -m pipeline.tier2_daily [--dry-run] [--daily-dir /path/to/docs]
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import date
from pathlib import Path

from pipeline.config import Config
from pipeline.core.logger import get_pipeline_logger
from pipeline.core.state_manager import StateManager
from pipeline.steps.ingest import ingest_documents
from pipeline.steps.profile_updater import update_profiles
from pipeline.steps.seed_generator import generate_seed
from pipeline.steps.state_injector import inject_state
from pipeline.steps import sim_runner as sim_runner_mod
# opinion_extractor and report_builder are imported lazily inside run()
# so this file remains importable before those modules exist.

logger = get_pipeline_logger("pipeline.tier2", log_dir=Config.PIPELINE_DATA_DIR)


def _step(n: int, name: str) -> None:
    logger.info("=" * 60)
    logger.info("STEP %d: %s", n, name)
    logger.info("=" * 60)


def run(
    daily_dir: Path | None,
    simulation_requirement: str,
    pipeline_data_dir: Path,
    dry_run: bool = False,
    max_rounds: int | None = None,
) -> dict:
    """Run the full Tier-2 daily pipeline. Returns a summary dict."""
    start = time.time()
    today = date.today().isoformat()
    logger.info("Tier-2 daily pipeline START — %s (dry_run=%s)", today, dry_run)

    state = StateManager(pipeline_data_dir)
    if not state.graph_id:
        logger.error("No graph_id in pipeline_state.json — run tier1_bootstrap first!")
        sys.exit(1)

    summary: dict = {"date": today, "steps": {}}

    # ---- Step 1: Collect daily documents -----------------------------------
    _step(1, "Collect daily documents")
    daily_files: list[Path] = []
    if daily_dir and daily_dir.exists():
        daily_files = [p for p in daily_dir.rglob("*") if p.suffix.lower() in {".pdf", ".md", ".txt"} and p.is_file()]
    logger.info("Found %d new documents", len(daily_files))
    summary["steps"]["1_collect"] = {"files": len(daily_files)}

    # ---- Step 2: Ingest new documents --------------------------------------
    _step(2, "Ingest new documents into Zep graph")
    if daily_files and not dry_run:
        ingested = ingest_documents(file_paths=daily_files, graph_id=state.graph_id, state=state)
        summary["steps"]["2_ingest"] = {"ingested": len(ingested)}
    else:
        logger.info("dry_run or no files — skipping ingest")
        summary["steps"]["2_ingest"] = {"ingested": 0}

    # ---- Step 3: Update entity profile snapshot ----------------------------
    _step(3, "Update entity profile snapshot")
    if not dry_run:
        profile_result = update_profiles(graph_id=state.graph_id, state=state, data_dir=pipeline_data_dir)
        summary["steps"]["3_profiles"] = profile_result
    else:
        logger.info("dry_run — skipping profile update")
        summary["steps"]["3_profiles"] = {}

    # ---- Step 4: Generate seed event ---------------------------------------
    _step(4, "Generate seed event")
    if not dry_run:
        seed = generate_seed(daily_files=daily_files, state=state, data_dir=pipeline_data_dir)
    else:
        seed = {"headline": "dry-run placeholder", "sentiment": "neutral", "entities": [], "market_impact": "", "keywords": []}
    summary["steps"]["4_seed"] = {"headline": seed.get("headline", "")}

    # ---- Step 5: Inject state into agent profiles --------------------------
    _step(5, "Inject seed context into agent profiles")
    profiles_path = pipeline_data_dir / "master_profiles.json"
    if profiles_path.exists():
        if not dry_run:
            inject_state(state=state, data_dir=pipeline_data_dir)
        summary["steps"]["5_inject"] = {"done": True}
    else:
        logger.warning("master_profiles.json not found — skipping inject (run tier1_bootstrap first)")
        summary["steps"]["5_inject"] = {"done": False, "reason": "master_profiles.json missing"}

    # ---- Step 6: Prepare + launch simulation --------------------------------
    _step(6, "Prepare and launch simulation")
    simulation_id = sim_runner_mod.prepare_and_run(
        state=state,
        simulation_requirement=simulation_requirement,
        data_dir=pipeline_data_dir,
        max_rounds=max_rounds,
        dry_run=dry_run,
    )
    summary["steps"]["6_sim_start"] = {"simulation_id": simulation_id}
    logger.info("Simulation ID: %s", simulation_id)

    # ---- Step 7: Wait for simulation to complete ----------------------------
    _step(7, "Wait for simulation completion")
    if not dry_run:
        completed = sim_runner_mod.wait_for_completion(simulation_id, timeout_hours=6.0)
        summary["steps"]["7_sim_wait"] = {"completed": completed}
    else:
        logger.info("dry_run — skipping wait")
        summary["steps"]["7_sim_wait"] = {"completed": False, "dry_run": True}

    # ---- Step 8: Extract opinion shifts ------------------------------------
    _step(8, "Extract opinion shifts")
    if not dry_run:
        from pipeline.steps import opinion_extractor
        shifts = opinion_extractor.extract(simulation_id=simulation_id, data_dir=pipeline_data_dir)
        summary["steps"]["8_opinions"] = {"shifts": len(shifts)}
    else:
        logger.info("dry_run — skipping opinion extraction")
        summary["steps"]["8_opinions"] = {"shifts": 0}

    # ---- Step 9: Build investment signal report ----------------------------
    _step(9, "Build investment signal report")
    if not dry_run:
        from pipeline.steps import report_builder
        report_path = report_builder.build(
            simulation_id=simulation_id,
            state=state,
            data_dir=pipeline_data_dir,
            seed=seed,
        )
        summary["steps"]["9_report"] = {"path": str(report_path)}
    else:
        logger.info("dry_run — skipping report build")
        summary["steps"]["9_report"] = {}

    # ---- Step 10: Archive -------------------------------------------------
    _step(10, "Archive run artifacts")
    archive_dir = pipeline_data_dir / "runs" / today
    archive_dir.mkdir(parents=True, exist_ok=True)
    state.record_run({"simulation_id": simulation_id, "date": today, "dry_run": dry_run})
    state.save()
    summary["steps"]["10_archive"] = {"archive_dir": str(archive_dir)}

    elapsed = time.time() - start
    logger.info("Tier-2 daily pipeline DONE in %.0fs (%.1f min)", elapsed, elapsed / 60)
    summary["elapsed_seconds"] = round(elapsed, 1)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Tier-2: daily automated intelligence pipeline")
    parser.add_argument("--daily-dir", type=Path, default=None,
                        help="Directory of today's new documents (.pdf/.md/.txt)")
    parser.add_argument("--simulation-context",
                        default="Analyze social media reactions to identify investment signals",
                        help="Simulation requirement passed to the LLM")
    parser.add_argument("--pipeline-data-dir", type=Path, default=Config.PIPELINE_DATA_DIR)
    parser.add_argument("--max-rounds", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true",
                        help="Run all steps but skip actual simulation start and LLM calls")
    args = parser.parse_args()

    summary = run(
        daily_dir=args.daily_dir,
        simulation_requirement=args.simulation_context,
        pipeline_data_dir=args.pipeline_data_dir,
        dry_run=args.dry_run,
        max_rounds=args.max_rounds,
    )

    import json
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
