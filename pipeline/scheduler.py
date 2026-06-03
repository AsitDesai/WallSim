"""Pipeline scheduler — runs tier2_daily.py via APScheduler cron.

Usage:
    python -m pipeline.scheduler                    # default 2:00 AM daily
    python -m pipeline.scheduler --hour 3 --minute 30
    python -m pipeline.scheduler --test             # fire once in 1 minute (for testing)

The scheduler blocks until interrupted (Ctrl+C).
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from pipeline.config import Config
from pipeline.core.logger import get_pipeline_logger

logger = get_pipeline_logger("pipeline.scheduler", log_dir=Config.PIPELINE_DATA_DIR)


def _run_daily(
    daily_dir: Path | None,
    simulation_context: str,
    pipeline_data_dir: Path,
    max_rounds: int | None,
) -> None:
    """Callback invoked by APScheduler. Imports tier2_daily lazily to keep startup fast."""
    logger.info("Scheduler firing: starting Tier-2 daily pipeline …")
    try:
        from pipeline.tier2_daily import run
        summary = run(
            daily_dir=daily_dir,
            simulation_requirement=simulation_context,
            pipeline_data_dir=pipeline_data_dir,
            dry_run=False,
            max_rounds=max_rounds,
        )
        logger.info("Daily pipeline complete: %s", summary.get("elapsed_seconds", "?"))
    except Exception:
        logger.exception("Tier-2 daily pipeline FAILED")


def start(
    hour: int = Config.SCHEDULER_HOUR,
    minute: int = Config.SCHEDULER_MINUTE,
    daily_dir: Path | None = None,
    simulation_context: str = "Analyze social media reactions to identify investment signals",
    pipeline_data_dir: Path = Config.PIPELINE_DATA_DIR,
    max_rounds: int | None = None,
    test_mode: bool = False,
) -> None:
    """Configure and start the blocking scheduler."""
    scheduler = BlockingScheduler(timezone="UTC")

    if test_mode:
        # Fire once 60 seconds from now so the test can verify invocation quickly
        from datetime import datetime, timezone, timedelta
        fire_at = datetime.now(timezone.utc) + timedelta(seconds=60)
        trigger = CronTrigger(
            year=fire_at.year,
            month=fire_at.month,
            day=fire_at.day,
            hour=fire_at.hour,
            minute=fire_at.minute,
            second=fire_at.second,
        )
        logger.info("TEST MODE: firing at %s UTC (in ~60s)", fire_at.strftime("%H:%M:%S"))
    else:
        trigger = CronTrigger(hour=hour, minute=minute, timezone="UTC")
        logger.info("Scheduler armed: daily at %02d:%02d UTC", hour, minute)

    scheduler.add_job(
        _run_daily,
        trigger=trigger,
        kwargs={
            "daily_dir": daily_dir,
            "simulation_context": simulation_context,
            "pipeline_data_dir": pipeline_data_dir,
            "max_rounds": max_rounds,
        },
        id="tier2_daily",
        name="Tier-2 daily pipeline",
        misfire_grace_time=3600,
        coalesce=True,
    )

    logger.info("Press Ctrl+C to stop the scheduler.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline scheduler (APScheduler cron)")
    parser.add_argument("--hour", type=int, default=Config.SCHEDULER_HOUR)
    parser.add_argument("--minute", type=int, default=Config.SCHEDULER_MINUTE)
    parser.add_argument("--daily-dir", type=Path, default=None)
    parser.add_argument("--simulation-context",
                        default="Analyze social media reactions to identify investment signals")
    parser.add_argument("--pipeline-data-dir", type=Path, default=Config.PIPELINE_DATA_DIR)
    parser.add_argument("--max-rounds", type=int, default=None)
    parser.add_argument("--test", action="store_true",
                        help="Fire once in 60 seconds (for testing)")
    args = parser.parse_args()

    start(
        hour=args.hour,
        minute=args.minute,
        daily_dir=args.daily_dir,
        simulation_context=args.simulation_context,
        pipeline_data_dir=args.pipeline_data_dir,
        max_rounds=args.max_rounds,
        test_mode=args.test,
    )


if __name__ == "__main__":
    main()
