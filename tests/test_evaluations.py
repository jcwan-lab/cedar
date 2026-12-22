import asyncio
import csv
import hashlib
from dataclasses import replace
import io
import zipfile
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import json
import os
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from mcp.shared.memory import create_connected_server_and_client_session
from sqlalchemy import event, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.engine import Connection, ExecutionContext

from apps.api.core.errors import AccessError, DatasetError, EvaluationError
from apps.api.schemas.agent_tools import (
    CompareRunsInput, InspectAttemptInput, InspectAttemptResult, ListWorkflowTasksResult, PageInput, TraceVersionInput,
)
from apps.api.db.models.datasets import DatasetVersion, VersionMember
from apps.api.db.models.evaluation import EvaluationMetric, EvaluationPrediction
from apps.api.db.models.jobs import BackgroundJob, OutboxEvent
from apps.api.db.models.workflow import SourceItem, AnnotationRevision
from apps.api.services.agent_tools.discovery import list_workspaces, trace_version
from apps.api.db.models.access import User, Workspace, WorkspaceMember
import oauth_support
from oauth_support import registered_client as registered_client
from mcp_oauth_support import ACCEPT, BASE, LIST, LOCAL, LocalIssuer
from apps.api.services.agent_tools.reports import compare_runs, summarize_report
from apps.mcp.server import create_server
from apps.mcp.tools import READ_ONLY_TOOLS
from apps.api.services.agent_tools.inspect_attempt import inspect_attempt
from apps.api.core.argo import get_local_argo_simulator
from apps.api.core.storage import get_object_storage
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import MCPSettings, clear_settings_cache, get_settings
from apps.api.db.migrations.versions import d102_workflow_tasks
from apps.api.db.models import EvaluationTask, Runner, RunnerVersion, WorkflowAttempt, WorkflowTask
from apps.api.enums.runner import WorkflowTaskType
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.api.services.evaluation.reconcile import reconcile_evaluation_attempt
from packages.contracts.evaluation import EVAL_OUTPUTS_SCHEMA_VERSION, validate_evaluation_outputs
from apps.api.services.evaluation import reconcile_active_evaluations, submit_evaluation_attempt
from apps.api.workers.scheduled.evaluations import reconcile_evaluations_task
from apps.api.workers.scheduled.maintenance import dispatch_pending_outbox_task
from apps.cli import __main__ as cli
from apps.mcp.tools.evaluations import INSPECT
from apps.mcp.tools.workflows import LIST_WORKFLOW_TASKS
from apps.mcp.dependencies import ResolveUser
from apps.mcp.registry import Arguments

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)

PINNED_IMAGE = "registry.example.com/cedar/asr-runner@sha256:" + ("a" * 64)
PINNED_MODEL_IMG = "registry.example.com/cedar/whisper-small@sha256:" + ("b" * 64)

ASR_WORKFLOW_TEMPLATE_SPEC: dict[str, Any] = {
    "apiVersion": "argoproj.io/v1alpha1",
    "kind": "WorkflowTemplate",
    "metadata": {"name": "asr-benchmark-v1"},
    "spec": {
        "entrypoint": "asr-dag",
        "arguments": {
            "parameters": [
                {"name": "run_manifest_uri"},
                {"name": "output_prefix"},
                {"name": "language", "value": "en"},
            ]
        },
        "templates": [
            {
                "name": "prepare",
                "container": {"image": PINNED_IMAGE, "command": ["python", "-m", "runner.prepare"]},
            },
            {
                "name": "predict",
                "container": {"image": PINNED_IMAGE, "command": ["python", "-m", "runner.predict"]},
            },
            {
                "name": "score",
                "container": {"image": PINNED_IMAGE, "command": ["python", "-m", "runner.score"]},
            },
        ],
    },
}


@pytest.fixture(autouse=True)
def clean_eval_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_TEST_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path / "cli_cfg"))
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


async def _call_inspect_stdio(headers: dict[str, str], request: InspectAttemptInput) -> CallToolResult:
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "apps.mcp"],
        env={
            "CEDAR_DATABASE_URL": TEST_DATABASE_URL,
            "CEDAR_MCP_SESSION_TOKEN": headers["Authorization"].removeprefix("Bearer "),
        },
    )
    async with asyncio.timeout(30), stdio_client(command) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            return await session.call_tool("inspect_attempt", request.model_dump(mode="json", exclude_none=True))


async def _call_inspect_http(
    request: InspectAttemptInput, *callers: dict[str, str], settings: MCPSettings | None = None,
) -> list[CallToolResult]:
    application = create_app(replace(get_settings(), mcp=settings or MCPSettings(http_enabled=True)))
    transport = httpx.ASGITransport(app=application)

    async def inspect(headers: dict[str, str]) -> CallToolResult:
        async with httpx.AsyncClient(transport=transport, headers=headers) as http:
            async with streamable_http_client("http://127.0.0.1/mcp", http_client=http) as (reader, writer, session_id):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    assert session_id() is None
                    assert [tool.name for tool in (await session.list_tools()).tools] == ["inspect_attempt"]
                    return await session.call_tool("inspect_attempt", request.model_dump(mode="json", exclude_none=True))

    async with asyncio.timeout(15), application.router.lifespan_context(application):
        return list(await asyncio.gather(*(inspect(headers) for headers in callers)))


def _login_cli(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


ALICE_TEST_PASSWORD = "AlicePass123!"


def _setup_asr_eval_fixture(client: TestClient) -> dict[str, Any]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    admin_h = _login_cli(client, "admin", "AdminPass123!")
    ws = client.post("/api/admin/workspaces", json={"slug": "asr-eval", "name": "ASR Eval"}, headers=admin_h).json()
    ws_id = ws["id"]
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=admin_h,
    )

    alice = client.post(
        "/api/admin/users",
        json={"username": "alice", "password": ALICE_TEST_PASSWORD},
        headers=admin_h,
    ).json()
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": alice["id"], "is_workspace_admin": False},
        headers=admin_h,
    )
    client.put(
        f"/api/workspaces/{ws_id}/members/{alice['id']}/modules",
        json={"modules": ["datasets", "evaluations"]},
        headers=admin_h,
    )
    alice_h = _login_cli(client, "alice", ALICE_TEST_PASSWORD)

    # Publish ASR template + another unrelated template
    asr_tpl = client.post(
        f"/api/workspaces/{ws_id}/templates",
        json={
            "name": "Speech Transcription",
            "input_schema": {"type": "object", "required": ["audio_name"], "properties": {"audio_name": {"type": "string"}}},
            "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
            "ui_schema": {
                "items": [
                    {"key": "a", "component": "text", "field": "input.audio_name"},
                    {"key": "t", "component": "transcript", "field": "annotation.transcript"},
                ]
            },
        },
        headers=admin_h,
    ).json()
    asr_ver_id = asr_tpl["versions"][0]["id"]
    client.post(f"/api/workspaces/{ws_id}/templates/{asr_tpl['id']}/versions/{asr_ver_id}/publish", headers=admin_h)

    other_tpl = client.post(
        f"/api/workspaces/{ws_id}/templates",
        json={
            "name": "Text Classification",
            "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
            "annotation_schema": {"type": "object", "required": ["label"], "properties": {"label": {"type": "string"}}},
            "ui_schema": {
                "items": [
                    {"key": "tx", "component": "text", "field": "input.text"},
                    {"key": "lb", "component": "text", "field": "annotation.label"},
                ]
            },
        },
        headers=admin_h,
    ).json()
    other_ver_id = other_tpl["versions"][0]["id"]
    client.post(f"/api/workspaces/{ws_id}/templates/{other_tpl['id']}/versions/{other_ver_id}/publish", headers=admin_h)

    # Create project, batch, annotate & approve 2 ASR utterances
    proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "ASR Proj"}, headers=admin_h).json()
    for role in ("annotator", "reviewer"):
        client.post(
            f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members",
            json={"user_id": str(admin.id), "role": role},
            headers=admin_h,
        )
    batch = client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches",
        json={"name": "ASR B1", "template_version_id": asr_ver_id},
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
        json={
            "samples": [
                {"stable_sample_key": "utt-001", "input_payload": {"audio_name": "u1.wav"}},
                {"stable_sample_key": "utt-002", "input_payload": {"audio_name": "u2.wav"}},
            ]
        },
        headers=admin_h,
    )
    refs = {"utt-001": {"transcript": "hello cedar world"}, "utt-002": {"transcript": "argo runs reliably"}}
    accepted_rev_ids: list[str] = []
    for idx in range(2):
        ca = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": f"ev-ca-{idx}"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{ca['id']}/submit",
            json={"payload": refs[ca["stable_sample_key"]], "lease_generation": ca["lease_generation"], "idempotency_key": f"ev-sa-{idx}"},
            headers=admin_h,
        )
        cr = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": f"ev-cr-{idx}"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
            json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": f"ev-sr-{idx}"},
            headers=admin_h,
        )
        accepted_rev_ids.append(cr["input_revision_id"])

    # Folder + grant Alice + Dataset + publish both a train version and a test version
    folder = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "ASR Benchmarks"}, headers=admin_h).json()
    client.post(
        f"/api/workspaces/{ws_id}/dataset-folders/{folder['id']}/members",
        json={"user_id": alice["id"]},
        headers=admin_h,
    )
    ds = client.post(
        f"/api/workspaces/{ws_id}/datasets",
        json={"folder_id": folder["id"], "template_id": asr_tpl["id"], "name": "Speech Benchmark"},
        headers=admin_h,
    ).json()
    client.post(
        f"/api/workspaces/{ws_id}/datasets/{ds['id']}/regress",
        json={"accepted_revision_ids": accepted_rev_ids, "idempotency_key": "ev-reg"},
        headers=admin_h,
    )
    train_ver = client.post(
        f"/api/workspaces/{ws_id}/datasets/{ds['id']}/versions",
        json={"purpose": "train"},
        headers=admin_h,
    ).json()
    test_ver = client.post(
        f"/api/workspaces/{ws_id}/datasets/{ds['id']}/versions",
        json={"purpose": "test"},
        headers=admin_h,
    ).json()

    return {
        "ws_id": ws_id,
        "admin_h": admin_h,
        "admin_id": admin.id,
        "alice_id": alice["id"],
        "alice_h": alice_h,
        "asr_tpl_id": asr_tpl["id"],
        "other_tpl_id": other_tpl["id"],
        "folder_id": folder["id"],
        "dataset_id": ds["id"],
        "train_ver_id": train_ver["id"],
        "test_ver_id": test_ver["id"],
        "test_manifest_digest": test_ver["manifest_digest"],
    }


def test_e1_e2_e3_e5_argo_asr_evaluation_guards_idempotency_compare_and_cli(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        ws_id, admin_h, alice_h = env["ws_id"], env["admin_h"], env["alice_h"]

        # Register Runner & verify lint rejects ':latest' image tag
        runner = client.post(
            f"/api/workspaces/{ws_id}/runners",
            json={"name": "ASR Benchmark", "description": "3-stage Argo ASR DAG"},
            headers=admin_h,
        ).json()
        bad_spec = json.loads(json.dumps(ASR_WORKFLOW_TEMPLATE_SPEC))
        bad_spec["spec"]["templates"][0]["container"]["image"] = "registry.example.com/cedar/asr-runner:latest"
        bad_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            json={
                "template_id": env["asr_tpl_id"],
                "workflow_template_name": "asr-bad",
                "workflow_template_spec": bad_spec,
            },
            headers=admin_h,
        )
        assert bad_rv.status_code == 422
        assert bad_rv.json()["code"] == "evaluations.runner_lint_failed"

        # Valid RunnerVersion (draft first -> publish)
        rv_draft = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            json={
                "template_id": env["asr_tpl_id"],
                "compatible_template_versions": [1],
                "workflow_template_name": "asr-benchmark-v1",
                "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
                "input_schema": {
                    "type": "object",
                    "required": ["language"],
                    "properties": {"language": {"type": "string", "enum": ["en", "zh"]}},
                },
            },
            headers=admin_h,
        )
        assert rv_draft.status_code == 201, rv_draft.text
        rv_id = rv_draft.json()["id"]

        # Register Model & verify ':latest' is rejected
        model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "Whisper Small"}, headers=admin_h).json()
        bad_mv = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={
                "version_label": "latest",
                "source_type": "container_image",
                "image_digest": "registry.example.com/cedar/whisper:latest",
            },
            headers=admin_h,
        )
        assert bad_mv.status_code == 422
        assert bad_mv.json()["code"] == "evaluations.model_version_invalid"

        mv_clean = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={
                "version_label": "v2-clean",
                "source_type": "container_image",
                "image_digest": PINNED_MODEL_IMG,
            },
            headers=admin_h,
        ).json()
        mv_noisy = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={
                "version_label": "v1-noisy",
                "source_type": "managed_service",
                "endpoint_version": "2026-10-01",
            },
            headers=admin_h,
        ).json()

        # E2: Unpublished runner rejected
        unpub = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv_clean["id"],
                "runner_version_id": rv_id,
                "inputs": {"language": "en"},
            },
            headers=alice_h,
        )
        assert unpub.status_code == 409
        assert unpub.json()["code"] == "evaluations.runner_not_published"

        # Publish RunnerVersion
        pub_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions/{rv_id}/publish",
            headers=admin_h,
        )
        assert pub_rv.status_code == 200
        assert pub_rv.json()["status"] == "published"

        # E2: Train dataset version rejected before submission
        train_rej = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["train_ver_id"],
                "model_version_id": mv_clean["id"],
                "runner_version_id": rv_id,
                "inputs": {"language": "en"},
            },
            headers=alice_h,
        )
        assert train_rej.status_code == 422
        assert train_rej.json()["code"] == "evaluations.dataset_not_test"

        # E2: Incompatible template runner rejected
        other_runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "Text Cls"}, headers=admin_h).json()
        other_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{other_runner['id']}/versions",
            json={
                "template_id": env["other_tpl_id"],
                "workflow_template_name": "text-cls-v1",
                "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
            },
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/runners/{other_runner['id']}/versions/{other_rv['id']}/publish", headers=admin_h)
        mismatch_rej = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv_clean["id"],
                "runner_version_id": other_rv["id"],
                "inputs": {},
            },
            headers=alice_h,
        )
        assert mismatch_rej.status_code == 422
        assert mismatch_rej.json()["code"] == "evaluations.template_incompatible"

        # E2: Invalid inputs rejected
        bad_in = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv_clean["id"],
                "runner_version_id": rv_id,
                "inputs": {"language": "fr"},
            },
            headers=alice_h,
        )
        assert bad_in.status_code == 422
        assert bad_in.json()["code"] == "evaluations.invalid_inputs"

        # E1: Valid evaluation run submitted by Alice -> dispatched via Outbox + Taskiq Worker -> Argo execution
        run_res = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv_clean["id"],
                "runner_version_id": rv_id,
                "inputs": {"language": "en"},
            },
            headers=alice_h,
        )
        assert run_res.status_code == 201, run_res.text
        run1 = run_res.json()
        attempt1_id = run1["latest_attempt"]["id"]

        sim = get_local_argo_simulator()
        dispatched = asyncio.run(dispatch_pending_outbox_task())
        assert dispatched == 1
        assert sim.submit_call_count == 1

        # E3: Duplicate worker submission / restart does NOT create a second Argo Workflow
        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            submit_evaluation_attempt(session, UUID(attempt1_id))
        finally:
            session.close()
        assert sim.submit_call_count == 1

        # E5: Inspect full report provenance, metrics, predictions & artifact downloads
        rep1 = client.get(f"/api/workspaces/{ws_id}/evaluations/{run1['id']}/report", headers=alice_h).json()
        assert rep1["run"]["status"] == "succeeded"
        assert rep1["run"]["request_snapshot"]["manifest_digest"] == env["test_manifest_digest"]
        assert rep1["run"]["request_snapshot"]["model_image_digest"] == PINNED_MODEL_IMG
        assert rep1["run"]["request_snapshot"]["runner_spec_digest"] == pub_rv.json()["spec_digest"]
        assert len(rep1["metrics"]) == 1
        assert rep1["metrics"][0]["metric_key"] == "wer"
        assert rep1["metrics"][0]["value"] == 0.0
        assert rep1["metrics"][0]["valid_sample_count"] == 2
        assert len(rep1["predictions"]) == 2
        assert rep1["predictions"][0]["accepted_revision_id"] is not None
        assert client.get(rep1["metrics_download_url"]).status_code == 200
        assert client.get(rep1["predictions_download_url"]).status_code == 200

        # Second run with noisy model -> WER > 0, and compare endpoint marks both runs comparable!
        run2 = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv_noisy["id"],
                "runner_version_id": rv_id,
                "inputs": {"language": "en"},
            },
            headers=alice_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        cmp = client.get(
            f"/api/workspaces/{ws_id}/evaluations/compare?left_run_id={run1['id']}&right_run_id={run2['id']}",
            headers=alice_h,
        ).json()
        assert cmp["comparable"] is True
        assert cmp["right"]["metrics"][0]["value"] > 0.0

        assert cmp["changed_inputs"] == []
        changed = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={"dataset_version_id": env["test_ver_id"], "model_version_id": mv_clean["id"],
                  "runner_version_id": rv_id, "inputs": {"language": "zh"}}, headers=alice_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        comparison = client.get(
            f"/api/workspaces/{ws_id}/evaluations/compare",
            params={"left_run_id": run1["id"], "right_run_id": changed["id"]}, headers=alice_h,
        ).json()
        assert not comparison["comparable"]
        assert comparison["changed_inputs"] == ["language"]

        # Rerun keeps attempt #1 intact and creates attempt #2
        rerun = client.post(f"/api/workspaces/{ws_id}/evaluations/{run1['id']}/rerun", headers=alice_h).json()
        assert run1["type"] == rerun["type"] == "evaluation"
        assert len(rerun["attempts"]) == 2
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        rep_a1 = client.get(
            f"/api/workspaces/{ws_id}/evaluations/{run1['id']}/report?attempt_id={attempt1_id}",
            headers=alice_h,
        ).json()
        assert rep_a1["attempt"]["attempt_number"] == 1
        assert rep_a1["attempt"]["status"] == "succeeded"

        for target, number in ((None, 2), (UUID(attempt1_id), 1)):
            query = InspectAttemptInput(workspace_id=UUID(ws_id), run_id=UUID(run1["id"]), attempt_id=target)
            reply = asyncio.run(_call_inspect_stdio(alice_h, query))
            assert not reply.isError
            assert InspectAttemptResult.model_validate(reply.structuredContent).attempt_number == number

        # CLI `cedar eval list | run | status | report`
        def fake_api_request(
            _base_url: str,
            method: str,
            path: str,
            token: str | None = None,
            payload: dict[str, Any] | None = None,
        ) -> tuple[int, Any]:
            req_headers = {"Authorization": f"Bearer {token}"} if token else {}
            res = client.request(method, path, headers=req_headers, json=payload)
            body = res.json() if res.content else None
            return res.status_code, body

        with patch.object(cli, "api_request", side_effect=fake_api_request):
            with patch.object(sys, "argv", ["cedar", "login", "--username", "alice", "--password", "AlicePass123!"]):
                assert cli.main() == 0
            capsys.readouterr()

            with patch.object(sys, "argv", ["cedar", "eval", "list"]):
                assert cli.main() == 0
            assert {row["id"] for row in json.loads(capsys.readouterr().out)} == {run1["id"], run2["id"], changed["id"]}

            with patch.object(sys, "argv", ["cedar", "eval", "status", "--run", run1["id"]]):
                assert cli.main() == 0
            assert json.loads(capsys.readouterr().out)["status"] == "succeeded"

            with patch.object(sys, "argv", ["cedar", "eval", "report", "--run", run1["id"]]):
                assert cli.main() == 0
            assert json.loads(capsys.readouterr().out)["metrics"][0]["metric_key"] == "wer"


        user_id = UUID(env["alice_id"])
        args = {"workspace_id": ws_id, "type": "evaluation"}
        page = invoke_list_tasks({**args, "query": "asr", "status": "succeeded", "limit": 2}, lambda _: user_id)
        assert [str(item.task_id) for item in page.items] == [changed["id"], run2["id"]]
        assert page.next_offset == 2
        last = invoke_list_tasks({**args, "offset": page.next_offset}, lambda _: user_id)
        assert last.next_offset is None
        (item,) = last.items
        assert str(item.task_id) == run1["id"]
        assert str(item.dataset_version_id) == env["test_ver_id"]
        assert str(item.latest_attempt_id) == rerun["latest_attempt"]["id"]
        diagnosis = InspectAttemptResult.model_validate(INSPECT.invoke({
            "workspace_id": ws_id, "task_id": str(item.task_id), "attempt_id": str(item.latest_attempt_id),
        }, lambda _: user_id))
        assert diagnosis.task_id == diagnosis.run_id == item.task_id
        assert diagnosis.attempt_number == 2
        window = {**args, "created_from": item.created_at.isoformat(),
                  "created_before": page.items[-1].created_at.isoformat()}
        assert invoke_list_tasks(window, lambda _: user_id).items == [item]
        assert not invoke_list_tasks({**args, "query": "%"}, lambda _: user_id).items
        assert not invoke_list_tasks({**args, "status": "failed"}, lambda _: user_id).items
        with pytest.raises(AccessError):
            invoke_list_tasks({**args, "workspace_id": str(UUID(int=0))}, lambda _: user_id)

        asyncio.run(_exercise_catalog(user_id, ws_id, run1["id"], run2["id"], changed["id"], attempt1_id))
        summary_request = InspectAttemptInput(workspace_id=UUID(ws_id), task_id=item.task_id)
        _verify_large_report(user_id, summary_request)
        trace = TraceVersionInput(workspace_id=UUID(ws_id), version_id=UUID(env["test_ver_id"]))
        modules = f"/api/workspaces/{ws_id}/members/{user_id}/modules"
        client.put(modules, json={"modules": ["datasets", "projects"]}, headers=admin_h).raise_for_status()
        with get_session_factory(TEST_DATABASE_URL)() as db:
            lineage = trace_version(db, user_id=user_id, request=trace)
            assert lineage.sources and len(lineage.sources) == 2
            assert {str(row.accepted_revision_id) for row in lineage.sources} == {
                row["accepted_revision_id"] for row in rep1["predictions"]
            }
            with pytest.raises(AccessError):
                summarize_report(db, user_id=user_id, request=summary_request)
        client.put(modules, json={"modules": ["evaluations"]}, headers=admin_h).raise_for_status()
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert summarize_report(db, user_id=user_id, request=summary_request).dataset_version_id is None
            with pytest.raises(AccessError):
                trace_version(db, user_id=user_id, request=trace)
        redacted = invoke_list_tasks(args, lambda _: user_id)
        assert len(redacted.items) == 3 and all(row.dataset_version_id is None for row in redacted.items)
        client.put(modules, json={"modules": ["datasets"]}, headers=admin_h).raise_for_status()
        with pytest.raises(AccessError):
            invoke_list_tasks(args, lambda _: user_id)

    _verify_task_migration_roundtrip()


def invoke_list_tasks(arguments: Arguments, resolve_user: ResolveUser) -> ListWorkflowTasksResult:
    return ListWorkflowTasksResult.model_validate(LIST_WORKFLOW_TASKS.invoke(arguments, resolve_user))


def _verify_task_migration_roundtrip() -> None:
    """Exercise both migration directions against committed, multi-attempt test data."""
    tables = ("workflow_tasks", "evaluation_tasks", "workflow_attempts", "evaluation_metrics",
              "evaluation_predictions", "background_jobs", "outbox_events")

    type TableSnapshots = dict[str, str]

    def snapshot(conn: Connection) -> TableSnapshots:
        return {
            table: conn.execute(text(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY id)::text, '') FROM {table} t")).scalar_one()
            for table in tables
        }

    # PostgreSQL transactional DDL: closing the connection rolls the rehearsal back.
    with get_engine(TEST_DATABASE_URL).connect() as conn:
        before = snapshot(conn)
        assert all(before.values())
        with Operations.context(MigrationContext.configure(conn)):
            d102_workflow_tasks.downgrade()
            assert conn.scalar(text("SELECT max(attempt_number) FROM evaluation_attempts")) == 2
            d102_workflow_tasks.upgrade()
        assert snapshot(conn) == before


def test_general_task_isolated_from_evaluations_and_downgrade() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        workspace_id = UUID(env["ws_id"])
        user_id = UUID(env["alice_id"])
        with get_session_factory(TEST_DATABASE_URL)() as db:
            runner = Runner(workspace_id=workspace_id, name="Processing", created_by=user_id)
            db.add(runner)
            db.flush()
            version = RunnerVersion(
                runner_id=runner.id, workspace_id=workspace_id, version=1, template_id=UUID(env["asr_tpl_id"]),
                namespace="test", workflow_template_name="process", spec_digest="test",
            )
            db.add(version)
            db.flush()
            task = WorkflowTask(workspace_id=workspace_id, requested_by=user_id, runner_version_id=version.id)
            db.add(task)
            db.flush()
            attempt = WorkflowAttempt(
                task_id=task.id, workspace_id=workspace_id, attempt_number=1, status="running",
                argo_namespace="test", argo_workflow_name="process-1", run_manifest_storage_key="input.json",
                output_prefix="process/",
            )
            db.add(attempt)
            db.flush()
            task.latest_attempt_id = attempt.id
            db.commit()
            assert task.type == WorkflowTaskType.GENERAL
            assert not invoke_list_tasks(
                {"workspace_id": str(workspace_id), "type": "evaluation"}, lambda _: user_id,
            ).items
            assert attempt.run_id == task.id
            assert db.get(EvaluationTask, task.id) is None
            assert reconcile_active_evaluations(db) == 0
            assert submit_evaluation_attempt(db, attempt.id) is None
            assert attempt.status == "running"
            task_id = task.id

        url = f"/api/workspaces/{workspace_id}/evaluations"
        assert client.get(url, headers=env["alice_h"]).json() == []
        assert client.get(f"{url}/{task_id}", headers=env["alice_h"]).status_code == 404
        assert client.post(f"{url}/{task_id}/rerun", headers=env["alice_h"]).status_code == 404

        with get_engine(TEST_DATABASE_URL).connect() as conn:
            with pytest.raises(DBAPIError, match="Cannot downgrade"):
                with Operations.context(MigrationContext.configure(conn)):
                    d102_workflow_tasks.downgrade()
            conn.rollback()
            assert conn.scalar(text("SELECT type FROM workflow_tasks WHERE id = :id"), {"id": task_id}) == "general"
            with pytest.raises(IntegrityError):
                conn.execute(text("UPDATE workflow_tasks SET type = 'unknown' WHERE id = :id"), {"id": task_id})


def test_e4_missing_prediction_alert_and_a3_live_revocation_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client_id: str,
) -> None:
    with TestClient(create_app()) as client, oauth_support.browser() as builtin:
        env = _setup_asr_eval_fixture(client)
        ws_id, admin_h, alice_h = env["ws_id"], env["admin_h"], env["alice_h"]

        runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "ASR V1"}, headers=admin_h).json()
        rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            json={
                "template_id": env["asr_tpl_id"],
                "workflow_template_name": "asr-v1",
                "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
            },
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions/{rv['id']}/publish", headers=admin_h)

        model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "ASR M1"}, headers=admin_h).json()
        mv = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={"version_label": "v1", "source_type": "container_image", "image_digest": PINNED_MODEL_IMG},
            headers=admin_h,
        ).json()

        # E4: Drop prediction for utt-002 -> run MUST fail with structured alert pinpointing utt-002!
        sim = get_local_argo_simulator()
        sim.drop_prediction_keys = {"utt-002"}
        run_missing = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv["id"],
                "runner_version_id": rv["id"],
                "inputs": {},
            },
            headers=alice_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        rep_missing = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_missing['id']}/report", headers=alice_h).json()
        assert rep_missing["run"]["type"] == "evaluation"
        assert rep_missing["run"]["status"] == "failed"
        assert rep_missing["attempt"]["error_code"] == "evaluations.outputs_invalid"
        assert any(
            al["code"] == "eval.alert.missing_prediction" and al["sample_key"] == "utt-002"
            for al in rep_missing["attempt"]["alerts"]
        )
        request = InspectAttemptInput(workspace_id=UUID(ws_id), run_id=UUID(run_missing["id"]))
        alice_id = UUID(env["alice_id"])
        with get_session_factory(TEST_DATABASE_URL)() as db:
            evidence = inspect_attempt(db, user_id=alice_id, request=request)
            failed = summarize_report(db, user_id=alice_id, request=request)
            assert failed.coverage is None and failed.predicted_count is None and not failed.metrics
            assert evidence.missing_sample_keys == ["utt-002"]
            assert str(evidence.attempt_id) == rep_missing["attempt"]["id"]
            assert not (db.dirty or db.new or db.deleted)
        issuer = LocalIssuer(tmp_path / "oauth.json", monkeypatch, {"member": alice_id, "owner": env["admin_id"]})
        member = issuer.headers("member", scope="profile cedar.read", user_id=str(env["admin_id"]))
        uid = oauth_support.login(builtin, ("alice", ALICE_TEST_PASSWORD))
        form = oauth_support.authorize(builtin, client_id, uid, tmp_path)
        token = builtin.post("/token", data=form).json()["access_token"]
        headers = ACCEPT | {"Authorization": "Bearer " + token}
        call = {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
            "name": "inspect_attempt", "arguments": request.model_dump(mode="json", exclude_none=True),
        }}
        result = builtin.post("/mcp", headers=headers, json=call)
        assert result.status_code == 200 and "utt-002" in result.text
        (oauth_result,) = asyncio.run(_call_inspect_http(request, member, settings=issuer.settings))
        assert InspectAttemptResult.model_validate(oauth_result.structuredContent) == evidence
        (http_result,) = asyncio.run(_call_inspect_http(request, alice_h))
        assert not http_result.isError
        assert InspectAttemptResult.model_validate(http_result.structuredContent) == evidence
        reply = asyncio.run(_call_inspect_stdio(alice_h, request))
        assert not reply.isError
        assert reply.structuredContent and reply.structuredContent["type"] == rep_missing["run"]["type"]
        assert InspectAttemptResult.model_validate(reply.structuredContent) == evidence
        assert "predictions_download_url" not in str(reply.content)
        wrong_workspace = InspectAttemptInput(workspace_id=UUID(int=0), run_id=request.run_id)
        denied = asyncio.run(_call_inspect_stdio(alice_h, wrong_workspace))
        assert denied.isError and "Authentication required" in str(denied.content)
        assert denied.structuredContent is None
        sim.drop_prediction_keys.clear()

        # A later successful attempt must not change the diagnosis of an explicit historical ID.
        rerun = client.post(
            f"/api/workspaces/{ws_id}/evaluations/{request.task_id}/rerun", headers=alice_h
        ).json()
        assert len(rerun["attempts"]) == 2
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        historical = request.model_copy(update={"attempt_id": evidence.attempt_id})
        first = asyncio.run(_call_inspect_stdio(alice_h, historical))
        latest = asyncio.run(_call_inspect_stdio(alice_h, request))
        assert InspectAttemptResult.model_validate(first.structuredContent) == evidence
        current = InspectAttemptResult.model_validate(latest.structuredContent)
        assert current.attempt_number == 2 and current.status == "succeeded"
        assert str(current.attempt_id) == rerun["latest_attempt"]["id"]
        assert current.missing_sample_keys == []
        call["params"]["arguments"] = historical.model_dump(mode="json")
        assert "utt-002" in builtin.post("/mcp", headers=headers, json=call).text
        unchanged = client.get(f"/api/workspaces/{ws_id}/evaluations/{request.task_id}", headers=alice_h).json()
        assert len(unchanged["attempts"]) == 2

        # Held running workflow -> cancel + scheduled reconcile
        sim.hold_in_phase = "Running"
        run_cancel = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv["id"],
                "runner_version_id": rv["id"],
                "inputs": {},
            },
            headers=alice_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        assert asyncio.run(reconcile_evaluations_task()) >= 1
        cancelled = client.post(f"/api/workspaces/{ws_id}/evaluations/{run_cancel['id']}/cancel", headers=alice_h).json()
        assert cancelled["status"] == "cancelled"
        sim.hold_in_phase = None

        # A3: Queue a run for Alice, THEN revoke Alice's folder access BEFORE Worker dispatches to Argo!
        prev_submits = sim.submit_call_count
        run_queued = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv["id"],
                "runner_version_id": rv["id"],
                "inputs": {},
            },
            headers=alice_h,
        ).json()
        with get_session_factory(TEST_DATABASE_URL)() as db:
            pair = CompareRunsInput(
                workspace_id=UUID(ws_id), baseline_task_id=request.task_id, candidate_task_id=UUID(run_queued["id"]),
            )
            comparison = compare_runs(db, user_id=alice_id, request=pair)
            assert not comparison.comparable and comparison.metrics == []
            assert "both attempts must have succeeded" in comparison.differences
            other_run = InspectAttemptInput(
                workspace_id=UUID(ws_id), run_id=UUID(run_queued["id"]), attempt_id=evidence.attempt_id
            )
            with pytest.raises(EvaluationError):
                inspect_attempt(db, user_id=alice_id, request=other_run)
            with pytest.raises(EvaluationError):
                summarize_report(db, user_id=alice_id, request=other_run)
        client.delete(
            f"/api/workspaces/{ws_id}/dataset-folders/{env['folder_id']}/members/{env['alice_id']}",
            headers=admin_h,
        )
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        # Zero new Argo workflows submitted!
        with get_session_factory(TEST_DATABASE_URL)() as db:
            with pytest.raises(DatasetError):
                compare_runs(db, user_id=alice_id, request=pair)
        assert sim.submit_call_count == prev_submits

        # Admin inspects queued run -> failed cleanly with evaluations.access_revoked
        admin_view = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_queued['id']}", headers=admin_h).json()
        assert admin_view["status"] == "failed"
        assert admin_view["latest_attempt"]["error_code"] == "evaluations.access_revoked"

        assert not invoke_list_tasks({"workspace_id": ws_id, "type": "evaluation"}, lambda _: alice_id).items
        # A3: Alice can no longer list runs or view ANY historical report / re-issue download URLs (404)
        with get_session_factory(TEST_DATABASE_URL)() as db:
            with pytest.raises(DatasetError):
                summarize_report(db, user_id=alice_id, request=request)
            with pytest.raises(DatasetError):
                trace_version(db, user_id=alice_id, request=TraceVersionInput(
                    workspace_id=UUID(ws_id), version_id=UUID(env["test_ver_id"]),
                ))
            with pytest.raises(DatasetError):
                inspect_attempt(db, user_id=alice_id, request=request)
        removed = builtin.post("/mcp", headers=headers, json=call)
        assert removed.status_code == 200 and "utt-002" not in removed.text
        assert "resource unavailable" in removed.text
        oauth_denied, oauth_admin = asyncio.run(_call_inspect_http(
            historical, member, issuer.headers("owner"), settings=issuer.settings,
        ))
        assert oauth_denied.isError and oauth_denied.structuredContent is None
        assert "utt-002" not in str(oauth_denied.content)
        assert InspectAttemptResult.model_validate(oauth_admin.structuredContent) == evidence
        http_denied, http_admin = asyncio.run(_call_inspect_http(historical, alice_h, admin_h))
        assert not http_admin.isError
        assert InspectAttemptResult.model_validate(http_admin.structuredContent) == evidence
        assert http_denied.isError and http_denied.structuredContent is None
        assert "utt-002" not in str(http_denied.content)
        denied = asyncio.run(_call_inspect_stdio(alice_h, request))
        assert denied.isError and denied.structuredContent is None
        assert "utt-002" not in str(denied.content)
        assert client.get(f"/api/workspaces/{ws_id}/evaluations", headers=alice_h).json() == []
        assert client.get(f"/api/workspaces/{ws_id}/evaluations/{run_missing['id']}/report", headers=alice_h).status_code == 404


def test_websocket_live_argo_pipeline_dataset_version_list_and_trigger() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        ws_id, admin_h, alice_h = env["ws_id"], env["admin_h"], env["alice_h"]

        # 1. Dataset versions list API exposes only frozen 'test' versions (e.g. v2) for evaluation binding
        versions = client.get(
            f"/api/workspaces/{ws_id}/datasets/versions?purpose=test",
            headers=alice_h,
        )
        assert versions.status_code == 200, versions.text
        ver_list = versions.json()
        assert len(ver_list) == 1
        assert ver_list[0]["id"] == env["test_ver_id"]
        assert ver_list[0]["version_label"] == "v2"
        assert ver_list[0]["purpose"] == "test"

        # Register & publish Runner + Model
        runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "Live ASR"}, headers=admin_h).json()
        rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            json={
                "template_id": env["asr_tpl_id"],
                "workflow_template_name": "live-asr-v1",
                "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
            },
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions/{rv['id']}/publish", headers=admin_h)
        model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "Live Whisper"}, headers=admin_h).json()
        mv = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={"version_label": "v1-live", "source_type": "container_image", "image_digest": PINNED_MODEL_IMG},
            headers=admin_h,
        ).json()

        # 2. Create queued run bound to frozen test dataset version v2
        run = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": mv["id"],
                "runner_version_id": rv["id"],
                "inputs": {},
            },
            headers=alice_h,
        ).json()
        assert run["status"] == "queued"

        # 3. Connect WebSocket with auto_trigger=true -> receives live progressive DAG frames & pipeline_complete
        alice_token = alice_h["Authorization"].split(" ", 1)[1]
        frames: list[dict[str, Any]] = []
        with client.websocket_connect(
            f"/api/workspaces/{ws_id}/evaluations/{run['id']}/ws?auto_trigger=true&token={alice_token}"
        ) as ws:
            while True:
                msg = ws.receive_json()
                frames.append(msg)
                if msg["type"] == "pipeline_complete":
                    break

        assert len(frames) >= 4  # initial queued + progressive prepare/predict/score + final + complete
        assert frames[0]["type"] == "pipeline_snapshot"
        assert frames[0]["dataset_version_label"] == "v2"
        assert [n["name"] for n in frames[-1]["nodes"]] == ["prepare", "predict", "score"]
        assert frames[-1]["nodes"][1]["dependencies"] == ["prepare"]
        assert frames[-1]["nodes"][2]["dependencies"] == ["predict"]
        assert frames[-1]["status"] == "succeeded"

        # 4. Query outputs after pipeline completes
        report = client.get(f"/api/workspaces/{ws_id}/evaluations/{run['id']}/report", headers=alice_h).json()
        assert report["metrics"][0]["metric_key"] == "wer"
        assert len(report["predictions"]) == 2

        # 5. Revoking Alice's dataset folder access blocks WebSocket connection (A3)
        client.delete(
            f"/api/workspaces/{ws_id}/dataset-folders/{env['folder_id']}/members/{env['alice_id']}",
            headers=admin_h,
        )
        with pytest.raises(Exception):
            with client.websocket_connect(
                f"/api/workspaces/{ws_id}/evaluations/{run['id']}/ws?token={alice_token}"
            ) as ws:
                ws.receive_json()


def _publish_eval_inputs(
    client: TestClient, base: str, admin: dict[str, str], template_id: str,
) -> tuple[str, str]:
    runner = client.post(base + "/runners", headers=admin, json={"name": "Acceptance runner"}).json()
    rv_url = f"{base}/runners/{runner['id']}/versions"
    rv = client.post(rv_url, headers=admin, json={
        "template_id": template_id, "compatible_template_versions": [1],
        "workflow_template_name": "asr-benchmark-v1", "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
    }).json()
    assert client.post(f"{rv_url}/{rv['id']}/publish", headers=admin).status_code == 200
    model = client.post(base + "/models", headers=admin, json={"name": "Acceptance model"}).json()
    mv = client.post(f"{base}/models/{model['id']}/versions", headers=admin, json={
        "version_label": "v1", "source_type": "container_image", "image_digest": PINNED_MODEL_IMG,
    }).json()
    return rv["id"], mv["id"]


@pytest.mark.parametrize("count", [-1, 2, False, 0.5, "1", None])
def test_invalid_metric_sample_counts(count: object) -> None:
    alerts, metrics, _ = validate_evaluation_outputs(
        expected_sample_keys={"sample"},
        outputs_manifest={"schema_version": EVAL_OUTPUTS_SCHEMA_VERSION},
        metrics_raw=json.dumps({"metrics": [{"metric_key": "wer", "value": 0, "valid_sample_count": count}]}).encode(),
        predictions_raw=b'{"sample_key":"sample","prediction":{}}',
    )
    assert not metrics
    assert [a["code"] for a in alerts] == ["eval.alert.metric_malformed"]


@pytest.mark.parametrize("key", ["wer", "  ", None, "x" * 129])
def test_duplicate_or_invalid_metric_key_is_rejected_before_storage(key: object) -> None:
    valid = {"metric_key": "wer", "value": 0}
    alerts, metrics, _ = validate_evaluation_outputs(
        expected_sample_keys={"sample"},
        outputs_manifest={"schema_version": EVAL_OUTPUTS_SCHEMA_VERSION},
        metrics_raw=json.dumps({"metrics": [valid, {"metric_key": key, "value": 1}]}).encode(),
        predictions_raw=b'{"sample_key":"sample","prediction":{}}',
    )
    assert metrics == [valid]
    assert [a["code"] for a in alerts] == ["eval.alert.metric_malformed"]


def test_comparison_rejects_truncated_metrics_but_accepts_complete_reports() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        admin, ws = env["admin_h"], env["ws_id"]
        base = f"/api/workspaces/{ws}"
        runner, model = _publish_eval_inputs(client, base, admin, env["asr_tpl_id"])
        url = base + "/evaluations"
        body = {"runner_version_id": runner, "model_version_id": model, "dataset_version_id": env["test_ver_id"], "inputs": {}}
        left, right = [client.post(url, headers=admin, json=body).json() for _ in range(2)]
        assert asyncio.run(dispatch_pending_outbox_task()) == 2
        pair = CompareRunsInput(workspace_id=UUID(ws), baseline_task_id=UUID(left["id"]), candidate_task_id=UUID(right["id"]))
        # Each run starts with one WER metric. Only MCP limits its result to 100 entries.
        for start, total in ((1, 100), (100, 101)):
            with get_session_factory(TEST_DATABASE_URL)() as db:
                db.add_all([
                    EvaluationMetric(
                        workspace_id=pair.workspace_id, run_id=UUID(run["id"]), attempt_id=UUID(run["latest_attempt"]["id"]),
                        metric_key=f"extra-{index}", value=0.1, valid_sample_count=2,
                    )
                    for run in (left, right) for index in range(start, total)
                ])
                db.commit()
                result = compare_runs(db, user_id=env["admin_id"], request=pair)
            if total == 100:
                assert result.comparable and len(result.metrics) == 100
            else:
                assert not result.comparable and not result.metrics
                assert "too many metrics to compare" in result.differences
            rest = client.get(url + "/compare", headers=admin, params={
                "left_run_id": left["id"], "right_run_id": right["id"],
            }).json()
            assert len(rest["left"]["metrics"]) == len(rest["right"]["metrics"]) == total
            assert rest["comparable"], rest["differences"]


def test_comparison_requires_success_and_preserves_zero_valid_samples() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        admin, ws = env["admin_h"], env["ws_id"]
        base = f"/api/workspaces/{ws}"
        runner, model = _publish_eval_inputs(client, base, admin, env["asr_tpl_id"])
        url = base + "/evaluations"
        body = {"runner_version_id": runner, "model_version_id": model, "dataset_version_id": env["test_ver_id"], "inputs": {}}
        left, right = [client.post(url, headers=admin, json=body).json() for _ in range(2)]

        def assert_rejected(reason: str) -> None:
            rest = client.get(url + "/compare", headers=admin, params={
                "left_run_id": left["id"], "right_run_id": right["id"],
            }).json()
            with get_session_factory(TEST_DATABASE_URL)() as db:
                result = compare_runs(db, user_id=env["admin_id"], request=CompareRunsInput(
                    workspace_id=UUID(ws), baseline_task_id=UUID(left["id"]), candidate_task_id=UUID(right["id"]),
                ))
            assert not rest["comparable"] and not result.comparable and not result.metrics
            assert reason in result.differences == rest["differences"]

        assert_rejected("both attempts must have succeeded")
        sim = get_local_argo_simulator()
        sim.hold_in_phase = "Running"
        assert asyncio.run(dispatch_pending_outbox_task()) == 2
        store = get_object_storage()
        for task, expected in ((left, 0), (right, 2)):
            attempt = task["latest_attempt"]
            state = sim.get_workflow(attempt["argo_namespace"], attempt["argo_workflow_name"])
            assert state is not None
            args = {p["name"]: p["value"] for p in state.manifest["spec"]["arguments"]["parameters"]}
            sim._execute_pipeline(state, args)
            prefix = args["output_prefix"].removeprefix(f"s3://{store.bucket}/").rstrip("/")
            metrics_key, manifest_key = prefix + "/metrics.json", prefix + "/outputs_manifest.json"
            metrics = json.loads(store.get_object(metrics_key)[0])
            if expected == 0:
                metrics["metrics"][0]["valid_sample_count"] = 0
            else:
                del metrics["metrics"][0]["valid_sample_count"]
            data = json.dumps(metrics).encode()
            manifest = json.loads(store.get_object(manifest_key)[0])
            manifest["metrics_sha256"] = hashlib.sha256(data).hexdigest()
            store.put_object(metrics_key, data, "application/json")
            store.put_object(manifest_key, json.dumps(manifest).encode(), "application/json")
            with get_session_factory(TEST_DATABASE_URL)() as db:
                reconcile_evaluation_attempt(db, UUID(attempt["id"]))
            report = client.get(f"{url}/{task['id']}/report", headers=admin).json()
            assert report["attempt"]["status"] == "succeeded"
            assert report["metrics"][0]["valid_sample_count"] == expected
        assert_rejected("missing metrics or valid samples")
        assert_rejected("valid sample counts differ")


def test_dataset_answer_reacceptance_freezes_exports_and_evaluation_inputs() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        admin, editor = env["admin_h"], env["alice_h"]
        base = f"/api/workspaces/{env['ws_id']}"
        dataset = f"{base}/datasets/{env['dataset_id']}"
        first, second = sorted(client.get(dataset + "/items", headers=admin).json(), key=lambda x: x["stable_sample_key"])
        item = dataset + "/items/" + first["source_item_id"]
        original = first["annotation_payload"]
        final = {"transcript": "hello corrected cedar"}

        def save(payload: dict[str, object], version: int, headers: dict[str, str], key: str) -> None:
            result = client.put(item + "/draft", headers=headers, json={
                "payload": payload, "expected_version": version, "baseline_revision_id": first["accepted_revision_id"],
                "request_id": key,
            })
            assert result.status_code == 200, result.text

        def review_token() -> str:
            return client.get(item, headers=admin).json()["review"]["draft_version_id"]

        # A no-op carries the existing acceptance. Its author cannot approve a later change of their own.
        save(original, 0, admin, "unchanged")
        assert client.post(dataset + "/versions", headers=admin, json={"purpose": "test"}).status_code == 201
        save({"transcript": "uncorrected candidate"}, 1, admin, "first-edit")
        token = review_token()
        approval = {"draft_version_id": token, "approved": True}
        for headers in [admin, editor]:
            assert client.post(item + "/review", headers=headers, json=approval).status_code == 403
        for invalid in [{}, {**approval, "approved": "true"}, {**approval, "extra": 1},
                        {**approval, "approved": False, "reason": "  "}]:
            assert client.post(item + "/review", headers=admin, json=invalid).status_code == 422

        save({"transcript": "second candidate"}, 2, editor, "second-edit")
        assert client.post(item + "/review", headers=admin, json=approval).status_code == 409
        token = review_token()
        refusal = {"draft_version_id": token, "approved": False, "reason": "Please correct the last word."}
        for _ in range(2):
            assert client.post(item + "/review", headers=admin, json=refusal).status_code == 200
        save({"transcript": "second candidate"}, 3, admin, "unchanged-return")
        assert review_token() == token
        assert client.get(item, headers=editor).json()["review"]["return_reason"] == refusal["reason"]
        blocked = client.post(dataset + "/versions", headers=admin, json={"purpose": "test"})
        assert blocked.status_code == 409
        assert blocked.json()["details"] == [{"source_item_id": first["source_item_id"],
                                              "stable_sample_key": first["stable_sample_key"],
                                              "return_reason": refusal["reason"]}]
        subset = client.post(dataset + "/versions", headers=admin, json={
            "purpose": "test", "source_item_ids": [second["source_item_id"]],
        })
        assert subset.status_code == 201, subset.text
        save({}, 3, editor, "invalid-answer")
        invalid_answer = client.post(item + "/review", headers=admin, json={"draft_version_id": review_token(), "approved": True})
        assert invalid_answer.status_code == 422
        assert client.post(dataset + "/versions", headers=admin, json={"purpose": "test"}).status_code == 409

        save(final, 4, editor, "corrected")
        decision = {"draft_version_id": review_token(), "approved": True}
        accepted = client.post(item + "/review", headers=admin, json=decision)
        assert accepted.status_code == 200, accepted.text
        revision_id = accepted.json()["revision_id"]
        assert revision_id and revision_id != first["accepted_revision_id"]
        assert client.post(item + "/review", headers=admin, json=decision).json() == accepted.json()
        stale = client.put(item + "/draft", headers=editor, json={
            "payload": original, "expected_version": 0, "request_id": "old-tab",
            "baseline_revision_id": first["accepted_revision_id"],
        })
        assert stale.status_code == 409
        published = client.post(dataset + "/versions", headers=admin, json={
            "purpose": "test", "parent_version_id": env["test_ver_id"],
        })
        assert published.status_code == 201, published.text
        new = published.json()
        assert new["manifest_digest"] != env["test_manifest_digest"]
        member = next(m for m in new["members"] if m["source_item_id"] == first["source_item_id"])
        assert member["accepted_revision_id"] == revision_id
        assert member["previous_revision_id"] == first["accepted_revision_id"]
        later = client.put(item + "/draft", headers=editor, json={
            "payload": {"transcript": "still pending"}, "expected_version": 0,
            "request_id": "next-round", "baseline_revision_id": revision_id,
        })
        assert later.status_code == 200
        assert client.post(dataset + "/versions", headers=admin, json={"purpose": "test"}).status_code == 409

        runner_id, model_id = _publish_eval_inputs(client, base, admin, env["asr_tpl_id"])
        task_ids: list[str] = []
        for version_id, expected, rid, digest in [
            (env["test_ver_id"], original, first["accepted_revision_id"], env["test_manifest_digest"]),
            (new["id"], final, revision_id, new["manifest_digest"]),
        ]:
            frozen = client.get(item, headers=admin, params={"version_id": version_id}).json()
            assert (frozen["annotation_payload"], frozen["accepted_revision_id"], frozen["review"]) == (expected, rid, None)
            export = client.post(base + "/exports", headers=admin, json={
                "dataset_version_id": version_id, "recipe_name": "Acceptance CSV", "export_format": "csv",
                "field_mapping": {"sample": "sample_key", "answer": "annotation.transcript"},
            })
            assert export.status_code == 201, export.text
            artifact = client.get(f"{base}/exports/{export.json()['id']}", headers=admin).json()
            assert artifact["manifest_digest"] == digest
            with zipfile.ZipFile(io.BytesIO(client.get(artifact["download_url"]).content)) as archive:
                filename = next(n for n in archive.namelist() if n.endswith(".csv"))
                exported = {r["sample"]: r["answer"] for r in csv.DictReader(io.StringIO(archive.read(filename).decode()))}
                assert exported[first["stable_sample_key"]] == expected["transcript"]
            run = client.post(base + "/evaluations", headers=admin, json={
                "dataset_version_id": version_id, "model_version_id": model_id, "runner_version_id": runner_id, "inputs": {},
            })
            assert run.status_code == 201, run.text
            key = f"workspaces/{env['ws_id']}/evaluations/{run.json()['id']}/input.json"
            manifest = json.loads(get_object_storage().get_object(key)[0])
            sample = next(s for s in manifest["samples"] if s["sample_key"] == first["stable_sample_key"])
            assert (manifest["manifest_digest"], sample["annotation"], sample["accepted_revision_id"]) == (digest, expected, rid)
            task_ids.append(run.json()["id"])
            assert asyncio.run(dispatch_pending_outbox_task()) == 1
            report = client.get(f"{base}/evaluations/{run.json()['id']}/report", headers=admin).json()
            assert report["attempt"]["status"] == "succeeded"
            prediction = next(p for p in report["predictions"] if p["stable_sample_key"] == first["stable_sample_key"])
            assert (prediction["reference_payload"], prediction["accepted_revision_id"]) == (expected, rid)

        comparison = client.get(base + "/evaluations/compare", headers=admin, params={
            "left_run_id": task_ids[0], "right_run_id": task_ids[1],
        }).json()
        assert not comparison["comparable"] and any("manifest_digest" in d for d in comparison["differences"])

        # Two clients retry the older version simultaneously. Only one attempt and job may be created.
        path = f"{base}/evaluations/{task_ids[0]}"
        start = Barrier(2, timeout=5)

        def rerun() -> int:
            start.wait()
            return client.post(path + "/rerun", headers=admin).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(rerun) for _ in range(2)]
            assert sorted(f.result() for f in futures) == [200, 409]
        task = client.get(path, headers=admin).json()
        assert [a["attempt_number"] for a in task["attempts"]] == [1, 2]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            jobs = db.scalars(select(OutboxEvent).join(BackgroundJob).where(
                BackgroundJob.subject_id == task["latest_attempt"]["id"],
            )).all()
            assert len(jobs) == 1
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        for attempt in task["attempts"]:
            history = client.get(path + "/report", headers=admin, params={"attempt_id": attempt["id"]}).json()
            assert history["attempt"]["status"] == "succeeded"
            prediction = next(p for p in history["predictions"] if p["stable_sample_key"] == first["stable_sample_key"])
            assert (prediction["reference_payload"], prediction["accepted_revision_id"]) == (original, first["accepted_revision_id"])


def test_publication_waits_for_a_concurrent_first_draft_save() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        dataset = f"/api/workspaces/{env['ws_id']}/datasets/{env['dataset_id']}"
        item = client.get(dataset + "/items", headers=env["admin_h"]).json()[0]
        engine = client.app.state.engine
        draft_inserted, publication_lock, allow_commit = Event(), Event(), Event()

        def hold_draft_transaction(
            conn: Connection, cursor: object, statement: str, parameters: object,
            context: ExecutionContext, executemany: bool,
        ) -> None:
            if statement.startswith("INSERT INTO draft_versions"):
                draft_inserted.set()
                assert allow_commit.wait(timeout=10)
            elif draft_inserted.is_set() and "FROM datasets" in statement and "FOR UPDATE" in statement:
                publication_lock.set()

        event.listen(engine, "before_cursor_execute", hold_draft_transaction)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                saving = pool.submit(client.put, dataset + "/items/" + item["source_item_id"] + "/draft",
                                     headers=env["alice_h"], json={"payload": {"transcript": "concurrent edit"},
                                     "expected_version": 0, "request_id": "concurrent-save"})
                try:
                    assert draft_inserted.wait(timeout=5)
                    publishing = pool.submit(client.post, dataset + "/versions",
                                             headers=env["admin_h"], json={"purpose": "test"})
                    assert publication_lock.wait(timeout=5)
                finally:
                    allow_commit.set()
                assert saving.result().status_code == 200
                assert publishing.result().status_code == 409
        finally:
            event.remove(engine, "before_cursor_execute", hold_draft_transaction)


async def _exercise_catalog(user: UUID, ws: str, first: str, second: str, changed: str, old: str) -> None:
    server = create_server(lambda _: user, tools=READ_ONLY_TOOLS)
    async with create_connected_server_and_client_session(server) as client:
        assert {tool.name for tool in (await client.list_tools()).tools} == {
            "list_workspaces", "list_workflow_tasks", "inspect_attempt", "summarize_report",
            "trace_version", "compare_runs",
        }
        workspaces = (await client.call_tool("list_workspaces", {})).structuredContent
        assert workspaces and [w["workspace_id"] for w in workspaces["items"]] == [ws]
        tasks = (await client.call_tool("list_workflow_tasks", {"workspace_id": ws, "type": "evaluation"})).structuredContent
        assert tasks and tasks["items"][-1]["task_id"] == first
        args = {"workspace_id": ws, "task_id": first, "attempt_id": old}
        diagnosis = (await client.call_tool("inspect_attempt", args)).structuredContent
        assert diagnosis and diagnosis["attempt_number"] == 1
        report = (await client.call_tool("summarize_report", args)).structuredContent
        assert report and report["attempt_id"] == old and report["coverage"] == 1
        assert report["metrics"][0]["value"] == 0 and report["anomaly_count"] == 0
        assert "payload" not in str(report) and "download" not in str(report)
        trace = (await client.call_tool("trace_version", {
            "workspace_id": ws, "version_id": report["dataset_version_id"],
        })).structuredContent
        assert trace and trace["member_count"] == 2 and trace["sources"] is None
        ids = {"workspace_id": ws, "baseline_task_id": first, "candidate_task_id": second}
        result = (await client.call_tool("compare_runs", ids)).structuredContent
        assert result and result["comparable"] and result["metrics"][0]["change"] == "regressed"
        assert result["baseline_attempt_id"] == tasks["items"][-1]["latest_attempt_id"]
        mismatch = (await client.call_tool("compare_runs", ids | {"candidate_task_id": changed})).structuredContent
        assert mismatch and not mismatch["comparable"] and mismatch["changed_inputs"] == ["language"]
        assert mismatch["metrics"] == []
        for candidate in (first, str(UUID(int=0))):
            error = await client.call_tool("compare_runs", ids | {"candidate_task_id": candidate})
            assert error.isError and error.structuredContent is None


def _verify_large_report(user: UUID, request: InspectAttemptInput) -> None:
    # The session rolls back this synthetic expansion of the two-sample fixture.
    with get_session_factory(TEST_DATABASE_URL)() as db:
        task = db.get(EvaluationTask, request.task_id)
        assert task and task.latest_attempt_id
        member = db.scalar(select(VersionMember).where(VersionMember.version_id == task.dataset_version_id))
        assert member
        original = db.get(SourceItem, member.source_item_id)
        assert original
        sources = [
            SourceItem(workspace_id=request.workspace_id, batch_id=original.batch_id, stable_sample_key=f"extra-{i:04}",
                       template_version_id=member.template_version_id, input_artifact_digest=member.input_artifact_digest)
            for i in range(998)
        ]
        db.add_all(sources)
        db.flush()
        revisions = [AnnotationRevision(workspace_id=request.workspace_id, source_item_id=row.id,
                                        template_version_id=row.template_version_id) for row in sources]
        db.add_all(revisions)
        db.flush()
        for source, revision in zip(sources, revisions, strict=True):
            db.add(VersionMember(
                version_id=task.dataset_version_id, source_item_id=source.id, stable_sample_key=source.stable_sample_key,
                accepted_revision_id=revision.id, template_version_id=source.template_version_id,
                input_artifact_digest=source.input_artifact_digest, sample_digest=member.sample_digest,
            ))
            db.add(EvaluationPrediction(
                workspace_id=request.workspace_id, run_id=task.id, attempt_id=task.latest_attempt_id,
                source_item_id=source.id, stable_sample_key=source.stable_sample_key,
                accepted_revision_id=revision.id, is_empty_prediction=True, reference_payload={"private": "redact"},
            ))
        db.flush()
        report = summarize_report(db, user_id=user, request=request)
        assert report.expected_count == 1000 and report.predicted_count == 2 and report.coverage == 0.002
        assert report.anomaly_count == 998 and len(report.anomaly_keys) == 10
        assert "private" not in report.model_dump_json()

        original_version = db.get(DatasetVersion, task.dataset_version_id)
        assert original_version
        empty = DatasetVersion(
            workspace_id=request.workspace_id, dataset_id=original_version.dataset_id,
            version_number=999, purpose=original_version.purpose, template_id=original_version.template_id,
            manifest_digest="0" * 64,
        )
        db.add(empty)
        db.flush()
        task.dataset_version_id = empty.id
        db.flush()
        empty_report = summarize_report(db, user_id=user, request=request)
        assert empty_report.expected_count == 0 and empty_report.coverage is None


def test_workspace_discovery_pagination_and_membership_revocation() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        user = UUID(env["alice_id"])
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert not list_workspaces(db, user_id=UUID(int=0), request=PageInput()).items
            duplicate = Workspace(slug="duplicate", name="ASR Eval")
            db.add(duplicate)
            db.flush()
            grant = WorkspaceMember(user_id=user, workspace_id=duplicate.id)
            db.add(grant)
            db.flush()
            first = list_workspaces(db, user_id=user, request=PageInput(limit=1))
            assert first.next_offset == 1
            second = list_workspaces(db, user_id=user, request=PageInput(limit=1, offset=first.next_offset))
            assert second.next_offset is None
            assert {row.slug for row in first.items + second.items} == {"duplicate", "asr-eval"}
            db.delete(grant)
            db.flush()
            assert [w.slug for w in list_workspaces(db, user_id=user, request=PageInput()).items] == ["asr-eval"]


def test_mcp_http_rechecks_cli_session_after_logout() -> None:
    application = create_app(replace(get_settings(), mcp=MCPSettings(http_enabled=True)))
    with TestClient(application, base_url="http://127.0.0.1", client=("127.0.0.1", 1234)) as client:
        env = _setup_asr_eval_fixture(client)
        headers = {**env["alice_h"], "Accept": "application/json, text/event-stream"}
        message = {"method": "tools/list", "id": 1, "jsonrpc": "2.0"}
        assert client.post("/mcp", headers=headers, json=message).status_code == 200
        assert client.post("/api/auth/logout", headers=env["alice_h"]).status_code == 204
        denied = client.post("/mcp", headers=headers, json=message)
        assert denied.status_code == 401 and "inspect_attempt" not in denied.text


def test_oauth_rechecks_local_account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
    uid = UUID(env["alice_id"])
    issuer = LocalIssuer(tmp_path / "oauth.json", monkeypatch, {"member": uid, "missing": UUID(int=1)})
    application = create_app(replace(get_settings(), mcp=issuer.settings))
    with TestClient(application, base_url=BASE, client=LOCAL) as client:
        headers = issuer.headers("member")
        assert client.post("/mcp", headers=headers, json=LIST).status_code == 200
        assert client.post("/mcp", headers=env["alice_h"], json=LIST).status_code == 401
        assert client.post("/mcp", headers=issuer.headers("missing"), json=LIST).status_code == 403
        with get_session_factory(TEST_DATABASE_URL)() as db:
            user = db.get(User, uid)
            assert user
            user.is_active = False
            db.commit()
        assert client.post("/mcp", headers=headers, json=LIST).status_code == 403
