"""Taskiq async job handlers for dataset training exports and project export/migration tasks."""

from typing import Any
from uuid import UUID

from apps.api.db.session import get_session_factory
from apps.api.services.datasets.exports import DATASET_EXPORT_TASK, execute_training_export_job
from apps.api.services.workflow.project_exports import (
    PROJECT_EXPORT_DOWNLOAD_TASK,
    PROJECT_EXPORT_MIGRATE_TASK,
    execute_project_export_download_job,
    execute_project_export_migrate_job,
)
from apps.api.workers.async_tasks.runner import register_async_handler


def _handle_dataset_export(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    session = get_session_factory()()
    try:
        return execute_training_export_job(session, job_id, payload)
    finally:
        session.close()


def _handle_project_export_download(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    session = get_session_factory()()
    try:
        return execute_project_export_download_job(session, job_id, payload)
    finally:
        session.close()


def _handle_project_export_migrate(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    session = get_session_factory()()
    try:
        return execute_project_export_migrate_job(session, job_id, payload)
    finally:
        session.close()


register_async_handler(DATASET_EXPORT_TASK, _handle_dataset_export)
register_async_handler(PROJECT_EXPORT_DOWNLOAD_TASK, _handle_project_export_download)
register_async_handler(PROJECT_EXPORT_MIGRATE_TASK, _handle_project_export_migrate)
