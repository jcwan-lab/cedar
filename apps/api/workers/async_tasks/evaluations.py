"""Taskiq async job handler for Argo evaluation submission (E1, E3, A3)."""

from typing import Any
from uuid import UUID

from apps.api.db.session import get_session_factory
from apps.api.services.evaluation import EVAL_SUBMIT_TASK, submit_evaluation_attempt
from apps.api.workers.async_tasks.runner import register_async_handler


def _handle_evaluation_submit(_job_id: UUID, payload: dict[str, Any]) -> None:
    attempt_id = UUID(str(payload["attempt_id"]))
    session = get_session_factory()()
    try:
        submit_evaluation_attempt(session, attempt_id)
    finally:
        session.close()


register_async_handler(EVAL_SUBMIT_TASK, _handle_evaluation_submit)
