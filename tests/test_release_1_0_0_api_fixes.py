"""Comprehensive tests for CEDAR 1.0.0 Release API P0 + P1 fixes and capabilities."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4
import zipfile

try:
    import httpx
except ImportError:
    import httpx2 as httpx

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from apps.api.core.argo import HttpArgoClient, get_local_argo_simulator
from apps.api.core.errors import AccessError, CedarError, DatasetError
from apps.api.core.security import hash_token, login_rate_limiter
from apps.api.core.settings import clear_settings_cache, get_settings
from apps.api.core.storage import LocalFilesystemS3Storage, S3ObjectStorage, get_object_storage
from apps.api.db.models.access import AccessAuditLog, OneTimeAuthToken
from apps.api.db.models.datasets import DatasetFolderMember, ExportRecord
from apps.api.db.models.workflow import ProjectMemberRole, StepAttempt, StepReservation, WorkspaceGroupMember
from apps.api.db.session import get_engine, get_session_factory
from apps.api.enums.access import AuditAction, ModuleKey, OneTimeTokenPurpose
from apps.api.enums.datasets import ExportStatus
from apps.api.enums.workflow import StepAttemptStatus
from apps.api.main import app
from apps.api.schemas.workflow import (
    ProjectDetailsResponse as SchemaProjectDetailsResponse,
    ProjectMetricsResponse as SchemaProjectMetricsResponse,
    ProjectOverviewResponse as SchemaProjectOverviewResponse,
)
from apps.api.services.access import bootstrap_platform_admin
from apps.api.services.datasets.exports import execute_training_export_job
from apps.api.services.workflow.management import (
    ProjectDetailsResponse as ReexportedProjectDetailsResponse,
    ProjectMetricsResponse as ReexportedProjectMetricsResponse,
    ProjectOverviewResponse as ReexportedProjectOverviewResponse,
)
from apps.api.services.workflow.setup import _enrich_media_download_urls

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)

PINNED_IMG = "registry.example.com/cedar/runner@sha256:" + ("a" * 64)
PINNED_MODEL = "registry.example.com/cedar/model@sha256:" + ("b" * 64)

SIMPLE_WFT: dict[str, Any] = {
    "apiVersion": "argoproj.io/v1alpha1",
    "kind": "WorkflowTemplate",
    "metadata": {"name": "release-runner-v1"},
    "spec": {
        "entrypoint": "main",
        "arguments": {"parameters": [{"name": "run_manifest_uri"}, {"name": "output_prefix"}]},
        "templates": [
            {
                "name": "main",
                "dag": {
                    "tasks": [
                        {"name": "prepare", "template": "prepare"},
                        {"name": "predict", "template": "predict", "dependencies": ["prepare"]},
                        {"name": "score", "template": "score", "dependencies": ["predict"]},
                    ]
                },
            },
            {"name": "prepare", "container": {"image": PINNED_IMG, "command": ["python", "prepare.py"]}},
            {"name": "predict", "container": {"image": PINNED_IMG, "command": ["python", "predict.py"]}},
            {"name": "score", "container": {"image": PINNED_IMG, "command": ["python", "score.py"]}},
        ],
    },
}


# ---------------------------------------------------------------------------
# Offline unit tests (no database required)
# ---------------------------------------------------------------------------


def test_version_1_0_0_and_management_schema_reexports() -> None:
    clear_settings_cache()
    assert get_settings().server.version == "1.0.0"
    pyproject_text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.0"' in pyproject_text
    assert SchemaProjectOverviewResponse is ReexportedProjectOverviewResponse
    assert SchemaProjectDetailsResponse is ReexportedProjectDetailsResponse
    assert SchemaProjectMetricsResponse is ReexportedProjectMetricsResponse


def test_s3_object_storage_sigv4_and_factory_selection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    store: dict[str, tuple[bytes, dict[str, str]]] = {}
    seen_requests: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url), dict(request.headers)))
        auth_header = request.headers.get("authorization", "")
        assert auth_header.startswith("AWS4-HMAC-SHA256 Credential=ak-test/")
        assert "SignedHeaders=" in auth_header
        assert "Signature=" in auth_header
        assert request.headers.get("x-amz-date")
        assert request.headers.get("x-amz-content-sha256")

        path = request.url.path
        if request.method == "PUT":
            store[path] = (
                request.content,
                {
                    "content-type": request.headers.get("content-type", "application/octet-stream"),
                    "x-amz-meta-cedar-sha256": request.headers.get("x-amz-meta-cedar-sha256", ""),
                },
            )
            return httpx.Response(200, headers={"ETag": '"etag-1"'})
        if request.method == "HEAD":
            if path not in store:
                return httpx.Response(404)
            data, hdrs = store[path]
            return httpx.Response(
                200,
                headers={
                    "Content-Length": str(len(data)),
                    "Content-Type": hdrs["content-type"],
                    "x-amz-meta-cedar-sha256": hdrs["x-amz-meta-cedar-sha256"],
                },
            )
        if request.method == "GET":
            if path not in store:
                return httpx.Response(404)
            data, hdrs = store[path]
            return httpx.Response(
                200,
                content=data,
                headers={
                    "Content-Type": hdrs["content-type"],
                    "x-amz-meta-cedar-sha256": hdrs["x-amz-meta-cedar-sha256"],
                },
            )
        return httpx.Response(405)

    transport = httpx.MockTransport(handler)
    s3 = S3ObjectStorage(
        endpoint_url="http://minio.local:9000",
        bucket="cedar-prod",
        access_key_id="ak-test",
        secret_access_key="sk-secret",
        region="us-east-1",
        default_ttl=600,
        transport=transport,
    )

    key = "workspaces/ws-1/exports/exp 1/dataset.zip"
    meta = s3.put_object(key, b"hello-s3", content_type="application/zip")
    assert meta.bucket == "cedar-prod"
    assert meta.key == key
    assert meta.size == 8

    head = s3.head_object(key)
    assert head is not None
    assert head.sha256 == meta.sha256
    assert head.size == 8
    assert head.content_type == "application/zip"
    assert s3.head_object("workspaces/ws-1/missing.bin") is None

    raw, got_meta = s3.get_object(key)
    assert raw == b"hello-s3"
    assert got_meta.sha256 == meta.sha256
    with pytest.raises(CedarError) as not_found:
        s3.get_object("workspaces/ws-1/missing.bin")
    assert not_found.value.status_code == 404

    fixed_now = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
    presigned = s3.presign_download(key, ttl_seconds=300, now=fixed_now)
    assert presigned.expires_at == fixed_now + timedelta(seconds=300)
    parsed = urlsplit(presigned.url)
    assert parsed.scheme == "http"
    assert parsed.netloc == "minio.local:9000"
    assert parsed.path == "/cedar-prod/workspaces/ws-1/exports/exp%201/dataset.zip"
    qs = parse_qs(parsed.query)
    assert qs["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert qs["X-Amz-Credential"] == ["ak-test/20261213/us-east-1/s3/aws4_request"]
    assert qs["X-Amz-Date"] == ["20261213T120000Z"]
    assert qs["X-Amz-Expires"] == ["300"]
    assert qs["X-Amz-SignedHeaders"] == ["host"]
    assert len(qs["X-Amz-Signature"][0]) == 64

    # Factory switches based on get_settings().storage.is_configured
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "local"))
    monkeypatch.delenv("CEDAR_S3_ENDPOINT_URL", raising=False)
    clear_settings_cache()
    assert isinstance(get_object_storage(), LocalFilesystemS3Storage)

    monkeypatch.setenv("CEDAR_S3_ENDPOINT_URL", "http://minio.local:9000")
    monkeypatch.setenv("CEDAR_S3_BUCKET", "cedar-prod")
    monkeypatch.setenv("CEDAR_S3_ACCESS_KEY_ID", "ak-test")
    monkeypatch.setenv("CEDAR_S3_SECRET_ACCESS_KEY", "sk-secret")
    clear_settings_cache()
    try:
        assert isinstance(get_object_storage(), S3ObjectStorage)
    finally:
        clear_settings_cache()


def test_http_argo_client_parse_dependencies_upsert_logs_and_retry() -> None:
    templates_store: dict[tuple[str, str], dict[str, Any]] = {}
    retry_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer argo-tok"
        path = request.url.path

        if path == "/api/v1/workflows/evaluation/wf-dag-1" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "metadata": {"name": "wf-dag-1", "namespace": "evaluation", "uid": "uid-dag-1"},
                    "status": {
                        "phase": "Running",
                        "nodes": {
                            "wf-dag-1": {
                                "displayName": "wf-dag-1",
                                "type": "DAG",
                                "phase": "Running",
                                "children": ["wf-dag-1-prep"],
                            },
                            "wf-dag-1-prep": {
                                "displayName": "prepare",
                                "type": "Pod",
                                "phase": "Succeeded",
                                "children": ["wf-dag-1-pred"],
                            },
                            "wf-dag-1-pred": {
                                "displayName": "predict",
                                "type": "Pod",
                                "phase": "Running",
                                "children": ["wf-dag-1-score"],
                            },
                            "wf-dag-1-score": {
                                "displayName": "score",
                                "type": "Pod",
                                "phase": "Pending",
                                "children": [],
                            },
                        },
                    },
                },
            )

        if path == "/api/v1/workflow-templates/evaluation/release-runner-v1" and request.method == "GET":
            doc = templates_store.get(("evaluation", "release-runner-v1"))
            return httpx.Response(200, json=doc) if doc else httpx.Response(404)

        if path == "/api/v1/workflow-templates/evaluation" and request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            tpl = body["template"]
            tpl["metadata"]["resourceVersion"] = "rv-1"
            templates_store[("evaluation", tpl["metadata"]["name"])] = tpl
            return httpx.Response(200, json=tpl)

        if path == "/api/v1/workflow-templates/evaluation/release-runner-v1" and request.method == "PUT":
            body = json.loads(request.content.decode("utf-8"))
            tpl = body["template"]
            assert tpl["metadata"]["resourceVersion"] == "rv-1"
            tpl["metadata"]["resourceVersion"] = "rv-2"
            templates_store[("evaluation", tpl["metadata"]["name"])] = tpl
            return httpx.Response(200, json=tpl)

        if path == "/api/v1/workflows/evaluation/wf-dag-1/log" and request.method == "GET":
            assert request.url.params.get("podName") == "wf-dag-1-pred"
            assert request.url.params.get("logOptions.container") == "main"
            body = "\n".join(
                [
                    json.dumps({"result": {"content": "loading model weights", "podName": "wf-dag-1-pred"}}),
                    json.dumps({"result": {"content": "finished inference batch 1", "podName": "wf-dag-1-pred"}}),
                    "plain trailing log line",
                ]
            )
            return httpx.Response(200, text=body)

        if path == "/api/v1/workflows/evaluation/wf-dag-1/retry" and request.method == "PUT":
            body = json.loads(request.content.decode("utf-8"))
            retry_payloads.append(body)
            return httpx.Response(
                200,
                json={
                    "metadata": {"name": "wf-dag-1", "namespace": "evaluation", "uid": "uid-dag-1"},
                    "status": {
                        "phase": "Running",
                        "nodes": {
                            "wf-dag-1-pred": {
                                "displayName": "predict",
                                "type": "Pod",
                                "phase": "Running",
                                "dependencies": ["prepare"],
                            }
                        },
                    },
                },
            )

        return httpx.Response(404)

    argo = HttpArgoClient(
        "http://argo.local:2746",
        token="argo-tok",
        transport=httpx.MockTransport(handler),
    )

    # 1. _parse reverses `children` into upstream `dependencies` and skips structural DAG wrapper
    state = argo.get_workflow("evaluation", "wf-dag-1")
    assert state is not None
    by_node = {d["node"]: d for d in state.node_diagnostics}
    assert set(by_node.keys()) == {"prepare", "predict", "score"}
    assert by_node["prepare"]["dependencies"] == []
    assert by_node["predict"]["dependencies"] == ["prepare"]
    assert by_node["score"]["dependencies"] == ["predict"]

    # 2. upsert_workflow_template creates on 404, updates with resourceVersion on 200
    created = argo.upsert_workflow_template("evaluation", SIMPLE_WFT)
    assert created["metadata"]["resourceVersion"] == "rv-1"
    updated = argo.upsert_workflow_template("evaluation", SIMPLE_WFT)
    assert updated["metadata"]["resourceVersion"] == "rv-2"

    # 3. get_pod_logs parses Argo NDJSON + plain lines
    logs = argo.get_pod_logs("evaluation", "wf-dag-1", "wf-dag-1-pred", container="main")
    assert logs == ["loading model weights", "finished inference batch 1", "plain trailing log line"]

    # 4. retry_workflow sends proper retry payload & supports explicit `dependencies`
    retried = argo.retry_workflow(
        "evaluation",
        "wf-dag-1",
        restart_successful=True,
        node_field_selector="name=predict",
        parameters={"beam_size": 5},
    )
    assert retried is not None
    assert retried.phase == "Running"
    assert retried.node_diagnostics[0]["dependencies"] == ["prepare"]
    assert retry_payloads[0]["restartSuccessful"] is True
    assert retry_payloads[0]["nodeFieldSelector"] == "name=predict"
    assert retry_payloads[0]["parameters"] == ["beam_size=5"]


def test_enrich_media_download_urls_scopes_to_workspace_and_refreshes_stale_url(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.delenv("CEDAR_S3_ENDPOINT_URL", raising=False)
    clear_settings_cache()
    try:
        ws_a = uuid4()
        ws_b = uuid4()
        payload = {
            "own_audio": {
                "storage_key": f"workspaces/{ws_a}/audio/clip.wav",
                "download_url": "/api/storage/signed/stale?exp=1&sig=old",
            },
            "stolen_audio": {
                "storage_key": f"workspaces/{ws_b}/audio/secret.wav",
                "download_url": "/api/storage/signed/injected?exp=9999999999&sig=bad",
            },
            "traversal": {
                "storage_key": f"workspaces/{ws_a}/../{ws_b}/audio/secret.wav",
            },
        }
        enriched = _enrich_media_download_urls(payload, workspace_id=ws_a)
        assert isinstance(enriched, dict)
        assert enriched["own_audio"]["download_url"] != "/api/storage/signed/stale?exp=1&sig=old"
        assert f"workspaces/{ws_a}/audio/clip.wav" in enriched["own_audio"]["download_url"]
        assert "download_url" not in enriched["stolen_audio"]
        assert "download_url" not in enriched["traversal"]
    finally:
        clear_settings_cache()


# ---------------------------------------------------------------------------
# Full API + Postgres integration tests
# ---------------------------------------------------------------------------


@pytest.fixture()
def clean_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("CEDAR_ARGO_MODE", "local_sim")
    monkeypatch.delenv("CEDAR_S3_ENDPOINT_URL", raising=False)
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()
    get_local_argo_simulator().reset()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE evaluation_predictions, evaluation_metrics, evaluation_attempts, "
                "evaluation_runs, model_versions, models, runner_versions, runners, "
                "project_export_tasks, export_records, version_members, dataset_versions, dataset_members, datasets, "
                "dataset_folder_members, dataset_folders, graph_revisions, active_time_intervals, "
                "work_item_skips, workflow_idempotency, step_reservations, accepted_items, "
                "step_attempts, annotation_revisions, work_items, source_items, batch_steps, "
                "draft_versions, draft_heads, project_group_roles, project_member_roles, "
                "workspace_group_members, workspace_groups, outbox_events, background_job_events, "
                "background_jobs, batches, projects, template_versions, templates, "
                "one_time_auth_tokens, access_audit_logs, sessions, "
                "workspace_module_grants, workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    get_local_argo_simulator().reset()
    login_rate_limiter.clear_all()
    clear_settings_cache()


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _bootstrap_root() -> None:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        bootstrap_platform_admin(session, "root", "RootPass123!")
    finally:
        session.close()


def test_activate_user_and_one_time_invite_reset_tokens(clean_db: None) -> None:
    _bootstrap_root()
    with TestClient(app) as client:
        root_h = _login(client, "root", "RootPass123!")

        # P0-1a: deactivate + activate user records AuditAction.USER_ACTIVATE without crashing
        bob = client.post(
            "/api/admin/users",
            json={"username": "bob", "password": "BobPassword1!"},
            headers=root_h,
        ).json()
        assert client.post(f"/api/admin/users/{bob['id']}/deactivate", headers=root_h).status_code == 200
        act = client.post(f"/api/admin/users/{bob['id']}/activate", headers=root_h)
        assert act.status_code == 200, act.text
        assert act.json()["is_active"] is True

        # Verify audit log action
        db = get_session_factory(TEST_DATABASE_URL)()
        try:
            actions = list(
                db.scalars(select(AccessAuditLog.action).where(AccessAuditLog.target_id == bob["id"])).all()
            )
            assert AuditAction.USER_ACTIVATE.value in actions
        finally:
            db.close()

        # P1-8a: Invite user -> pending inactive user + one-time token (stored only as SHA-256 hash)
        inv = client.post(
            "/api/admin/users/invite",
            json={"username": "invited_alice", "ttl_minutes": 30},
            headers=root_h,
        )
        assert inv.status_code == 201, inv.text
        inv_body = inv.json()
        assert inv_body["purpose"] == OneTimeTokenPurpose.INVITE.value
        assert inv_body["user"]["is_active"] is False
        raw_invite_token = inv_body["token"]

        db = get_session_factory(TEST_DATABASE_URL)()
        try:
            tok_row = db.scalar(
                select(OneTimeAuthToken).where(OneTimeAuthToken.token_hash == hash_token(raw_invite_token))
            )
            assert tok_row is not None
            assert tok_row.token_hash != raw_invite_token
            assert tok_row.used_at is None
        finally:
            db.close()

        # Cannot login before redeeming
        assert client.post(
            "/api/auth/login",
            json={"username": "invited_alice", "password": "NewPassword1!", "client_type": "cli"},
        ).status_code == 401

        # Redeem invite token -> activates user and sets password
        redeem = client.post(
            "/api/auth/redeem-token",
            json={"token": raw_invite_token, "new_password": "NewPassword1!"},
        )
        assert redeem.status_code == 200, redeem.text
        assert redeem.json()["is_active"] is True
        alice_h = _login(client, "invited_alice", "NewPassword1!")

        # Replay of used invite token is rejected
        assert client.post(
            "/api/auth/redeem-token",
            json={"token": raw_invite_token, "new_password": "AnotherPass1!"},
        ).status_code == 400

        # P1-8b: Password reset token invalidates old sessions on redeem
        reset_res = client.post(
            f"/api/admin/users/{inv_body['user']['id']}/reset-token",
            json={"ttl_minutes": 30},
            headers=root_h,
        )
        assert reset_res.status_code == 201, reset_res.text
        reset_token = reset_res.json()["token"]
        assert client.get("/api/auth/session", headers=alice_h).status_code == 200

        redeem_reset = client.post(
            "/api/auth/redeem-token",
            json={"token": reset_token, "new_password": "ResetPassword9!"},
        )
        assert redeem_reset.status_code == 200, redeem_reset.text

        # Prior session revoked
        assert client.get("/api/auth/session", headers=alice_h).status_code == 401
        # New password works
        _login(client, "invited_alice", "ResetPassword9!")

        # Expired token is rejected
        exp_res = client.post(
            f"/api/admin/users/{inv_body['user']['id']}/reset-token",
            json={"ttl_minutes": 10},
            headers=root_h,
        )
        exp_tok = exp_res.json()["token"]
        db = get_session_factory(TEST_DATABASE_URL)()
        try:
            row = db.scalar(select(OneTimeAuthToken).where(OneTimeAuthToken.token_hash == hash_token(exp_tok)))
            assert row is not None
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            db.commit()
        finally:
            db.close()
        assert client.post(
            "/api/auth/redeem-token",
            json={"token": exp_tok, "new_password": "NeverAccepted1!"},
        ).status_code == 400


def test_p0_member_removal_cleanup_and_my_tasks_eligibility_without_projects_module(clean_db: None) -> None:
    _bootstrap_root()
    with TestClient(app) as client:
        root_h = _login(client, "root", "RootPass123!")
        ws = client.post("/api/admin/workspaces", json={"slug": "ws-wf", "name": "WF"}, headers=root_h).json()
        ws_id = ws["id"]

        admin = client.post("/api/admin/users", json={"username": "ws_admin", "password": "AdminPass123!"}, headers=root_h).json()
        ann1 = client.post("/api/admin/users", json={"username": "pure_ann", "password": "AnnPass123!"}, headers=root_h).json()
        ann2 = client.post("/api/admin/users", json={"username": "backup_ann", "password": "AnnPass123!"}, headers=root_h).json()

        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": admin["id"], "is_workspace_admin": True}, headers=root_h)
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": ann1["id"], "is_workspace_admin": False}, headers=root_h)
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": ann2["id"], "is_workspace_admin": False}, headers=root_h)
        # Note: pure_ann and backup_ann are deliberately NOT granted ModuleKey.PROJECTS!

        admin_h = _login(client, "ws_admin", "AdminPass123!")
        ann1_h = _login(client, "pure_ann", "AnnPass123!")
        ann2_h = _login(client, "backup_ann", "AnnPass123!")

        tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "Simple ASR",
                "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "t", "component": "text", "field": "input.text"},
                        {"key": "tr", "component": "text", "field": "annotation.transcript"},
                    ]
                },
            },
            headers=admin_h,
        ).json()
        tv_id = tpl["versions"][0]["id"]
        client.post(f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{tv_id}/publish", headers=admin_h)

        proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "P1"}, headers=admin_h).json()
        grp = client.post(f"/api/workspaces/{ws_id}/groups", json={"name": "Annotators"}, headers=admin_h).json()
        client.post(f"/api/workspaces/{ws_id}/groups/{grp['id']}/members", json={"user_id": ann1["id"]}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/groups", json={"group_id": grp["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members", json={"user_id": ann1["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members", json={"user_id": ann2["id"], "role": "annotator"}, headers=admin_h)

        folder = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "F1"}, headers=admin_h).json()
        client.post(f"/api/workspaces/{ws_id}/dataset-folders/{folder['id']}/members", json={"user_id": ann1["id"]}, headers=admin_h)

        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches",
            json={"name": "B1", "template_version_id": tv_id},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {
                        "name": "Annotate",
                        "kind": "annotate",
                        "allowed_role": "annotator",
                        "claim_mode": "batch_reserve",
                        "max_reserved_per_user": 3,
                    }
                ]
            },
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={
                "samples": [
                    {"stable_sample_key": "s-1", "input_payload": {"text": "one"}},
                    {"stable_sample_key": "s-2", "input_payload": {"text": "two"}},
                ]
            },
            headers=admin_h,
        )

        # P0-3a: pure_ann (without ModuleKey.PROJECTS) sees project in My Tasks AND can claim,
        # while still blocked from project management endpoints (403)
        assert client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "Nope"}, headers=ann1_h).status_code == 403
        my_tasks = client.get(f"/api/workspaces/{ws_id}/tasks/projects", headers=ann1_h)
        assert my_tasks.status_code == 200
        assert len(my_tasks.json()) == 1

        claimed = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "c-ann1", "count": 2},
            headers=ann1_h,
        )
        assert claimed.status_code == 200, claimed.text
        attempts = claimed.json()["attempts"]
        assert len(attempts) == 2

        # Open first reserved item to hold an IN_PROGRESS lease, save a draft; leave second reserved
        opened = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/open-reserved",
            json={"attempt_id": attempts[0]["id"]},
            headers=ann1_h,
        )
        assert opened.status_code == 200, opened.text
        lease_gen = opened.json()["lease_generation"]
        client.put(
            f"/api/workspaces/{ws_id}/attempts/{attempts[0]['id']}/draft",
            json={
                "payload": {"transcript": "saved draft before removal"},
                "expected_version": 0,
                "lease_generation": lease_gen,
                "request_id": "req-draft-1",
            },
            headers=ann1_h,
        )

        # P0-2b: Remove ann1 from workspace -> cleans up folder/group/project roles, leases, and reservations
        rem = client.delete(f"/api/workspaces/{ws_id}/members/{ann1['id']}", headers=admin_h)
        assert rem.status_code == 204, rem.text

        db = get_session_factory(TEST_DATABASE_URL)()
        try:
            assert db.scalar(select(DatasetFolderMember).where(DatasetFolderMember.user_id == UUID(ann1["id"]))) is None
            assert db.scalar(select(WorkspaceGroupMember).where(WorkspaceGroupMember.user_id == UUID(ann1["id"]))) is None
            assert db.scalar(select(ProjectMemberRole).where(ProjectMemberRole.user_id == UUID(ann1["id"]))) is None
            att0 = db.get(StepAttempt, UUID(attempts[0]["id"]))
            assert att0 is not None
            assert att0.status == StepAttemptStatus.READY.value
            assert att0.lease_holder_id is None
            open_res = list(
                db.scalars(
                    select(StepReservation).where(
                        StepReservation.user_id == UUID(ann1["id"]),
                        StepReservation.released_at.is_(None),
                    )
                ).all()
            )
            assert open_res == []
        finally:
            db.close()

        # backup_ann can immediately claim both items and sees preserved draft on s-1!
        c_backup = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "c-ann2", "count": 2},
            headers=ann2_h,
        )
        assert c_backup.status_code == 200
        by_key = {a["stable_sample_key"]: a for a in c_backup.json()["attempts"]}
        assert set(by_key.keys()) == {"s-1", "s-2"}
        assert by_key["s-1"]["draft"]["payload"] == {"transcript": "saved draft before removal"}


def test_p0_lineage_isolation_export_reauth_and_p1_dataset_move(clean_db: None) -> None:
    _bootstrap_root()
    with TestClient(app) as client:
        root_h = _login(client, "root", "RootPass123!")
        ws_id = client.post("/api/admin/workspaces", json={"slug": "ws-ds", "name": "DS"}, headers=root_h).json()["id"]
        admin = client.post("/api/admin/users", json={"username": "admin_ds", "password": "AdminPass123!"}, headers=root_h).json()
        alice = client.post("/api/admin/users", json={"username": "alice_ds", "password": "AlicePass123!"}, headers=root_h).json()

        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": admin["id"], "is_workspace_admin": True}, headers=root_h)
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": alice["id"], "is_workspace_admin": False}, headers=root_h)

        admin_h = _login(client, "admin_ds", "AdminPass123!")
        alice_h = _login(client, "alice_ds", "AlicePass123!")
        client.put(
            f"/api/workspaces/{ws_id}/members/{alice['id']}/modules",
            json={"modules": ["datasets", "exports"]},
            headers=admin_h,
        )

        tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "ASR Tpl",
                "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "t", "component": "text", "field": "input.text"},
                        {"key": "tr", "component": "text", "field": "annotation.transcript"},
                    ]
                },
            },
            headers=admin_h,
        ).json()
        tv_id = tpl["versions"][0]["id"]
        client.post(f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{tv_id}/publish", headers=admin_h)

        proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "P-DS"}, headers=admin_h).json()
        for role in ("annotator", "reviewer"):
            client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members", json={"user_id": admin["id"], "role": role}, headers=admin_h)
        batch = client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches", json={"name": "B-DS", "template_version_id": tv_id}, headers=admin_h).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Ann", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "Rev", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
                ]
            },
            headers=admin_h,
        ).json()
        created_items = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "shared-1", "input_payload": {"text": "hello"}}]},
            headers=admin_h,
        ).json()
        source_item_id = created_items[0]["source_item_id"]

        ca = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "ds-ca"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{ca['id']}/submit",
            json={"payload": {"transcript": "hello"}, "lease_generation": ca["lease_generation"], "idempotency_key": "ds-sa"},
            headers=admin_h,
        )
        cr = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": "ds-cr"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
            json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": "ds-sr"},
            headers=admin_h,
        )
        rev_id = cr["input_revision_id"]

        f_public = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "Public"}, headers=admin_h).json()
        f_secret = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "Secret"}, headers=admin_h).json()
        f_dest = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "Dest"}, headers=admin_h).json()

        client.post(f"/api/workspaces/{ws_id}/dataset-folders/{f_public['id']}/members", json={"user_id": alice["id"]}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/dataset-folders/{f_dest['id']}/members", json={"user_id": alice["id"]}, headers=admin_h)

        ds_pub = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": f_public["id"], "template_id": tpl["id"], "name": "Public DS"},
            headers=admin_h,
        ).json()
        ds_sec = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": f_secret["id"], "template_id": tpl["id"], "name": "Top Secret DS"},
            headers=admin_h,
        ).json()

        for ds_obj, key in ((ds_pub, "reg-pub"), (ds_sec, "reg-sec")):
            client.post(
                f"/api/workspaces/{ws_id}/datasets/{ds_obj['id']}/regress",
                json={"accepted_revision_ids": [rev_id], "idempotency_key": key},
                headers=admin_h,
            )
            client.post(
                f"/api/workspaces/{ws_id}/datasets/{ds_obj['id']}/versions",
                json={"purpose": "train"},
                headers=admin_h,
            )

        # P0-2a: Alice queries item lineage in Public DS -> MUST NOT see Top Secret DS in dataset_usages!
        lin = client.get(
            f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}/items/{source_item_id}/lineage",
            headers=alice_h,
        )
        assert lin.status_code == 200, lin.text
        usage_names = [u["dataset_name"] for u in lin.json()["dataset_usages"]]
        assert usage_names == ["Public DS"]

        # Admin still sees both datasets
        lin_admin = client.get(
            f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}/items/{source_item_id}/lineage",
            headers=admin_h,
        )
        assert sorted(u["dataset_name"] for u in lin_admin.json()["dataset_usages"]) == ["Public DS", "Top Secret DS"]

        # P1-7: Dataset move checks A2 on both source & target folders
        deny_move = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}/move",
            json={"folder_id": f_secret["id"]},
            headers=alice_h,
        )
        assert deny_move.status_code == 404

        ok_move = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}/move",
            json={"folder_id": f_dest["id"]},
            headers=alice_h,
        )
        assert ok_move.status_code == 200, ok_move.text
        assert ok_move.json()["folder_id"] == f_dest["id"]

        # P0-2c: Worker re-checks requester's folder & module permissions BEFORE exporting
        pub_vers = client.get(
            f"/api/workspaces/{ws_id}/datasets/versions?dataset_id={ds_pub['id']}",
            headers=alice_h,
        ).json()
        ver_id = pub_vers[0]["id"]

        db = get_session_factory(TEST_DATABASE_URL)()
        try:
            # Enqueue export record directly (without running BackgroundTask yet)
            from apps.api.enums.datasets import ExportFormat
            from apps.api.services.datasets.exports import create_training_export

            exp_rec = create_training_export(
                db,
                workspace_id=UUID(ws_id),
                user_id=UUID(alice["id"]),
                dataset_version_id=UUID(ver_id),
                recipe_name="Revoked Test",
                export_format=ExportFormat.JSONL,
                field_mapping={},
                transforms={},
            )
            # Revoke Alice's destination folder access BEFORE worker runs
            client.delete(
                f"/api/workspaces/{ws_id}/dataset-folders/{f_dest['id']}/members/{alice['id']}",
                headers=admin_h,
            )
            with pytest.raises((DatasetError, AccessError)):
                execute_training_export_job(db, exp_rec.job_id, {"export_id": str(exp_rec.id)})

            db.expire_all()
            failed_rec = db.get(ExportRecord, exp_rec.id)
            assert failed_rec is not None
            assert failed_rec.status == ExportStatus.FAILED.value
            assert failed_rec.artifact_storage_key is None
        finally:
            db.close()


def test_p0_dialogue_details_and_project_export_include_graph_snapshot(clean_db: None) -> None:
    _bootstrap_root()
    with TestClient(app) as client:
        root_h = _login(client, "root", "RootPass123!")
        ws_id = client.post("/api/admin/workspaces", json={"slug": "ws-dlg", "name": "DLG"}, headers=root_h).json()["id"]
        admin = client.post("/api/admin/users", json={"username": "dlg_admin", "password": "AdminPass123!"}, headers=root_h).json()
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": admin["id"], "is_workspace_admin": True}, headers=root_h)
        admin_h = _login(client, "dlg_admin", "AdminPass123!")

        sys_tpls = client.get(f"/api/workspaces/{ws_id}/templates", headers=admin_h).json()
        dlg_tpl = next(t for t in sys_tpls if t["versions"][0]["renderer_key"] == "dialogue_graph")
        dlg_tv_id = dlg_tpl["versions"][0]["id"]

        proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "Dialogue Proj"}, headers=admin_h).json()
        for role in ("annotator", "reviewer"):
            client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members", json={"user_id": admin["id"], "role": role}, headers=admin_h)
        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches",
            json={"name": "Dlg Batch", "template_version_id": dlg_tv_id},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
                ]
            },
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "dlg-1", "input_payload": {"conversation_id": "dlg-1", "system_prompt": "Helpful support"}}]},
            headers=admin_h,
        )

        ca = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "dlg-ca"},
            headers=admin_h,
        ).json()["attempts"][0]
        graph_payload = {
            "schema_version": 1,
            "system_prompt": "Helpful support",
            "tools": [],
            "roots": ["n1"],
            "nodes": [
                {"id": "n1", "role": "user", "content": "Need refund", "ports": ["in:top", "out:bottom"], "position": {"x": 0, "y": 0}},
                {"id": "n2", "role": "assistant", "content": "Happy to help!", "ports": ["in:top", "out:bottom"], "position": {"x": 0, "y": 120}},
            ],
            "edges": [
                {
                    "id": "e1",
                    "source": "n1",
                    "source_port": "out:bottom",
                    "target": "n2",
                    "target_port": "in:top",
                    "kind": "next",
                    "order": 0,
                }
            ],
        }
        sub = client.post(
            f"/api/workspaces/{ws_id}/attempts/{ca['id']}/submit",
            json={"payload": graph_payload, "lease_generation": ca["lease_generation"], "idempotency_key": "dlg-sub"},
            headers=admin_h,
        )
        assert sub.status_code == 200, sub.text
        cr = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": "dlg-cr"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
            json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": "dlg-rev"},
            headers=admin_h,
        )

        # P0-4: GET /projects/{id}/details MUST include full dialogue graph in tasks & items
        details = client.get(f"/api/workspaces/{ws_id}/projects/{proj['id']}/details", headers=admin_h)
        assert details.status_code == 200, details.text
        det_body = details.json()
        item_graph = det_body["items"][0]["latest_payload"].get("graph") or det_body["items"][0]["latest_payload"]
        assert item_graph["nodes"][1]["content"] == "Happy to help!"
        assert any(
            ((t["annotation_payload"].get("graph") or t["annotation_payload"]).get("edges") or [{}])[0].get("source") == "n1"
            for t in det_body["tasks"]
        )

        # Async project export ZIP JSONL also contains full dialogue graph
        exp = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj['id']}/export",
            json={"mode": "download", "status": "accepted", "format": "jsonl", "include_attachments": False},
            headers=admin_h,
        )
        assert exp.status_code == 201, exp.text
        exp_detail = client.get(f"/api/workspaces/{ws_id}/projects/{proj['id']}/exports/{exp.json()['id']}", headers=admin_h).json()
        assert exp_detail["status"] == "ready"
        dl = client.get(exp_detail["download_url"])
        assert dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
            jsonl_name = next(n for n in zf.namelist() if n.endswith(".jsonl"))
            line = json.loads(zf.read(jsonl_name).decode("utf-8").strip())
            nodes = line["annotation"].get("nodes") or line["annotation"].get("graph", {}).get("nodes", [])
            assert nodes[0]["content"] == "Need refund"


def test_p0_runners_module_gating_and_eval_yaml_retry_and_http_argo_integration(
    clean_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bootstrap_root()
    with TestClient(app) as client:
        root_h = _login(client, "root", "RootPass123!")
        ws_id = client.post("/api/admin/workspaces", json={"slug": "ws-ev", "name": "EV"}, headers=root_h).json()["id"]
        admin = client.post("/api/admin/users", json={"username": "ev_admin", "password": "AdminPass123!"}, headers=root_h).json()
        eval_only = client.post("/api/admin/users", json={"username": "ev_only", "password": "EvalPass123!"}, headers=root_h).json()
        runner_mgr = client.post("/api/admin/users", json={"username": "runner_mgr", "password": "RunPass123!"}, headers=root_h).json()

        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": admin["id"], "is_workspace_admin": True}, headers=root_h)
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": eval_only["id"], "is_workspace_admin": False}, headers=root_h)
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": runner_mgr["id"], "is_workspace_admin": False}, headers=root_h)

        admin_h = _login(client, "ev_admin", "AdminPass123!")
        eval_only_h = _login(client, "ev_only", "EvalPass123!")
        runner_mgr_h = _login(client, "runner_mgr", "RunPass123!")
        client.put(f"/api/workspaces/{ws_id}/members/{eval_only['id']}/modules", json={"modules": ["evaluations"]}, headers=admin_h)
        client.put(f"/api/workspaces/{ws_id}/members/{runner_mgr['id']}/modules", json={"modules": ["runners"]}, headers=admin_h)

        # P0-3b: ModuleKey.RUNNERS vs ModuleKey.EVALUATIONS
        assert client.get(f"/api/workspaces/{ws_id}/runners", headers=eval_only_h).status_code == 200
        assert client.get(f"/api/workspaces/{ws_id}/models", headers=eval_only_h).status_code == 200
        assert client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "Denied"}, headers=eval_only_h).status_code == 403
        assert client.post(f"/api/workspaces/{ws_id}/models", json={"name": "DeniedM"}, headers=eval_only_h).status_code == 403

        assert client.get(f"/api/workspaces/{ws_id}/runners", headers=runner_mgr_h).status_code == 200
        assert client.get(f"/api/workspaces/{ws_id}/models", headers=runner_mgr_h).status_code == 200
        runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "Mgr Runner"}, headers=runner_mgr_h)
        assert runner.status_code == 201, runner.text
        runner_id = runner.json()["id"]
        model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "Mgr Model"}, headers=runner_mgr_h)
        assert model.status_code == 201, model.text
        model_id = model.json()["id"]

        # Create template + test dataset version
        tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "Eval ASR",
                "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "t", "component": "text", "field": "input.text"},
                        {"key": "tr", "component": "text", "field": "annotation.transcript"},
                    ]
                },
            },
            headers=admin_h,
        ).json()
        tv_id = tpl["versions"][0]["id"]
        client.post(f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{tv_id}/publish", headers=admin_h)

        proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "Eval Proj"}, headers=admin_h).json()
        for role in ("annotator", "reviewer"):
            client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members", json={"user_id": admin["id"], "role": role}, headers=admin_h)
        batch = client.post(f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches", json={"name": "EB", "template_version_id": tv_id}, headers=admin_h).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Ann", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "Rev", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
                ]
            },
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "ev-1", "input_payload": {"text": "hello world"}}]},
            headers=admin_h,
        )
        ca = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "ev-ca"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{ca['id']}/submit",
            json={"payload": {"transcript": "hello world"}, "lease_generation": ca["lease_generation"], "idempotency_key": "ev-sa"},
            headers=admin_h,
        )
        cr = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": "ev-cr"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
            json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": "ev-sr"},
            headers=admin_h,
        )
        rev_id = cr["input_revision_id"]

        folder = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "Test Set"}, headers=admin_h).json()
        ds = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": tpl["id"], "name": "Eval DS"},
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds['id']}/regress",
            json={"accepted_revision_ids": [rev_id], "idempotency_key": "ev-reg"},
            headers=admin_h,
        )
        dsv = client.post(f"/api/workspaces/{ws_id}/datasets/{ds['id']}/versions", json={"purpose": "test"}, headers=admin_h).json()

        rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner_id}/versions",
            json={"template_id": tpl["id"], "workflow_template_name": "release-runner-v1", "workflow_template_spec": SIMPLE_WFT},
            headers=runner_mgr_h,
        ).json()

        # P1-6: publishing runner version in http mode calls upsert_workflow_template
        upserted: list[str] = []
        monkeypatch.setenv("CEDAR_ARGO_MODE", "http")
        monkeypatch.setenv("CEDAR_ARGO_SERVER_URL", "http://argo.local:2746")
        clear_settings_cache()

        def upsert_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and "/workflow-templates/" in request.url.path:
                return httpx.Response(404)
            if request.method == "POST" and "/workflow-templates/" in request.url.path:
                body = json.loads(request.content.decode("utf-8"))
                upserted.append(body["template"]["metadata"]["name"])
                return httpx.Response(200, json=body["template"])
            return httpx.Response(404)

        mock_http_argo = HttpArgoClient("http://argo.local:2746", transport=httpx.MockTransport(upsert_handler))
        monkeypatch.setattr("apps.api.services.evaluation.registry.get_argo_client", lambda: mock_http_argo)
        pub = client.post(f"/api/workspaces/{ws_id}/runners/{runner_id}/versions/{rv['id']}/publish", headers=runner_mgr_h)
        assert pub.status_code == 200, pub.text
        assert upserted == ["release-runner-v1"]

        # Switch back to local_sim to run evaluation
        monkeypatch.setenv("CEDAR_ARGO_MODE", "local_sim")
        clear_settings_cache()

        mv = client.post(
            f"/api/workspaces/{ws_id}/models/{model_id}/versions",
            json={"version_label": "v1", "source_type": "container_image", "image_digest": PINNED_MODEL},
            headers=runner_mgr_h,
        ).json()

        run = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={"dataset_version_id": dsv["id"], "model_version_id": mv["id"], "runner_version_id": rv["id"], "inputs": {}},
            headers=admin_h,
        ).json()
        run_id = run["id"]
        client.post(f"/api/workspaces/{ws_id}/evaluations/{run_id}/trigger", headers=admin_h)

        # P0-1b: GET /yaml returns valid Argo Workflow YAML without TypeError
        yaml_res = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_id}/yaml", headers=admin_h)
        assert yaml_res.status_code == 200, yaml_res.text
        yaml_text = yaml_res.json()["yaml"]
        assert "run_manifest_uri" in yaml_text
        assert "output_prefix" in yaml_text

        # P0-1c: POST /nodes/predict/retry creates attempt #2 with NOT NULL fields & deterministic name
        retry_res = client.post(
            f"/api/workspaces/{ws_id}/evaluations/{run_id}/nodes/predict/retry",
            json={"restart_successful": True, "parameters": {"beam": 4}},
            headers=admin_h,
        )
        assert retry_res.status_code == 200, retry_res.text
        retry_body = retry_res.json()
        assert retry_body["attempt_number"] == 2
        assert retry_body["argo_workflow_name"].endswith("-a2")
        assert retry_body["status"] == "succeeded"

        # P1-6: get_node_logs prefers HttpArgoClient.get_pod_logs when available
        def logs_and_retry_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/log"):
                return httpx.Response(
                    200,
                    text=json.dumps({"result": {"content": "real-k8s-pod-log-line"}}) + "\n",
                )
            if request.url.path.endswith("/retry"):
                return httpx.Response(
                    200,
                    json={
                        "metadata": {
                            "name": retry_body["argo_workflow_name"],
                            "namespace": "evaluation",
                            "uid": retry_body["argo_workflow_uid"] or "uid-retried",
                        },
                        "status": {
                            "phase": "Running",
                            "nodes": {
                                "predict": {
                                    "displayName": "predict",
                                    "type": "Pod",
                                    "phase": "Running",
                                    "dependencies": ["prepare"],
                                }
                            },
                        },
                    },
                )
            return httpx.Response(404)

        live_argo = HttpArgoClient("http://argo.local:2746", transport=httpx.MockTransport(logs_and_retry_handler))
        monkeypatch.setattr("apps.api.services.evaluation.pipeline.get_argo_client", lambda: live_argo)
        logs_res = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_id}/nodes/predict/logs", headers=admin_h)
        assert logs_res.status_code == 200, logs_res.text
        assert logs_res.json()["logs"] == ["real-k8s-pod-log-line"]

        # Real HttpArgoClient in-place node retry
        http_retry = client.post(
            f"/api/workspaces/{ws_id}/evaluations/{run_id}/nodes/predict/retry",
            json={"restart_successful": True},
            headers=admin_h,
        )
        assert http_retry.status_code == 200, http_retry.text
        assert http_retry.json()["status"] == "running"
