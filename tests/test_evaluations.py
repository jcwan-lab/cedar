import asyncio
import csv
import io
import zipfile
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import json
import os
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Connection, ExecutionContext

from apps.api.core.argo import get_local_argo_simulator
from apps.api.core.storage import get_object_storage
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import app
from apps.api.services.access import bootstrap_platform_admin
from apps.api.services.evaluation import submit_evaluation_attempt
from apps.api.workers.scheduled.evaluations import reconcile_evaluations_task
from apps.api.workers.scheduled.maintenance import dispatch_pending_outbox_task
from apps.cli import __main__ as cli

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
                "TRUNCATE TABLE evaluation_predictions, evaluation_metrics, evaluation_attempts, "
                "evaluation_runs, model_versions, models, runner_versions, runners, "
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


def _login_cli(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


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
        json={"username": "alice", "password": "AlicePass123!"},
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
    alice_h = _login_cli(client, "alice", "AlicePass123!")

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
    with TestClient(app) as client:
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
        assert len(rerun["attempts"]) == 2
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        rep_a1 = client.get(
            f"/api/workspaces/{ws_id}/evaluations/{run1['id']}/report?attempt_id={attempt1_id}",
            headers=alice_h,
        ).json()
        assert rep_a1["attempt"]["attempt_number"] == 1
        assert rep_a1["attempt"]["status"] == "succeeded"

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


def test_e4_missing_prediction_alert_and_a3_live_revocation_and_cancel() -> None:
    with TestClient(app) as client:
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
        assert rep_missing["run"]["status"] == "failed"
        assert rep_missing["attempt"]["error_code"] == "evaluations.outputs_invalid"
        assert any(
            al["code"] == "eval.alert.missing_prediction" and al["sample_key"] == "utt-002"
            for al in rep_missing["attempt"]["alerts"]
        )
        sim.drop_prediction_keys.clear()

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
        client.delete(
            f"/api/workspaces/{ws_id}/dataset-folders/{env['folder_id']}/members/{env['alice_id']}",
            headers=admin_h,
        )
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        # Zero new Argo workflows submitted!
        assert sim.submit_call_count == prev_submits

        # Admin inspects queued run -> failed cleanly with evaluations.access_revoked
        admin_view = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_queued['id']}", headers=admin_h).json()
        assert admin_view["status"] == "failed"
        assert admin_view["latest_attempt"]["error_code"] == "evaluations.access_revoked"

        # A3: Alice can no longer list runs or view ANY historical report / re-issue download URLs (404)
        assert client.get(f"/api/workspaces/{ws_id}/evaluations", headers=alice_h).json() == []
        assert client.get(f"/api/workspaces/{ws_id}/evaluations/{run_missing['id']}/report", headers=alice_h).status_code == 404


def test_websocket_live_argo_pipeline_dataset_version_list_and_trigger() -> None:
    with TestClient(app) as client:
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


def test_dataset_answer_reacceptance_freezes_exports_and_evaluation_inputs() -> None:
    with TestClient(app) as client:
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

        runner = client.post(base + "/runners", headers=admin, json={"name": "Acceptance runner"}).json()
        rv_url = f"{base}/runners/{runner['id']}/versions"
        rv = client.post(rv_url, headers=admin, json={
            "template_id": env["asr_tpl_id"], "compatible_template_versions": [1],
            "workflow_template_name": "asr-benchmark-v1", "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
        }).json()
        assert client.post(f"{rv_url}/{rv['id']}/publish", headers=admin).status_code == 200
        model = client.post(base + "/models", headers=admin, json={"name": "Acceptance model"}).json()
        mv = client.post(f"{base}/models/{model['id']}/versions", headers=admin, json={
            "version_label": "v1", "source_type": "container_image", "image_digest": PINNED_MODEL_IMG,
        }).json()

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
                "dataset_version_id": version_id, "model_version_id": mv["id"], "runner_version_id": rv["id"], "inputs": {},
            })
            assert run.status_code == 201, run.text
            key = f"workspaces/{env['ws_id']}/evaluations/{run.json()['id']}/input.json"
            manifest = json.loads(get_object_storage().get_object(key)[0])
            sample = next(s for s in manifest["samples"] if s["sample_key"] == first["stable_sample_key"])
            assert (manifest["manifest_digest"], sample["annotation"], sample["accepted_revision_id"]) == (digest, expected, rid)


def test_publication_waits_for_a_concurrent_first_draft_save() -> None:
    with TestClient(app) as client:
        env = _setup_asr_eval_fixture(client)
        dataset = f"/api/workspaces/{env['ws_id']}/datasets/{env['dataset_id']}"
        item = client.get(dataset + "/items", headers=env["admin_h"]).json()[0]
        engine = get_engine(None)  # Same pool used by the HTTP session dependency.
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
