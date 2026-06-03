"""Simulation runner step — prepare and launch the daily OASIS simulation.

Wraps SimulationManager.prepare_simulation() + SimulationRunner.start_simulation()
in a single pipeline-friendly call. Returns the simulation_id so downstream
steps can locate the output files.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from pipeline.config import Config
from pipeline.core.state_manager import StateManager

from app.services.simulation_manager import SimulationManager
from app.services.simulation_runner import SimulationRunner, RunnerStatus

logger = logging.getLogger("pipeline.sim_runner")

_POLL_INTERVAL = 30  # seconds between status checks


def prepare_and_run(
    state: StateManager,
    simulation_requirement: str,
    data_dir: Path,
    *,
    max_rounds: int | None = None,
    dry_run: bool = False,
) -> str:
    """Prepare a fresh simulation and start it. Returns simulation_id.

    Args:
        state: pipeline state (must have graph_id set)
        simulation_requirement: textual description of what the sim explores
        data_dir: pipeline data directory (for reading pre_run_profiles)
        max_rounds: cap on simulation rounds (None = use config default)
        dry_run: if True, prepare only — do not start the actual sim
    """
    graph_id = state.graph_id
    if not graph_id:
        raise ValueError("pipeline state has no graph_id — run tier1_bootstrap first")

    manager = SimulationManager()

    # Create simulation record
    sim_state = manager.create_simulation(
        project_id="pipeline",
        graph_id=graph_id,
    )
    simulation_id = sim_state.simulation_id
    logger.info("Created simulation: %s", simulation_id)

    # Read document text context from seed event (used by profile LLM)
    seed_path = data_dir / "seed_event.json"
    document_text = ""
    if seed_path.exists():
        import json
        seed = json.loads(seed_path.read_text(encoding="utf-8"))
        document_text = (
            f"Today's event: {seed.get('headline', '')}\n"
            f"Market impact: {seed.get('market_impact', '')}\n"
            f"Keywords: {', '.join(seed.get('keywords', []))}"
        )

    # Prepare: generate profiles + simulation_config.json
    logger.info("Preparing simulation (profile generation + config) …")
    manager.prepare_simulation(
        simulation_id=simulation_id,
        simulation_requirement=simulation_requirement,
        document_text=document_text,
        defined_entity_types=state.entity_types or None,
        use_llm_for_profiles=True,
        parallel_profile_count=5,
    )
    logger.info("Preparation complete for %s", simulation_id)

    # Record in state
    state.set("current_simulation_id", simulation_id)
    state.save()

    if dry_run:
        logger.info("dry_run=True — skipping actual simulation start")
        return simulation_id

    # Start simulation
    logger.info("Starting simulation %s …", simulation_id)
    SimulationRunner.start_simulation(
        simulation_id=simulation_id,
        platform="parallel",
        max_rounds=max_rounds or Config.SIM_MAX_ROUNDS,
        enable_graph_memory_update=True,
        graph_id=graph_id,
    )
    logger.info("Simulation %s launched.", simulation_id)
    return simulation_id


def wait_for_completion(simulation_id: str, timeout_hours: float = 6.0) -> bool:
    """Block until simulation finishes or timeout. Returns True if completed."""
    deadline = time.time() + timeout_hours * 3600
    while time.time() < deadline:
        run_state = SimulationRunner.get_run_state(simulation_id)
        if run_state is None:
            logger.warning("No run state found for %s", simulation_id)
            time.sleep(_POLL_INTERVAL)
            continue

        status = run_state.runner_status
        if status in (RunnerStatus.COMPLETED, RunnerStatus.STOPPED):
            logger.info("Simulation %s finished with status: %s", simulation_id, status)
            return True
        if status == RunnerStatus.FAILED:
            logger.error("Simulation %s FAILED", simulation_id)
            return False

        logger.info("Simulation %s still running (status=%s) …", simulation_id, status)
        time.sleep(_POLL_INTERVAL)

    logger.warning("Simulation %s timed out after %.1f hours", simulation_id, timeout_hours)
    return False
