"""Global cross-workspace security isolation regression across every API domain, storage, and WebSocket (P1)."""

import asyncio
from collections.abc import Generator
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.argo import get_local_argo_simulator
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.api.workers.scheduled.maintenance import dispatch_pending_outbox_task

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)

PINNED_IMG = "registry.example.com/cedar/runner@sha256:" + ("c" * 64)
PINNED_MODEL = "registry.example.com/cedar/model@sha256:" + ("d" * 64)

SIMPLE_WFT: dict[str, Any] = {
    "apiVersion": "argoproj.io/v1alpha1",
    "kind": "WorkflowTemplate",
    "metadata": {"name": "sec-runner-v1"},
    "spec": {
        "entrypoint": "main",
        "arguments": {"parameters": [{"name": "run_manifest_uri"}, {"name": "output_prefix"}]},
        "templates": [{"name": "score", "container": {"image": PINNED_IMG, "command": ["python"]}}],
    },
}


@pytest.fixture(autouse=True)
def clean_sec_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("CEDAR_ARGO_MODE", "local_sim")
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()
    get_local_argo_simulator().reset()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE evaluation_predictions, evaluation_metrics, workflow_attempts, "
                "evaluation_tasks, workflow_tasks, model_versions, models, runner_versions, runners, "
                "export_records, version_members, dataset_versions, dataset_members, datasets, "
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
    get_local_argo_simulator().reset()
    login_rate_limiter.clear_all()
    clear_settings_cache()


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    tok = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_p1_cross_workspace_id_isolation_across_all_domains_storage_and_ws() -> None:
    with TestClient(create_app()) as client:
        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            bootstrap_platform_admin(session, "root", "RootPass123!")
        finally:
            session.close()

        root_h = _login(client, "root", "RootPass123!")
        ws_a = client.post("/api/admin/workspaces", json={"slug": "ws-a", "name": "WS A"}, headers=root_h).json()["id"]
        ws_b = client.post("/api/admin/workspaces", json={"slug": "ws-b", "name": "WS B"}, headers=root_h).json()["id"]

        alice = client.post("/api/admin/users", json={"username": "alice", "password": "AlicePass123!"}, headers=root_h).json()
        bob = client.post("/api/admin/users", json={"username": "bob", "password": "BobPass123!"}, headers=root_h).json()

        # Alice is workspace admin of WS A ONLY; Bob is workspace admin of WS B ONLY; Root belongs to NEITHER
        client.put(f"/api/workspaces/{ws_a}/members", json={"user_id": alice["id"], "is_workspace_admin": True}, headers=root_h)
        client.put(f"/api/workspaces/{ws_b}/members", json={"user_id": bob["id"], "is_workspace_admin": True}, headers=root_h)

        alice_h = _login(client, "alice", "AlicePass123!")
        bob_h = _login(client, "bob", "BobPass123!")

        # Populate full resource graph inside WS B as Bob
        tpl_b = client.post(
            f"/api/workspaces/{ws_b}/templates",
            json={
                "name": "Secret B Template",
                "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "t", "component": "text", "field": "input.text"},
                        {"key": "tr", "component": "text", "field": "annotation.transcript"},
                    ]
                },
            },
            headers=bob_h,
        ).json()
        tpl_b_ver = tpl_b["versions"][0]["id"]
        client.post(f"/api/workspaces/{ws_b}/templates/{tpl_b['id']}/versions/{tpl_b_ver}/publish", headers=bob_h)

        proj_b = client.post(f"/api/workspaces/{ws_b}/projects", json={"name": "Secret B Proj"}, headers=bob_h).json()
        for role in ("annotator", "reviewer"):
            client.post(
                f"/api/workspaces/{ws_b}/projects/{proj_b['id']}/roles/members",
                json={"user_id": bob["id"], "role": role},
                headers=bob_h,
            )
        batch_b = client.post(
            f"/api/workspaces/{ws_b}/projects/{proj_b['id']}/batches",
            json={"name": "Batch B", "template_version_id": tpl_b_ver},
            headers=bob_h,
        ).json()
        steps_b = client.post(
            f"/api/workspaces/{ws_b}/batches/{batch_b['id']}/steps",
            json={
                "steps": [
                    {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
                ]
            },
            headers=bob_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_b}/batches/{batch_b['id']}/samples",
            json={"samples": [{"stable_sample_key": "sec-1", "input_payload": {"text": "classified"}}]},
            headers=bob_h,
        )
        ca = client.post(
            f"/api/workspaces/{ws_b}/batches/{batch_b['id']}/claims/next",
            json={"step_id": steps_b[0]["id"], "idempotency_key": "sec-ca"},
            headers=bob_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_b}/attempts/{ca['id']}/submit",
            json={"payload": {"transcript": "classified"}, "lease_generation": ca["lease_generation"], "idempotency_key": "sec-sa"},
            headers=bob_h,
        )
        cr = client.post(
            f"/api/workspaces/{ws_b}/batches/{batch_b['id']}/claims/next",
            json={"step_id": steps_b[1]["id"], "idempotency_key": "sec-cr"},
            headers=bob_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_b}/attempts/{cr['id']}/review",
            json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": "sec-sr"},
            headers=bob_h,
        )
        rev_b = cr["input_revision_id"]

        folder_b = client.post(f"/api/workspaces/{ws_b}/dataset-folders", json={"name": "Secret Folder"}, headers=bob_h).json()
        ds_b = client.post(
            f"/api/workspaces/{ws_b}/datasets",
            json={"folder_id": folder_b["id"], "template_id": tpl_b["id"], "name": "Secret DS"},
            headers=bob_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_b}/datasets/{ds_b['id']}/regress",
            json={"accepted_revision_ids": [rev_b], "idempotency_key": "sec-reg"},
            headers=bob_h,
        )
        ver_b = client.post(
            f"/api/workspaces/{ws_b}/datasets/{ds_b['id']}/versions",
            json={"purpose": "test"},
            headers=bob_h,
        ).json()
        exp_b_queued = client.post(
            f"/api/workspaces/{ws_b}/exports",
            json={"dataset_version_id": ver_b["id"], "recipe_name": "Secret Recipe", "export_format": "jsonl"},
            headers=bob_h,
        ).json()
        assert exp_b_queued["status"] == "pending"
        exp_b = client.get(f"/api/workspaces/{ws_b}/exports/{exp_b_queued['id']}", headers=bob_h).json()
        assert exp_b["status"] == "ready"
        assert exp_b["download_url"]

        runner_b = client.post(f"/api/workspaces/{ws_b}/runners", json={"name": "Secret Runner"}, headers=bob_h).json()
        rv_b = client.post(
            f"/api/workspaces/{ws_b}/runners/{runner_b['id']}/versions",
            json={"template_id": tpl_b["id"], "workflow_template_name": "sec-wft-v1", "workflow_template_spec": SIMPLE_WFT},
            headers=bob_h,
        ).json()
        client.post(f"/api/workspaces/{ws_b}/runners/{runner_b['id']}/versions/{rv_b['id']}/publish", headers=bob_h)
        model_b = client.post(f"/api/workspaces/{ws_b}/models", json={"name": "Secret Model"}, headers=bob_h).json()
        mv_b = client.post(
            f"/api/workspaces/{ws_b}/models/{model_b['id']}/versions",
            json={"version_label": "v1", "source_type": "container_image", "image_digest": PINNED_MODEL},
            headers=bob_h,
        ).json()
        run_b = client.post(
            f"/api/workspaces/{ws_b}/evaluations",
            json={"dataset_version_id": ver_b["id"], "model_version_id": mv_b["id"], "runner_version_id": rv_b["id"], "inputs": {}},
            headers=bob_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1

        # --- ATTACK MATRIX 1: Alice supplies WS B resource IDs inside WS A routes -> MUST be 404 ---
        cross_id_checks = [
            ("GET", f"/api/workspaces/{ws_a}/datasets/{ds_b['id']}"),
            ("GET", f"/api/workspaces/{ws_a}/datasets/versions/{ver_b['id']}"),
            ("GET", f"/api/workspaces/{ws_a}/exports/{exp_b['id']}"),
            ("GET", f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}"),
            ("GET", f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}/report"),
            ("GET", f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}/report/export?locale=zh-CN"),
            ("GET", f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}/pipeline"),
            ("POST", f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}/trigger"),
        ]
        for method, path in cross_id_checks:
            res = client.request(method, path, headers=alice_h)
            assert res.status_code == 404, f"Expected 404 for Alice cross-ID {method} {path}, got {res.status_code}"

        # --- ATTACK MATRIX 2: Alice AND non-member Platform Admin Root hit WS B endpoints directly -> MUST be 404 ---
        direct_ws_b_paths = [
            ("GET", f"/api/workspaces/{ws_b}/templates"),
            ("GET", f"/api/workspaces/{ws_b}/datasets"),
            ("GET", f"/api/workspaces/{ws_b}/datasets/versions"),
            ("GET", f"/api/workspaces/{ws_b}/exports/{exp_b['id']}"),
            ("GET", f"/api/workspaces/{ws_b}/evaluations"),
            ("GET", f"/api/workspaces/{ws_b}/evaluations/{run_b['id']}/report"),
            ("PUT", f"/api/workspaces/{ws_b}/storage/objects/hack.txt"),
        ]
        for actor_name, headers in (("alice", alice_h), ("platform_admin_root", root_h)):
            for method, path in direct_ws_b_paths:
                kwargs = {"content": b"pwn"} if method == "PUT" else {}
                res = client.request(method, path, headers=headers, **kwargs)
                assert res.status_code == 404, f"Expected 404 for {actor_name} {method} {path}, got {res.status_code}"

        # --- ATTACK MATRIX 3: Storage traversal & tampered signed URL rejected ---
        assert client.put(f"/api/workspaces/{ws_a}/storage/objects/../escape.txt", content=b"x", headers=alice_h).status_code in {400, 404}
        assert client.get(exp_b["download_url"] + "x").status_code == 403

        # --- ATTACK MATRIX 4: Cross-workspace WebSocket rejected ---
        alice_token = alice_h["Authorization"].split(" ", 1)[1]
        for ws_path in (
            f"/api/workspaces/{ws_a}/evaluations/{run_b['id']}/ws?token={alice_token}",
            f"/api/workspaces/{ws_b}/evaluations/{run_b['id']}/ws?token={alice_token}",
            f"/api/workspaces/{ws_b}/jobs/ws?token={alice_token}",
        ):
            with pytest.raises(Exception):
                with client.websocket_connect(ws_path) as ws:
                    ws.receive_json()
