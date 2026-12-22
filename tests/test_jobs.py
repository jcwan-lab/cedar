from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.errors import JobError
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.enums.jobs import BackgroundJobStatus
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.api.services.jobs import (
    claim_job,
    complete_job,
    enqueue_job,
    fail_or_retry_job,
    fetch_due_outbox_events,
    mark_outbox_dispatched,
    reconcile_expired_leases,
    workspace_scope_key,
)
from apps.api.workers import (
    broker,
    dispatch_pending_outbox_task,
    load_all_job_tasks,
    register_async_handler,
    unregister_async_handler,
)

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_jobs_test_db(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE outbox_events, background_jobs, batches, projects, "
                "template_versions, templates, access_audit_logs, sessions, "
                "workspace_module_grants, workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()


def test_job_idempotency_late_dispatch_ack_and_stale_attempt_guard() -> None:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        t0 = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        scope = "workspace:00000000-0000-4000-8000-0000000000aa"

        # 1. Idempotent enqueue
        job1, created1 = enqueue_job(
            session,
            scope_key=scope,
            task_name="cedar.eval.submit",
            idempotency_key="attempt-1",
            subject_type="evaluation_attempt",
            subject_id="attempt-1",
            max_attempts=2,
            available_at=t0,
        )
        job2, created2 = enqueue_job(
            session,
            scope_key=scope,
            task_name="cedar.eval.submit",
            idempotency_key="attempt-1",
            subject_type="evaluation_attempt",
            subject_id="attempt-1",
            max_attempts=2,
            available_at=t0,
        )
        assert created1 is True
        assert created2 is False
        assert job1.id == job2.id
        assert job1.status == BackgroundJobStatus.AWAITING_DISPATCH

        # 2. Worker claims directly from awaiting_dispatch before outbox ack arrives
        due = fetch_due_outbox_events(session, now=t0)
        assert len(due) == 1
        claimed = claim_job(session, job1.id, message_id="msg-1", lease_seconds=60, now=t0)
        assert claimed is not None
        assert claimed.status == BackgroundJobStatus.RUNNING
        assert claimed.attempt_count == 1

        # Duplicate consumer cannot claim an already running job
        assert claim_job(session, job1.id, message_id="msg-dup", now=t0) is None

        # Late outbox dispatch ack MUST NOT downgrade running -> queued
        after_ack = mark_outbox_dispatched(session, due[0].id, "msg-1", now=t0 + timedelta(seconds=1))
        assert after_ack.status == BackgroundJobStatus.RUNNING

        # 3. Retryable failure -> retry_wait + new pending outbox event
        retried = fail_or_retry_job(
            session,
            job1.id,
            expected_attempt=1,
            error_code="argo.timeout",
            error_summary="Transient cluster timeout",
            retryable=True,
            retry_delay_seconds=30,
            now=t0 + timedelta(seconds=5),
        )
        assert retried.status == BackgroundJobStatus.RETRY_WAIT
        assert retried.next_retry_at == t0 + timedelta(seconds=35)

        # Cannot claim before next_retry_at
        assert claim_job(session, job1.id, now=t0 + timedelta(seconds=10)) is None

        # Claim attempt 2 after retry window
        claimed2 = claim_job(session, job1.id, message_id="msg-2", lease_seconds=60, now=t0 + timedelta(seconds=40))
        assert claimed2 is not None
        assert claimed2.attempt_count == 2

        # Stale worker from attempt 1 cannot overwrite attempt 2
        with pytest.raises(JobError) as exc_info:
            complete_job(session, job1.id, expected_attempt=1, now=t0 + timedelta(seconds=45))
        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "jobs.stale_attempt"

        # Valid attempt 2 completes job
        done = complete_job(session, job1.id, expected_attempt=2, now=t0 + timedelta(seconds=50))
        assert done.status == BackgroundJobStatus.SUCCEEDED
        assert done.finished_at is not None
    finally:
        session.close()


def test_lease_expiry_reconciliation_and_workspace_scoped_api() -> None:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    with TestClient(create_app()) as client:
        token = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        ws1 = client.post("/api/admin/workspaces", json={"slug": "ws1", "name": "WS 1"}, headers=headers).json()
        ws2 = client.post("/api/admin/workspaces", json={"slug": "ws2", "name": "WS 2"}, headers=headers).json()
        client.put(
            f"/api/workspaces/{ws1['id']}/members",
            json={"user_id": str(admin.id), "is_workspace_admin": True},
            headers=headers,
        )

        # Enqueue and simulate worker crash (expired lease)
        t0 = datetime(2026, 12, 10, 13, 0, 0, tzinfo=timezone.utc)
        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            job, _ = enqueue_job(
                session,
                scope_key=workspace_scope_key(UUID(ws1["id"])),
                task_name="cedar.export.build",
                idempotency_key="export-42",
                subject_type="export_record",
                subject_id="export-42",
                max_attempts=1,
                available_at=t0,
            )
            claimed = claim_job(session, job.id, lease_seconds=30, now=t0)
            assert claimed is not None
            recovered = reconcile_expired_leases(session, now=t0 + timedelta(seconds=60))
            assert len(recovered) == 1
            assert recovered[0].status == BackgroundJobStatus.FAILED
            assert recovered[0].last_error_code == "jobs.lease_expired"
        finally:
            session.close()

        # Member can query ws1 jobs, non-member gets 404 on ws2
        listed = client.get(
            f"/api/workspaces/{ws1['id']}/jobs",
            params={"subject_type": "export_record", "subject_id": "export-42"},
            headers=headers,
        )
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert listed.json()[0]["status"] == "failed"

        detail = client.get(f"/api/workspaces/{ws1['id']}/jobs/{job.id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["last_error_code"] == "jobs.lease_expired"

        cross_ws = client.get(f"/api/workspaces/{ws2['id']}/jobs", headers=headers)
        assert cross_ws.status_code == 404


def test_taskiq_async_and_scheduled_tasks_dispatch_and_execute_end_to_end() -> None:
    import asyncio

    load_all_job_tasks()
    registered_tasks = broker.get_all_tasks()
    assert "cedar.jobs.execute" in registered_tasks
    assert "cedar.health.probe" in registered_tasks
    assert "cedar.scheduler.dispatch_outbox" in registered_tasks
    assert "cedar.scheduler.reconcile_leases" in registered_tasks

    executed: list[tuple[UUID, dict[str, object]]] = []

    async def sample_handler(job_id: UUID, payload: dict[str, object]) -> None:
        executed.append((job_id, payload))

    register_async_handler("cedar.test.echo", sample_handler)
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        job, created = enqueue_job(
            session,
            scope_key="workspace:00000000-0000-4000-8000-0000000000bb",
            task_name="cedar.test.echo",
            idempotency_key="echo-1",
            subject_type="demo",
            subject_id="demo-1",
            payload={"hello": "world"},
        )
        assert created is True

        dispatched = asyncio.run(dispatch_pending_outbox_task())
        assert dispatched == 1

        session.expire_all()
        from apps.api.db.models.jobs import BackgroundJob

        refreshed = session.get(BackgroundJob, job.id)
        assert refreshed is not None
        assert refreshed.status == BackgroundJobStatus.SUCCEEDED.value
        assert refreshed.attempt_count == 1
        assert executed == [(job.id, {"hello": "world"})]
    finally:
        unregister_async_handler("cedar.test.echo")
        session.close()
