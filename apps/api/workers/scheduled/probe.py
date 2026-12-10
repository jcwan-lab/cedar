"""Scheduled delivery probe task."""

import logging

from apps.api.core.settings import get_settings
from apps.api.workers.broker import broker

logger = logging.getLogger("cedar.jobs.scheduled")


@broker.task(
    task_name="cedar.health.probe",
    schedule=[{"cron": "* * * * *"}] if get_settings().broker.scheduler_probe else [],
)
async def health_probe() -> None:
    """Confirm Taskiq scheduler -> broker -> worker delivery without writing business data."""
    logger.info("CEDAR scheduler probe received by worker")
