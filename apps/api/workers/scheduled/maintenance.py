"""Scheduled maintenance tasks: outbox dispatch and expired lease reconciliation."""

import logging

from apps.api.db.session import get_session_factory
from apps.api.services.jobs.lifecycle import (
    fetch_due_outbox_events,
    mark_outbox_dispatched,
    reconcile_expired_leases,
)
from apps.api.workers.async_tasks.runner import execute_background_job
from apps.api.workers.broker import broker

logger = logging.getLogger("cedar.jobs.scheduled")


@broker.task(
    task_name="cedar.scheduler.dispatch_outbox",
    schedule=[{"cron": "* * * * *"}],
)
async def dispatch_pending_outbox_task(limit: int = 50) -> int:
    """Publish due PostgreSQL outbox events to Taskiq async tasks and advance job status."""
    session = get_session_factory()()
    dispatched = 0
    try:
        events = fetch_due_outbox_events(session, limit=limit)
        for event in events:
            handle = await execute_background_job.kiq(job_id=str(event.job_id))
            message_id = str(getattr(handle, "task_id", event.id))
            mark_outbox_dispatched(session, event.id, message_id)
            dispatched += 1
        return dispatched
    finally:
        session.close()


@broker.task(
    task_name="cedar.scheduler.reconcile_leases",
    schedule=[{"cron": "* * * * *"}],
)
async def reconcile_expired_leases_task() -> int:
    """Recover running jobs whose worker lease has expired."""
    session = get_session_factory()()
    try:
        recovered = reconcile_expired_leases(session)
        if recovered:
            logger.warning("Reconciled %d expired background job lease(s)", len(recovered))
        return len(recovered)
    finally:
        session.close()
