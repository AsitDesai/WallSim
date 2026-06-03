"""Report builder — call ReportAgent in investment mode and write the daily report.

Produces a Markdown investment signal report at:
    <pipeline_data_dir>/reports/YYYY-MM-DD_report.md

The report uses the MiroFish ReportAgent (investment mode, Step 11) to
synthesise simulation opinion data into SHORT-TERM and LONG-TERM signals.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

from pipeline.config import Config
from pipeline.core.state_manager import StateManager

from app.services.report_agent import ReportAgent

logger = logging.getLogger("pipeline.report_builder")


def build(
    simulation_id: str,
    state: StateManager,
    data_dir: Path,
    seed: dict,
) -> Path:
    """Generate and write the investment signal report. Returns the report path."""
    graph_id = state.graph_id
    if not graph_id:
        raise ValueError("state has no graph_id")

    today = date.today().isoformat()
    reports_dir = data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    out_path = reports_dir / f"{today}_report.md"

    simulation_requirement = (
        f"Investment signal analysis — {seed.get('headline', 'Daily market update')}\n"
        f"Sentiment: {seed.get('sentiment', 'neutral')}\n"
        f"Key entities: {', '.join(seed.get('entities', [])[:5])}\n"
        f"Market impact: {seed.get('market_impact', '')}"
    )

    logger.info("Building investment report for simulation %s …", simulation_id)
    try:
        agent = ReportAgent(
            simulation_id=simulation_id,
            graph_id=graph_id,
            simulation_requirement=simulation_requirement,
            mode="investment",
        )
        report_obj = agent.generate_report()
        report_text = report_obj.markdown_content or _fallback_report(seed, simulation_id)
    except Exception:
        logger.exception("ReportAgent failed — writing minimal fallback report")
        report_text = _fallback_report(seed, simulation_id)

    # Write report
    out_path.write_text(report_text, encoding="utf-8")
    logger.info("Report written to %s", out_path)

    # Update state
    state.set("last_report_path", str(out_path))
    state.save()
    return out_path


def _fallback_report(seed: dict, simulation_id: str) -> str:
    today = date.today().isoformat()
    return (
        f"# Daily Investment Signal Report — {today}\n\n"
        f"**Simulation:** {simulation_id}\n\n"
        f"## Today's Event\n{seed.get('headline', 'N/A')}\n\n"
        f"**Sentiment:** {seed.get('sentiment', 'neutral')}\n\n"
        f"## SHORT-TERM SIGNALS\n_Report generation failed — check pipeline logs._\n\n"
        f"## LONG-TERM SIGNALS\n_Report generation failed — check pipeline logs._\n"
    )
