"""Background async tasks triggered by business APIs via PostgreSQL outbox."""

from collections.abc import Awaitable, Callable
import inspect
import logging
from typing import Any
from uuid import UUID

from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.session import get_session_factory
from apps.api.workers.broker import broker
from apps.api.services.jobs.lifecycle import claim_job, complete_job, fail_or_retry_job

logger = logging.getLogger("cedar.jobs.async")

AsyncJobHandler = Callable[[UUID, dict[str, Any]], Any | Awaitable[Any]]
_HANDLERS: dict[str, AsyncJobHandler] = {}


def register_async_handler(task_name: str, handler: AsyncJobHandler) -> None:
    """Register a domain execution handler for a background async job task_name."""
    _HANDLERS[task_name] = handler


def unregister_async_handler(task_name: str) -> None:
    _HANDLERS.pop(task_name, None)


@broker.task(task_name="cedar.jobs.execute")
async def execute_background_job(job_id: str, message_id: str | None = None) -> str:
    """Taskiq entrypoint for background async jobs backed by background_jobs."""
    parsed_id = UUID(job_id)
    session = get_session_factory()()
    try:
        claimed = claim_job(session, parsed_id, message_id=message_id)
        if claimed is None:
            logger.info("Skipping non-claimable job_id=%s", job_id)
            return "skipped"

        row = session.get(BackgroundJob, parsed_id)
        payload = dict(row.payload) if row is not None else {}
        handler = _HANDLERS.get(claimed.task_name)
        if handler is None:
            fail_or_retry_job(
                session,
                parsed_id,
                expected_attempt=claimed.attempt_count,
                error_code="jobs.handler_not_registered",
                error_summary=f"No handler registered for task '{claimed.task_name}'",
                retryable=False,
            )
            return "failed"

        try:
            result = handler(parsed_id, payload)
            if inspect.isawaitable(result):
                await result
        except Exception as exc:  # noqa: BLE001
            logger.exception("Async job failed job_id=%s task=%s", job_id, claimed.task_name)
            fail_or_retry_job(
                session,
                parsed_id,
                expected_attempt=claimed.attempt_count,
                error_code="jobs.execution_error",
                error_summary=str(exc) or exc.__class__.__name__,
                retryable=True,
            )
            return "retrying"

        complete_job(session, parsed_id, expected_attempt=claimed.attempt_count)
        return "succeeded"
    finally:
        session.close()
