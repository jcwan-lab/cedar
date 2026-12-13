"""Taskiq async job handler for Argo evaluation submission (E1, E3, A3)."""

from typing import Any
from uuid import UUID

from apps.api.db.session import get_session_factory
from apps.api.services.evaluation import EVAL_SUBMIT_TASK, submit_evaluation_attempt
from apps.api.services.jobs import report_job_progress
from apps.api.workers.async_tasks.runner import register_async_handler


def _handle_evaluation_submit(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    attempt_id = UUID(str(payload["attempt_id"]))
    session = get_session_factory()()
    try:
        report_job_progress(
            session,
            job_id,
            progress_percent=25,
            stage="submitting",
            message=f"Submitting evaluation attempt {str(attempt_id)[:8]} to Argo Workflows...",
        )
        attempt = submit_evaluation_attempt(session, attempt_id)
        return {
            "attempt_id": str(attempt_id),
            "run_id": str(payload.get("run_id", "")),
            "status": attempt.status if attempt is not None else "unknown",
            "completion_message": f"Evaluation attempt {str(attempt_id)[:8]} submitted to Argo",
        }
    finally:
        session.close()


register_async_handler(EVAL_SUBMIT_TASK, _handle_evaluation_submit)
