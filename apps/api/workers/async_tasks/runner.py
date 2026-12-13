"""Background async tasks triggered by business APIs via PostgreSQL outbox."""

import asyncio
from collections.abc import Awaitable, Callable
import inspect
import logging
from typing import Any
from uuid import UUID

from fastapi import BackgroundTasks

from apps.api.core.errors import CedarError
from apps.api.core.settings import get_settings
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.session import get_session_factory
from apps.api.services.jobs.lifecycle import (
    claim_job,
    complete_job,
    fail_or_retry_job,
    mark_job_outbox_dispatched_locally,
)
from apps.api.workers.broker import broker, load_all_job_tasks

logger = logging.getLogger("cedar.jobs.async")

AsyncJobHandler = Callable[[UUID, dict[str, Any]], Any | Awaitable[Any]]
_HANDLERS: dict[str, AsyncJobHandler] = {}


def register_async_handler(task_name: str, handler: AsyncJobHandler) -> None:
    """Register a domain execution handler for a background async job task_name."""
    _HANDLERS[task_name] = handler


def unregister_async_handler(task_name: str) -> None:
    _HANDLERS.pop(task_name, None)


def _extract_completion(result: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(result, dict):
        return None, None
    msg = result.get("completion_message")
    summary = {k: v for k, v in result.items() if k != "completion_message"}
    return (summary or None), (str(msg) if msg is not None else None)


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
                result = await result
        except CedarError as exc:
            logger.warning(
                "Async job failed with domain error job_id=%s task=%s code=%s msg=%s",
                job_id,
                claimed.task_name,
                exc.code,
                exc.message,
            )
            fail_or_retry_job(
                session,
                parsed_id,
                expected_attempt=claimed.attempt_count,
                error_code=exc.code,
                error_summary=exc.message,
                error_details={"details": exc.details} if exc.details else None,
                retryable=False,
            )
            return "failed"
        except Exception as exc:  # noqa: BLE001
            logger.exception("Async job failed job_id=%s task=%s", job_id, claimed.task_name)
            fail_or_retry_job(
                session,
                parsed_id,
                expected_attempt=claimed.attempt_count,
                error_code="jobs.execution_error",
                error_summary=str(exc) or exc.__class__.__name__,
                error_details={"exception_type": exc.__class__.__name__},
                retryable=True,
            )
            return "retrying"

        result_summary, completion_message = _extract_completion(result)
        complete_job(
            session,
            parsed_id,
            expected_attempt=claimed.attempt_count,
            result_summary=result_summary,
            completion_message=completion_message,
        )
        return "succeeded"
    finally:
        session.close()


def run_background_job_locally(job_id: UUID) -> str:
    """Execute a queued background job in-process when no external RabbitMQ broker is configured."""
    load_all_job_tasks()
    session = get_session_factory()()
    try:
        mark_job_outbox_dispatched_locally(session, job_id, message_id="local-bg")
    finally:
        session.close()
    return asyncio.run(execute_background_job(str(job_id), message_id="local-bg"))


def schedule_job_execution(background_tasks: BackgroundTasks | None, job_id: UUID) -> None:
    """If no external broker is configured, schedule local background execution after HTTP response."""
    if background_tasks is None:
        return
    if not get_settings().broker.url:
        background_tasks.add_task(run_background_job_locally, job_id)
