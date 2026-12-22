"""End-to-end tests for asynchronous project exports (download + migrate), export task lists, and unified async job timeline."""

from collections.abc import Generator
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_async_exports_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "storage"))
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE project_export_tasks, background_job_events, export_records, "
                "version_members, dataset_versions, dataset_members, datasets, "
                "dataset_folder_members, dataset_folders, graph_revisions, active_time_intervals, "
                "work_item_skips, workflow_idempotency, step_reservations, accepted_items, "
                "step_attempts, annotation_revisions, work_items, source_items, batch_steps, "
                "draft_versions, draft_heads, project_group_roles, project_member_roles, "
                "workspace_group_members, workspace_groups, outbox_events, background_jobs, "
                "batches, projects, template_versions, templates, access_audit_logs, sessions, "
                "workspace_module_grants, workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()
    clear_settings_cache()


def _login(client: TestClient, username: str, password: str) -> tuple[dict[str, str], str]:
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def _seed_project_with_items(client: TestClient) -> dict[str, Any]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    headers, token = _login(client, "admin", "AdminPass123!")
    ws = client.post("/api/admin/workspaces", json={"slug": "export-ws", "name": "Export WS"}, headers=headers).json()
    ws_id = ws["id"]
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=headers,
    )

    tpl = client.post(
        f"/api/workspaces/{ws_id}/templates",
        json={
            "name": "Text Classification",
            "description": "Simple audio + text template",
            "input_schema": {
                "type": "object",
                "required": ["text"],
                "properties": {
                    "text": {"type": "string"},
                    "audio": {"type": "object"},
                },
            },
            "annotation_schema": {"type": "object", "required": ["label"], "properties": {"label": {"type": "string"}}},
            "ui_schema": {
                "items": [
                    {"key": "in_text", "component": "text", "field": "input.text"},
                    {"key": "ann_label", "component": "text", "field": "annotation.label"},
                ]
            },
        },
        headers=headers,
    ).json()
    tpl_id = tpl["id"]
    ver_id = tpl["versions"][0]["id"]
    client.post(f"/api/workspaces/{ws_id}/templates/{tpl_id}/versions/{ver_id}/publish", headers=headers)

    proj = client.post(
        f"/api/workspaces/{ws_id}/projects",
        json={"name": "Support Tickets", "description": "Async export test"},
        headers=headers,
    ).json()
    proj_id = proj["id"]
    for role in ("annotator", "reviewer"):
        client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members",
            json={"user_id": str(admin.id), "role": role},
            headers=headers,
        )

    batch = client.post(
        f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
        json={"name": "Batch-A", "template_version_id": ver_id},
        headers=headers,
    ).json()
    batch_id = batch["id"]
    steps = client.post(
        f"/api/workspaces/{ws_id}/batches/{batch_id}/steps",
        json={
            "steps": [
                {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                {"name": "Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
            ]
        },
        headers=headers,
    ).json()

    # Upload a real audio attachment to workspace storage
    audio_bytes = b"RIFF-fake-wav-ticket-001-audio-bytes"
    up_res = client.put(
        f"/api/workspaces/{ws_id}/storage/objects/raw/ticket-001.wav",
        content=audio_bytes,
        headers={**headers, "Content-Type": "audio/wav"},
    )
    assert up_res.status_code == 200, up_res.text
    audio_meta = up_res.json()

    client.post(
        f"/api/workspaces/{ws_id}/batches/{batch_id}/samples",
        json={
            "samples": [
                {
                    "stable_sample_key": "ticket-001",
                    "input_payload": {
                        "text": "Reset password",
                        "audio": {
                            "storage_key": audio_meta["storage_key"],
                            "sha256": audio_meta["sha256"],
                            "filename": "ticket-001.wav",
                            "mime_type": "audio/wav",
                        },
                    },
                },
                {"stable_sample_key": "ticket-002", "input_payload": {"text": "Billing refund"}},
            ]
        },
        headers=headers,
    )

    # Complete & accept ticket-001; leave ticket-002 in ready state
    claim_a = client.post(
        f"/api/workspaces/{ws_id}/batches/{batch_id}/claims/next",
        json={"step_id": steps[0]["id"], "idempotency_key": "ca-1"},
        headers=headers,
    ).json()["attempts"][0]
    client.post(
        f"/api/workspaces/{ws_id}/attempts/{claim_a['id']}/submit",
        json={"payload": {"label": "account"}, "lease_generation": claim_a["lease_generation"], "idempotency_key": "sa-1"},
        headers=headers,
    )
    claim_r = client.post(
        f"/api/workspaces/{ws_id}/batches/{batch_id}/claims/next",
        json={"step_id": steps[1]["id"], "idempotency_key": "cr-1"},
        headers=headers,
    ).json()["attempts"][0]
    client.post(
        f"/api/workspaces/{ws_id}/attempts/{claim_r['id']}/review",
        json={"approved": True, "lease_generation": claim_r["lease_generation"], "idempotency_key": "sr-1"},
        headers=headers,
    )

    folder = client.post(
        f"/api/workspaces/{ws_id}/dataset-folders",
        json={"name": "Support Corpus"},
        headers=headers,
    ).json()
    ds = client.post(
        f"/api/workspaces/{ws_id}/datasets",
        json={"folder_id": folder["id"], "template_id": tpl_id, "name": "Support Clean"},
        headers=headers,
    ).json()

    return {
        "ws_id": ws_id,
        "proj_id": proj_id,
        "batch_id": batch_id,
        "dataset_id": ds["id"],
        "headers": headers,
        "token": token,
    }


def test_async_project_export_download_migrate_failure_and_unified_timeline() -> None:
    with TestClient(create_app()) as client:
        env = _seed_project_with_items(client)
        ws_id = env["ws_id"]
        proj_id = env["proj_id"]
        batch_id = env["batch_id"]
        dataset_id = env["dataset_id"]
        headers = env["headers"]
        token = env["token"]

        # 1a. Async Project Export (Download JSONL ZIP WITH attachments=True by default)
        dl_create = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/export",
            json={
                "mode": "download",
                "batch_id": batch_id,
                "status": "accepted",
                "format": "jsonl",
                "include_attachments": True,
            },
            headers=headers,
        )
        assert dl_create.status_code == 201, dl_create.text
        dl_queued = dl_create.json()
        assert dl_queued["mode"] == "download"
        assert dl_queued["status"] == "pending"
        assert dl_queued["include_attachments"] is True
        assert dl_queued["filename"].endswith(".zip")
        assert dl_queued["created_by_username"] == "admin"
        assert dl_queued["created_at"]
        assert dl_queued["job_id"] is not None

        # After background execution completes, GET /projects/{id}/exports returns ready ZIP task with download_url
        tasks_res = client.get(f"/api/workspaces/{ws_id}/projects/{proj_id}/exports", headers=headers)
        assert tasks_res.status_code == 200, tasks_res.text
        tasks = tasks_res.json()
        assert len(tasks) == 1
        dl_task = tasks[0]
        assert dl_task["status"] == "ready"
        assert dl_task["row_count"] == 1
        assert dl_task["attachment_count"] == 1
        assert dl_task["progress_percent"] == 100
        assert dl_task["created_by_username"] == "admin"
        assert dl_task["download_url"]

        # Download ZIP via attachment URL and verify JSONL + audio .wav attachment inside ZIP
        file_res = client.get(f"{dl_task['download_url']}&download=true")
        assert file_res.status_code == 200
        assert file_res.headers["content-type"] == "application/zip"
        assert "attachment; filename=" in file_res.headers.get("content-disposition", "")
        assert ".zip" in file_res.headers.get("content-disposition", "")
        assert hashlib.sha256(file_res.content).hexdigest() == dl_task["artifact_digest"]

        with zipfile.ZipFile(io.BytesIO(file_res.content)) as zf:
            names = set(zf.namelist())
            assert "support-tickets-accepted.jsonl" in names
            assert "attachments/ticket-001.wav" in names
            assert zf.read("attachments/ticket-001.wav") == b"RIFF-fake-wav-ticket-001-audio-bytes"
            jsonl_lines = [json.loads(line) for line in zf.read("support-tickets-accepted.jsonl").decode("utf-8").splitlines() if line.strip()]
            assert len(jsonl_lines) == 1
            assert jsonl_lines[0]["stable_sample_key"] == "ticket-001"
            assert jsonl_lines[0]["annotation"] == {"label": "account"}
            assert jsonl_lines[0]["input"]["audio"]["archive_path"] == "attachments/ticket-001.wav"

        # 1b. Async Project Export (Download CSV ZIP WITHOUT attachments)
        no_att_create = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/export",
            json={
                "mode": "download",
                "batch_id": batch_id,
                "status": "accepted",
                "format": "csv",
                "include_attachments": False,
            },
            headers=headers,
        )
        assert no_att_create.status_code == 201, no_att_create.text
        no_att_task = client.get(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/exports/{no_att_create.json()['id']}",
            headers=headers,
        ).json()
        assert no_att_task["status"] == "ready"
        assert no_att_task["include_attachments"] is False
        assert no_att_task["attachment_count"] == 0
        no_att_dl = client.get(f"{no_att_task['download_url']}&download=true")
        assert no_att_dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(no_att_dl.content)) as zf:
            assert zf.namelist() == ["support-tickets-accepted.csv"]
            parsed = list(csv.DictReader(io.StringIO(zf.read("support-tickets-accepted.csv").decode("utf-8"))))
            assert len(parsed) == 1
            assert parsed[0]["stable_sample_key"] == "ticket-001"
            assert json.loads(parsed[0]["annotation_json"]) == {"label": "account"}

        # 2. Async Project Export (Migrate to Dataset) -> migrates accepted item into dataset asynchronously
        mig_create = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/export",
            json={
                "mode": "migrate",
                "batch_id": batch_id,
                "status": "accepted",
                "target_dataset_id": dataset_id,
            },
            headers=headers,
        )
        assert mig_create.status_code == 201, mig_create.text
        mig_queued = mig_create.json()
        assert mig_queued["mode"] == "migrate"
        assert mig_queued["status"] == "pending"
        assert mig_queued["target_dataset_name"] == "Support Clean"

        mig_detail = client.get(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/exports/{mig_queued['id']}",
            headers=headers,
        ).json()
        assert mig_detail["status"] == "ready"
        assert mig_detail["row_count"] == 1

        ds_after = client.get(f"/api/workspaces/{ws_id}/datasets/{dataset_id}", headers=headers).json()
        assert ds_after["member_count"] == 1

        # 3. Async Project Migrate failure case (search matches 0 accepted items) -> records error log in unified timeline!
        fail_create = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/export",
            json={
                "mode": "migrate",
                "status": "accepted",
                "search": "nonexistent-sample-key",
                "target_dataset_id": dataset_id,
            },
            headers=headers,
        )
        assert fail_create.status_code == 201, fail_create.text
        fail_queued = fail_create.json()

        fail_detail = client.get(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/exports/{fail_queued['id']}",
            headers=headers,
        ).json()
        assert fail_detail["status"] == "failed"
        assert fail_detail["error_message"]

        # Verify unified job detail has chronological timeline with error log event
        fail_job = client.get(f"/api/workspaces/{ws_id}/jobs/{fail_queued['job_id']}", headers=headers).json()
        assert fail_job["status"] == "failed"
        assert fail_job["actor_username"] == "admin"
        assert fail_job["last_error_code"] == "datasets.not_accepted"
        assert any(ev["level"] == "error" and ev["stage"] == "failed" for ev in fail_job["events"])

        # Verify succeeded download job timeline has queued -> started -> filtering -> serializing -> uploading -> completed
        dl_job = client.get(f"/api/workspaces/{ws_id}/jobs/{dl_queued['job_id']}", headers=headers).json()
        assert dl_job["status"] == "succeeded"
        assert dl_job["progress_percent"] == 100
        stages = [ev["stage"] for ev in dl_job["events"]]
        assert "queued" in stages
        assert "started" in stages
        assert "completed" in stages
        assert dl_job["result_summary"]["row_count"] == 1
        assert dl_job["result_summary"]["download_url"]

        # 4. Verify real-time WebSocket /api/workspaces/{ws_id}/jobs/ws streams unified jobs snapshot
        with client.websocket_connect(
            f"/api/workspaces/{ws_id}/jobs/ws",
            headers={"Authorization": f"Bearer {token}"},
        ) as ws:
            msg = ws.receive_json()
            assert msg["type"] == "jobs_snapshot"
            job_ids = {j["id"] for j in msg["jobs"]}
            assert dl_queued["job_id"] in job_ids
            assert mig_queued["job_id"] in job_ids
            assert fail_queued["job_id"] in job_ids
            # Each job includes its timeline events
            assert all(len(j["events"]) >= 2 for j in msg["jobs"])
