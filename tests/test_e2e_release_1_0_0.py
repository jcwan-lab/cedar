"""Release 1.0.0 End-to-End Walkthrough (delivery.md): 4 Customer Service Dialogues + ASR Native Argo + Bilingual L1-L3."""

import asyncio
from collections.abc import Generator
import copy
import hashlib
import json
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
from packages.contracts.templates import BUILTIN_DIALOGUE_TEMPLATE_ID, BUILTIN_DIALOGUE_VERSION_V1_ID

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "harness" / "plan" / "release_1.0.0" / "fixtures"
GOLDEN_BRANCHES = FIXTURES / "dialogue-branches.json"
GOLDEN_EXCHANGE_SAMPLES = FIXTURES / "dialogue-exchange" / "samples.jsonl"

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)

PINNED_DLG_IMG = "registry.example.com/cedar/dialogue-eval@sha256:" + ("1" * 64)
PINNED_ASR_IMG = "registry.example.com/cedar/asr-eval@sha256:" + ("2" * 64)
PINNED_MODEL_DIGEST = "registry.example.com/cedar/model-v1@sha256:" + ("3" * 64)


def _make_wft(name: str, image: str) -> dict[str, Any]:
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "WorkflowTemplate",
        "metadata": {"name": name},
        "spec": {
            "entrypoint": "dag",
            "arguments": {"parameters": [{"name": "run_manifest_uri"}, {"name": "output_prefix"}]},
            "templates": [
                {"name": "prepare", "container": {"image": image, "command": ["python", "-m", "prepare"]}},
                {"name": "predict", "container": {"image": image, "command": ["python", "-m", "predict"]}},
                {"name": "score", "container": {"image": image, "command": ["python", "-m", "score"]}},
            ],
        },
    }


@pytest.fixture(autouse=True)
def clean_e2e_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None, None, None]:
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


def test_release_1_0_0_e2e_four_customer_service_dialogues_and_asr_walkthrough() -> None:
    golden_graph = json.loads(GOLDEN_BRANCHES.read_text(encoding="utf-8"))
    exchange_rows = [
        json.loads(line) for line in GOLDEN_EXCHANGE_SAMPLES.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    tool_graph = exchange_rows[1]["annotation"]["graph"]

    with TestClient(create_app()) as client:
        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
        finally:
            session.close()

        admin_h = _login(client, "admin", "AdminPass123!")
        ws = client.post("/api/admin/workspaces", json={"slug": "cedar-prod", "name": "Customer Ops"}, headers=admin_h).json()
        ws_id = ws["id"]
        client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": str(admin.id), "is_workspace_admin": True}, headers=admin_h)

        # Create separate annotator & reviewer to validate real return -> rework -> approve without self-review
        ann_user = client.post("/api/admin/users", json={"username": "ann_e2e", "password": "AnnPass123!"}, headers=admin_h).json()
        rev_user = client.post("/api/admin/users", json={"username": "rev_e2e", "password": "RevPass123!"}, headers=admin_h).json()
        for u in (ann_user, rev_user):
            client.put(f"/api/workspaces/{ws_id}/members", json={"user_id": u["id"], "is_workspace_admin": False}, headers=admin_h)
            client.put(
                f"/api/workspaces/{ws_id}/members/{u['id']}/modules",
                json={"modules": ["projects", "templates", "datasets", "exports", "evaluations"]},
                headers=admin_h,
            )
        ann_h = _login(client, "ann_e2e", "AnnPass123!")
        rev_h = _login(client, "rev_e2e", "RevPass123!")

        # =====================================================================
        # PART 1: Four Customer Service Dialogues (2 batches, 1 broken port fix)
        # =====================================================================
        cs_proj = client.post(
            f"/api/workspaces/{ws_id}/projects",
            json={"name": "客服对话质检项目"},
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/projects/{cs_proj['id']}/roles/members", json={"user_id": ann_user["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{cs_proj['id']}/roles/members", json={"user_id": rev_user["id"], "role": "reviewer"}, headers=admin_h)

        def _make_dlg_batch(name: str) -> tuple[str, str, str]:
            b = client.post(
                f"/api/workspaces/{ws_id}/projects/{cs_proj['id']}/batches",
                json={"name": name, "template_version_id": str(BUILTIN_DIALOGUE_VERSION_V1_ID)},
                headers=admin_h,
            ).json()
            st = client.post(
                f"/api/workspaces/{ws_id}/batches/{b['id']}/steps",
                json={
                    "steps": [
                        {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                        {"name": "Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": False},
                    ]
                },
                headers=admin_h,
            ).json()
            return b["id"], st[0]["id"], st[1]["id"]

        b1_id, b1_ann_step, b1_rev_step = _make_dlg_batch("CS Batch 1")
        b2_id, b2_ann_step, b2_rev_step = _make_dlg_batch("CS Batch 2")

        # Step 1a: Batch 1 contains 1 golden graph + 1 intentionally missing-port graph -> rejected with exact code
        broken_graph = copy.deepcopy(golden_graph)
        broken_graph["edges"][0]["target_port"] = "in:missing"
        b1_bad_jsonl = "\n".join(
            [
                json.dumps({"sample_key": "cs-001", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": golden_graph}}),
                json.dumps({"sample_key": "cs-002", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": broken_graph}}),
            ]
        )
        bad_imp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{b1_id}/import-package",
            json={"mode": "full_package", "content": b1_bad_jsonl},
            headers=admin_h,
        )
        assert bad_imp.status_code == 422
        assert any(d["code"] == "dialogue.invalid_port" for d in bad_imp.json()["details"])

        # Step 1b: Fix missing port -> import 2 dialogues into Batch 1 and 2 dialogues into Batch 2
        b1_good_jsonl = "\n".join(
            [
                json.dumps({"sample_key": "cs-001", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": golden_graph}}),
                json.dumps({"sample_key": "cs-002", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": tool_graph}}),
            ]
        )
        b2_good_jsonl = "\n".join(
            [
                json.dumps({"sample_key": "cs-003", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": golden_graph}}),
                json.dumps({"sample_key": "cs-004", "template_id": "builtin.dialogue", "template_version": "1", "input": {}, "annotation": {"graph": tool_graph}}),
            ]
        )
        assert client.post(f"/api/workspaces/{ws_id}/dialogue/batches/{b1_id}/import-package", json={"mode": "full_package", "content": b1_good_jsonl}, headers=admin_h).status_code == 201
        assert client.post(f"/api/workspaces/{ws_id}/dialogue/batches/{b2_id}/import-package", json={"mode": "full_package", "content": b2_good_jsonl}, headers=admin_h).status_code == 201

        # Step 2: Run full return -> rework -> final approve on cs-001, and approve all 4 dialogues
        accepted_dlg_revs: dict[str, str] = {}
        saw_rework_reason = False
        returned_cs1_once = False
        seq = 0
        for bid, astep, rstep in ((b1_id, b1_ann_step, b1_rev_step), (b2_id, b2_ann_step, b2_rev_step)):
            while True:
                claim_resp = client.post(
                    f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                    json={"step_id": astep, "idempotency_key": f"e2e-ca-{seq}"},
                    headers=ann_h,
                )
                seq += 1
                if claim_resp.status_code == 204 or not claim_resp.json().get("attempts"):
                    break
                ca = claim_resp.json()["attempts"][0]
                skey = ca["stable_sample_key"]
                if skey == "cs-001" and ca["round"] == 2:
                    assert ca["return_reason"] == "请核对退款分支话术"
                    saw_rework_reason = True

                graph_payload = ca["input_revision_payload"]
                client.post(
                    f"/api/workspaces/{ws_id}/attempts/{ca['id']}/submit",
                    json={"payload": graph_payload, "lease_generation": ca["lease_generation"], "idempotency_key": f"e2e-sa-{seq}"},
                    headers=ann_h,
                )

                cr = client.post(
                    f"/api/workspaces/{ws_id}/batches/{bid}/claims/next",
                    json={"step_id": rstep, "idempotency_key": f"e2e-cr-{seq}"},
                    headers=rev_h,
                ).json()["attempts"][0]

                if skey == "cs-001" and not returned_cs1_once:
                    returned_cs1_once = True
                    ret = client.post(
                        f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
                        json={
                            "approved": False,
                            "return_to_step_id": astep,
                            "return_reason": "请核对退款分支话术",
                            "lease_generation": cr["lease_generation"],
                            "idempotency_key": "e2e-ret-1",
                        },
                        headers=rev_h,
                    )
                    assert ret.status_code == 200
                    continue

                ok = client.post(
                    f"/api/workspaces/{ws_id}/attempts/{cr['id']}/review",
                    json={"approved": True, "lease_generation": cr["lease_generation"], "idempotency_key": f"e2e-ok-{seq}"},
                    headers=rev_h,
                )
                assert ok.status_code == 200
                accepted_dlg_revs[skey] = cr["input_revision_id"]

        assert saw_rework_reason is True
        assert set(accepted_dlg_revs.keys()) == {"cs-001", "cs-002", "cs-003", "cs-004"}

        # Step 3: Regress into Dialogue dataset, split train (cs-001, cs-002) & test (cs-003, cs-004)
        folder = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "客服语料库"}, headers=admin_h).json()
        client.post(f"/api/workspaces/{ws_id}/dataset-folders/{folder['id']}/members", json={"user_id": rev_user["id"]}, headers=admin_h)
        dlg_ds = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": str(BUILTIN_DIALOGUE_TEMPLATE_ID), "name": "Customer Service Dialogues"},
            headers=admin_h,
        ).json()
        members = client.post(
            f"/api/workspaces/{ws_id}/datasets/{dlg_ds['id']}/regress",
            json={"accepted_revision_ids": list(accepted_dlg_revs.values()), "idempotency_key": "e2e-dlg-reg"},
            headers=admin_h,
        ).json()
        src_by_key = {m["stable_sample_key"]: m["source_item_id"] for m in members}

        dlg_train = client.post(
            f"/api/workspaces/{ws_id}/datasets/{dlg_ds['id']}/versions",
            json={"purpose": "train", "split_batch_id": "cs-split-1", "source_item_ids": [src_by_key["cs-001"], src_by_key["cs-002"]]},
            headers=admin_h,
        ).json()
        dlg_test = client.post(
            f"/api/workspaces/{ws_id}/datasets/{dlg_ds['id']}/versions",
            json={"purpose": "test", "split_batch_id": "cs-split-1", "source_item_ids": [src_by_key["cs-003"], src_by_key["cs-004"]]},
            headers=admin_h,
        ).json()

        # A dataset graph edit must produce its own validated graph snapshot.
        dataset_url = f"/api/workspaces/{ws_id}/datasets/{dlg_ds['id']}"
        graph_url = dataset_url + "/items/" + src_by_key["cs-001"]
        for version, candidate, expected_status in [(0, broken_graph, 422), (1, tool_graph, 200)]:
            saved = client.put(graph_url + "/draft", headers=admin_h, json={
                "expected_version": version, "payload": {"graph": candidate}, "request_id": f"dataset-graph-{version}",
            })
            assert saved.status_code == 200, saved.text
            info = client.get(graph_url, headers=rev_h).json()["review"]
            assert info["accepted_payload"] == {"graph": golden_graph}
            approval = client.post(graph_url + "/review", headers=rev_h, json={
                "draft_version_id": info["draft_version_id"], "approved": True,
            })
            assert approval.status_code == expected_status, approval.text
        new_graph_version = client.post(dataset_url + "/versions", headers=admin_h, json={
            "purpose": "train", "source_item_ids": [src_by_key["cs-001"]], "parent_version_id": dlg_train["id"],
        })
        assert new_graph_version.status_code == 201, new_graph_version.text
        for frozen_id, expected_graph in [(dlg_train["id"], golden_graph), (new_graph_version.json()["id"], tool_graph)]:
            frozen = client.get(graph_url, headers=rev_h, params={"version_id": frozen_id}).json()
            assert frozen["annotation_payload"] == {"graph": expected_graph}

        # Export train split recording custom recipe "external experiment A" (asynchronous)
        exp_a_queued = client.post(
            f"/api/workspaces/{ws_id}/exports",
            json={"dataset_version_id": dlg_train["id"], "recipe_name": "external experiment A", "export_format": "cedar_exchange_v1"},
            headers=rev_h,
        ).json()
        assert exp_a_queued["recipe_name"] == "external experiment A"
        assert exp_a_queued["status"] == "pending"
        exp_a = client.get(f"/api/workspaces/{ws_id}/exports/{exp_a_queued['id']}", headers=rev_h).json()
        assert exp_a["status"] == "ready"
        dl_exp = client.get(exp_a["download_url"])
        assert dl_exp.status_code == 200
        assert hashlib.sha256(dl_exp.content).hexdigest() == exp_a["artifact_digest"]

        # Evaluate Dialogue test version with Dialogue Runner & check bilingual report export (L1-L3)
        dlg_runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "Dialogue Branch Runner"}, headers=admin_h).json()
        dlg_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{dlg_runner['id']}/versions",
            json={
                "template_id": str(BUILTIN_DIALOGUE_TEMPLATE_ID),
                "workflow_template_name": "dlg-branch-eval-v1",
                "workflow_template_spec": _make_wft("dlg-branch-eval-v1", PINNED_DLG_IMG),
            },
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/runners/{dlg_runner['id']}/versions/{dlg_rv['id']}/publish", headers=admin_h)
        dlg_model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "CS-Agent-7B"}, headers=admin_h).json()
        dlg_mv = client.post(
            f"/api/workspaces/{ws_id}/models/{dlg_model['id']}/versions",
            json={"version_label": "v1.0-rc1", "source_type": "container_image", "image_digest": PINNED_MODEL_DIGEST},
            headers=admin_h,
        ).json()

        dlg_run = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={"dataset_version_id": dlg_test["id"], "model_version_id": dlg_mv["id"], "runner_version_id": dlg_rv["id"], "inputs": {}},
            headers=rev_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1

        # L1-L3: Export static report in BOTH en and zh-CN -> headers switch, user names & numeric metrics stay identical!
        rep_en = client.get(f"/api/workspaces/{ws_id}/evaluations/{dlg_run['id']}/report/export?locale=en&format=json", headers=rev_h).json()
        rep_zh = client.get(f"/api/workspaces/{ws_id}/evaluations/{dlg_run['id']}/report/export?locale=zh-CN&format=json", headers=rev_h).json()
        assert rep_en["title"] == "CEDAR Evaluation Report"
        assert rep_zh["title"] == "CEDAR 模型评估报告"
        assert rep_en["status_label"] == "Succeeded"
        assert rep_zh["status_label"] == "已完成"
        assert rep_en["metrics"] == rep_zh["metrics"]
        assert rep_en["request_snapshot"]["dataset_name"] == "Customer Service Dialogues"
        assert rep_zh["request_snapshot"]["dataset_name"] == "Customer Service Dialogues"
        assert rep_en["request_snapshot"]["model_name"] == "CS-Agent-7B"
        assert rep_zh["request_snapshot"]["model_name"] == "CS-Agent-7B"

        md_zh = client.get(f"/api/workspaces/{ws_id}/evaluations/{dlg_run['id']}/report/export?locale=zh-CN&format=markdown", headers=rev_h)
        assert md_zh.status_code == 200
        assert "# CEDAR 模型评估报告" in md_zh.text
        assert "Customer Service Dialogues · v2" in md_zh.text

        # =====================================================================
        # PART 2: Speech Transcription Template + ASR Native Argo Runner
        # =====================================================================
        asr_tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "Speech Transcription",
                "input_schema": {"type": "object", "required": ["audio"], "properties": {"audio": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "a", "component": "text", "field": "input.audio"},
                        {"key": "t", "component": "transcript", "field": "annotation.transcript"},
                    ]
                },
            },
            headers=admin_h,
        ).json()
        asr_ver = asr_tpl["versions"][0]["id"]
        client.post(f"/api/workspaces/{ws_id}/templates/{asr_tpl['id']}/versions/{asr_ver}/publish", headers=admin_h)

        asr_proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "ASR Benchmark Proj"}, headers=admin_h).json()
        client.post(f"/api/workspaces/{ws_id}/projects/{asr_proj['id']}/roles/members", json={"user_id": str(admin.id), "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{asr_proj['id']}/roles/members", json={"user_id": str(admin.id), "role": "reviewer"}, headers=admin_h)
        asr_batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{asr_proj['id']}/batches",
            json={"name": "ASR B1", "template_version_id": asr_ver},
            headers=admin_h,
        ).json()
        asr_steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{asr_batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Transcribe", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "QA", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
                ]
            },
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/batches/{asr_batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "asr-001", "input_payload": {"audio": "sample.wav"}}]},
            headers=admin_h,
        )
        c_asr = client.post(
            f"/api/workspaces/{ws_id}/batches/{asr_batch['id']}/claims/next",
            json={"step_id": asr_steps[0]["id"], "idempotency_key": "asr-ca"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{c_asr['id']}/submit",
            json={"payload": {"transcript": "cedar ships cleanly"}, "lease_generation": c_asr["lease_generation"], "idempotency_key": "asr-sa"},
            headers=admin_h,
        )
        r_asr = client.post(
            f"/api/workspaces/{ws_id}/batches/{asr_batch['id']}/claims/next",
            json={"step_id": asr_steps[1]["id"], "idempotency_key": "asr-cr"},
            headers=admin_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{r_asr['id']}/review",
            json={"approved": True, "lease_generation": r_asr["lease_generation"], "idempotency_key": "asr-sr"},
            headers=admin_h,
        )
        asr_rev = r_asr["input_revision_id"]

        # Verify Dialogue dataset rejects ASR revision (cross-template isolation)
        cross_reg = client.post(
            f"/api/workspaces/{ws_id}/datasets/{dlg_ds['id']}/regress",
            json={"accepted_revision_ids": [asr_rev], "idempotency_key": "e2e-cross-reg"},
            headers=admin_h,
        )
        assert cross_reg.status_code == 422
        assert cross_reg.json()["code"] == "datasets.template_mismatch"

        # Publish ASR test dataset v1 & run native Argo ASR Runner
        asr_ds = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": asr_tpl["id"], "name": "Speech Test Set"},
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/datasets/{asr_ds['id']}/regress", json={"accepted_revision_ids": [asr_rev], "idempotency_key": "asr-reg"}, headers=admin_h)
        asr_test_v1 = client.post(f"/api/workspaces/{ws_id}/datasets/{asr_ds['id']}/versions", json={"purpose": "test"}, headers=admin_h).json()
        assert asr_test_v1["version_number"] == 1

        asr_runner = client.post(f"/api/workspaces/{ws_id}/runners", json={"name": "ASR WER Runner"}, headers=admin_h).json()
        asr_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{asr_runner['id']}/versions",
            json={
                "template_id": asr_tpl["id"],
                "workflow_template_name": "asr-wer-v1",
                "workflow_template_spec": _make_wft("asr-wer-v1", PINNED_ASR_IMG),
            },
            headers=admin_h,
        ).json()
        client.post(f"/api/workspaces/{ws_id}/runners/{asr_runner['id']}/versions/{asr_rv['id']}/publish", headers=admin_h)
        asr_model = client.post(f"/api/workspaces/{ws_id}/models", json={"name": "Acoustic Small"}, headers=admin_h).json()
        asr_mv = client.post(
            f"/api/workspaces/{ws_id}/models/{asr_model['id']}/versions",
            json={"version_label": "v2", "source_type": "managed_service", "endpoint_version": "2026-12-01"},
            headers=admin_h,
        ).json()

        asr_run = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={"dataset_version_id": asr_test_v1["id"], "model_version_id": asr_mv["id"], "runner_version_id": asr_rv["id"], "inputs": {}},
            headers=admin_h,
        ).json()
        assert asyncio.run(dispatch_pending_outbox_task()) == 1
        asr_report = client.get(f"/api/workspaces/{ws_id}/evaluations/{asr_run['id']}/report", headers=admin_h).json()
        assert asr_report["run"]["status"] == "succeeded"
        assert asr_report["metrics"][0]["metric_key"] == "wer"
        assert asr_report["metrics"][0]["value"] == 0.0
        assert asr_report["predictions"][0]["prediction_payload"] == {"transcript": "cedar ships cleanly"}
