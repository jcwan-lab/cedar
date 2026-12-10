"""Scheduled Taskiq task that reconciles active Argo evaluation workflows."""

import logging

from apps.api.db.session import get_session_factory
from apps.api.services.evaluation import reconcile_active_evaluations
from apps.api.workers.broker import broker

logger = logging.getLogger("cedar.jobs.scheduled")


@broker.task(
    task_name="cedar.scheduler.reconcile_evaluations",
    schedule=[{"cron": "* * * * *"}],
)
async def reconcile_evaluations_task(limit: int = 50) -> int:
    """Poll active Argo evaluation attempts and archive validated outputs."""
    session = get_session_factory()()
    try:
        count = reconcile_active_evaluations(session, limit=limit)
        if count:
            logger.info("Reconciled %d active evaluation attempt(s)", count)
        return count
    finally:
        session.close()
