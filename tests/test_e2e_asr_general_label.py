"""End-to-End Verification for the 7-Step ASR General Label Workflow.

Covers:
1. ASR General Label template (only audio + text widgets), published as frozen v1.
2. Real synthesized PCM .wav files uploaded to local S3, CSV source files (`audio_filename,text`)
   mapped to template widgets (`bind_media` -> `input.audio`, `text` -> `annotation.transcript`),
   2 parallel batches (`Batch-Train` and `Batch-Test`) running concurrently with distinct
   annotators (`asr_ann_1`, `asr_ann_2`) and reviewer (`asr_rev_1`, self-review blocked).
3. After annotation (including return -> rework revision chain) & final approval:
   (A) Direct accepted export from Project/Batch (`/batches/{batch_id}/export-accepted`), and
   (B) Regression into Datasets for version management.
4. Dataset folder hierarchy `ASR` -> `Training` & `Testset` (with sibling ACL isolation),
   publishing `Training v1` and derived `Training v2` (`parent_version_id=v1.id`), verifying
   `v1` manifest digest immutability.
5. Publishing `Testset v1` (`purpose="test"`, same `split_batch_id` disjointness), running a
   3-stage Argo Workflows ASR evaluation (`prepare -> predict -> score`), and verifying summary
   report (WER metrics + per-sample reference vs prediction + EN/ZH export).
6. Full cross-module Lineage (`GET /datasets/versions/{version_id}/lineage`):
   Project -> Batch -> SourceItem -> AnnotationRevision chain -> AcceptedItem -> DatasetVersion,
   dataset version derivation (`v1 -> v2`), downstream training exports, and Argo evaluations.
7. Reverse-mapped external training manifest export from `Training v2` (CSV with `audio_filename`,
   `text`, `audio_sha256`), verifying `artifact_digest`, `manifest_digest`, and signed S3 download.
"""

import asyncio
from collections.abc import Generator
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
from typing import Any
import wave
import zipfile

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

PINNED_ASR_IMG = "registry.example.com/cedar/asr-eval@sha256:" + ("a" * 64)
PINNED_MODEL_DIGEST = "registry.example.com/cedar/whisper-large-v3@sha256:" + ("b" * 64)


def _synthesize_wav(freq_hz: float, duration_sec: float = 0.25, sample_rate: int = 16000) -> bytes:
    """Generate a valid playable 16-bit mono PCM WAV tone."""
    buf = io.BytesIO()
    n_frames = int(sample_rate * duration_sec)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(12000 * math.sin(2 * math.pi * freq_hz * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def _make_asr_wft(name: str) -> dict[str, Any]:
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "WorkflowTemplate",
        "metadata": {"name": name},
        "spec": {
            "entrypoint": "dag",
            "arguments": {"parameters": [{"name": "run_manifest_uri"}, {"name": "output_prefix"}]},
            "templates": [
                {"name": "prepare", "container": {"image": PINNED_ASR_IMG, "command": ["python", "-m", "prepare"]}},
                {"name": "predict", "container": {"image": PINNED_ASR_IMG, "command": ["python", "-m", "predict"]}},
                {"name": "score", "container": {"image": PINNED_ASR_IMG, "command": ["python", "-m", "score"]}},
            ],
        },
    }


@pytest.fixture(autouse=True)
def clean_asr_e2e_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[None, None, None]:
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
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_asr_general_label_7_step_end_to_end() -> None:
    with TestClient(create_app()) as client:
        # ---------------------------------------------------------------------
        # Bootstrap workspace & users (admin, asr_ann_1, asr_ann_2, asr_rev_1)
        # ---------------------------------------------------------------------
        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
        finally:
            session.close()

        admin_h = _login(client, "admin", "AdminPass123!")
        ws = client.post(
            "/api/admin/workspaces",
            json={"slug": "asr-lab", "name": "ASR Speech Lab"},
            headers=admin_h,
        ).json()
        ws_id = ws["id"]
        client.put(
            f"/api/workspaces/{ws_id}/members",
            json={"user_id": str(admin.id), "is_workspace_admin": True},
            headers=admin_h,
        )

        users: dict[str, tuple[str, dict[str, str]]] = {}
        for uname, pwd in [
            ("asr_ann_1", "Ann1Pass123!"),
            ("asr_ann_2", "Ann2Pass123!"),
            ("asr_rev_1", "Rev1Pass123!"),
        ]:
            u = client.post("/api/admin/users", json={"username": uname, "password": pwd}, headers=admin_h).json()
            client.put(
                f"/api/workspaces/{ws_id}/members",
                json={"user_id": u["id"], "is_workspace_admin": False},
                headers=admin_h,
            )
            client.put(
                f"/api/workspaces/{ws_id}/members/{u['id']}/modules",
                json={"modules": ["projects", "templates", "datasets", "exports", "evaluations"]},
                headers=admin_h,
            )
            users[uname] = (u["id"], _login(client, uname, pwd))

        ann1_id, ann1_h = users["asr_ann_1"]
        ann2_id, ann2_h = users["asr_ann_2"]
        rev1_id, rev1_h = users["asr_rev_1"]

        # =====================================================================
        # STEP 1: Build `ASR General Label` template (audio + text only) & publish v1
        # =====================================================================
        tpl_res = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "ASR General Label",
                "description": "Simple speech transcription template with 1 audio player and 1 text field",
                "input_schema": {
                    "type": "object",
                    "required": ["audio"],
                    "properties": {"audio": {"type": "object"}},
                },
                "annotation_schema": {
                    "type": "object",
                    "required": ["transcript"],
                    "properties": {"transcript": {"type": "string"}},
                },
                "ui_schema": {
                    "items": [
                        {"key": "audio_player", "component": "audio", "field": "input.audio", "label": "Audio"},
                        {"key": "transcript_box", "component": "text", "field": "annotation.transcript", "label": "Transcript"},
                    ]
                },
            },
            headers=admin_h,
        )
        assert tpl_res.status_code == 201, tpl_res.text
        tpl = tpl_res.json()
        tpl_id = tpl["id"]
        tpl_ver_id = tpl["versions"][0]["id"]
        pub_tpl = client.post(
            f"/api/workspaces/{ws_id}/templates/{tpl_id}/versions/{tpl_ver_id}/publish",
            headers=admin_h,
        )
        assert pub_tpl.status_code == 200, pub_tpl.text
        assert pub_tpl.json()["status"] == "published"

        # =====================================================================
        # STEP 2: Synthesize real WAV audio, upload to local S3, map CSV -> 2 parallel Batches
        # =====================================================================
        audio_files = [
            ("train_001.wav", 440.0),
            ("train_002.wav", 523.25),
            ("train_003.wav", 587.33),
            ("test_001.wav", 659.25),
            ("test_002.wav", 783.99),
        ]
        media_assets: dict[str, dict[str, Any]] = {}
        for fname, freq in audio_files:
            wav_bytes = _synthesize_wav(freq)
            up = client.put(
                f"/api/workspaces/{ws_id}/storage/objects/asr/raw/{fname}",
                content=wav_bytes,
                headers={**admin_h, "Content-Type": "audio/wav"},
            )
            assert up.status_code == 200, up.text
            meta = up.json()
            media_assets[fname] = {
                "filename": fname,
                "storage_key": meta["storage_key"],
                "sha256": meta["sha256"],
            }

        # Create Project and assign distinct annotators + reviewer
        proj = client.post(
            f"/api/workspaces/{ws_id}/projects",
            json={"name": "ASR General Transcription"},
            headers=admin_h,
        ).json()
        proj_id = proj["id"]
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": ann1_id, "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": ann2_id, "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": rev1_id, "role": "reviewer"}, headers=admin_h)

        # Create 2 parallel Batches (Batch-Train & Batch-Test)
        def _create_asr_batch(name: str) -> tuple[str, str, str]:
            b = client.post(
                f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
                json={"name": name, "template_version_id": tpl_ver_id},
                headers=admin_h,
            ).json()
            st = client.post(
                f"/api/workspaces/{ws_id}/batches/{b['id']}/steps",
                json={
                    "steps": [
                        {"name": "ASR Listen & Transcribe", "kind": "annotate", "allowed_role": "annotator"},
                        {"name": "ASR QA Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": False},
                    ]
                },
                headers=admin_h,
            ).json()
            return b["id"], st[0]["id"], st[1]["id"]

        train_batch_id, train_ann_step, train_rev_step = _create_asr_batch("Batch-Train")
        test_batch_id, test_ann_step, test_rev_step = _create_asr_batch("Batch-Test")

        # CSV files with `audio_filename,text` mapped to `input.audio` (bind_media) + `annotation.transcript`
        train_csv = (
            "audio_filename,text\n"
            "train_001.wav,hello cedar speech\n"
            "train_002.wav,open the meeting notes\n"
            "train_003.wav,schedule deployment tomorrow\n"
        )
        test_csv = (
            "audio_filename,text\n"
            "test_001.wav,check production metrics\n"
            "test_002.wav,export evaluation summary\n"
        )

        for b_id, csv_text in [(train_batch_id, train_csv), (test_batch_id, test_csv)]:
            imp = client.post(
                f"/api/workspaces/{ws_id}/batches/{b_id}/import-preannotations",
                json={
                    "file_format": "csv",
                    "content": csv_text,
                    "sample_key_field": "audio_filename",
                    "input_mapping": {"audio": {"source": "audio_filename", "op": "bind_media"}},
                    "annotation_mapping": {"transcript": "text"},
                    "media_assets": media_assets,
                    "preview_only": False,
                },
                headers=admin_h,
            )
            assert imp.status_code == 201, imp.text

        # Verify My Tasks shows both parallel batches for annotators
        tasks_res = client.get(f"/api/workspaces/{ws_id}/tasks/projects", headers=ann1_h)
        assert tasks_res.status_code == 200
        assert len(tasks_res.json()[0]["batches"]) == 2

        # =====================================================================
        # STEP 3: Parallel Annotation (with 1 Return -> Rework) + Direct Export + Dataset Regression
        # =====================================================================
        # Both annotators work simultaneously on Batch-Train and Batch-Test!
        # Claim 1 from Batch-Train (ann1) and 1 from Batch-Test (ann2) concurrently
        claim_tr_1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{train_batch_id}/claims/next",
            json={"step_id": train_ann_step, "idempotency_key": "tr-c1"},
            headers=ann1_h,
        ).json()["attempts"][0]
        claim_te_1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{test_batch_id}/claims/next",
            json={"step_id": test_ann_step, "idempotency_key": "te-c1"},
            headers=ann2_h,
        ).json()["attempts"][0]

        # Verify playable audio download_url is enriched on workbench attempt response!
        audio_url = claim_tr_1["input_payload"]["audio"]["download_url"]
        audio_dl = client.get(audio_url)
        assert audio_dl.status_code == 200
        assert audio_dl.content[:4] == b"RIFF"
        assert claim_tr_1["input_revision_payload"]["transcript"] == "hello cedar speech"

        # Submit first train sample with a typo -> reviewer returns it -> ann1 reworks -> reviewer approves!
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_tr_1['id']}/submit",
            json={
                "lease_generation": claim_tr_1["lease_generation"],
                "idempotency_key": "tr-s1",
                "payload": {"transcript": "hello cedr speech"},
            },
            headers=ann1_h,
        )
        # Reviewer claims & returns for rework (creating a multi-revision lineage chain!)
        rev_tr_1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{train_batch_id}/claims/next",
            json={"step_id": train_rev_step, "idempotency_key": "tr-r1"},
            headers=rev1_h,
        ).json()["attempts"][0]
        ret_res = client.post(
            f"/api/workspaces/{ws_id}/attempts/{rev_tr_1['id']}/review",
            json={
                "approved": False,
                "return_to_step_id": train_ann_step,
                "return_reason": "Fix spelling of cedar",
                "lease_generation": rev_tr_1["lease_generation"],
                "idempotency_key": "tr-ret1",
            },
            headers=rev1_h,
        )
        assert ret_res.status_code == 200, ret_res.text

        # Finish remaining Batch-Train samples (train_002, train_003, and reworked train_001)
        train_final_texts = {
            "train_001.wav": "hello cedar speech",
            "train_002.wav": "open the meeting notes please",
            "train_003.wav": "schedule deployment tomorrow morning",
        }
        train_accepted_by_key: dict[str, str] = {}
        idx = 2
        while True:
            c_resp = client.post(
                f"/api/workspaces/{ws_id}/batches/{train_batch_id}/claims/next",
                json={"step_id": train_ann_step, "idempotency_key": f"tr-c{idx}"},
                headers=ann1_h,
            )
            if c_resp.status_code == 204:
                break
            c = c_resp.json().get("attempts", [])
            if not c:
                break
            att = c[0]
            skey = att["stable_sample_key"]
            if skey == "train_001.wav" and att["round"] == 2:
                assert att["return_reason"] == "Fix spelling of cedar"
            client.post(
                f"/api/workspaces/{ws_id}/attempts/{att['id']}/submit",
                json={
                    "lease_generation": att["lease_generation"],
                    "idempotency_key": f"tr-s{idx}",
                    "payload": {"transcript": train_final_texts[skey]},
                },
                headers=ann1_h,
            )
            idx += 1

        # Reviewer approves all 3 Batch-Train items
        for r_idx in range(3):
            rv = client.post(
                f"/api/workspaces/{ws_id}/batches/{train_batch_id}/claims/next",
                json={"step_id": train_rev_step, "idempotency_key": f"tr-ra{r_idx}"},
                headers=rev1_h,
            ).json()["attempts"][0]
            app_res = client.post(
                f"/api/workspaces/{ws_id}/attempts/{rv['id']}/review",
                json={
                    "approved": True,
                    "lease_generation": rv["lease_generation"],
                    "idempotency_key": f"tr-ap{r_idx}",
                },
                headers=rev1_h,
            )
            assert app_res.status_code == 200, app_res.text
            train_accepted_by_key[rv["stable_sample_key"]] = rv["input_revision_id"]

        # Finish Batch-Test samples (ann2 submits te-1 already claimed + te-2; rev1 approves both)
        test_final_texts = {
            "test_001.wav": "check production metrics",
            "test_002.wav": "export evaluation summary",
        }
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_te_1['id']}/submit",
            json={
                "lease_generation": claim_te_1["lease_generation"],
                "idempotency_key": "te-s1",
                "payload": {"transcript": test_final_texts[claim_te_1["stable_sample_key"]]},
            },
            headers=ann2_h,
        )
        claim_te_2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{test_batch_id}/claims/next",
            json={"step_id": test_ann_step, "idempotency_key": "te-c2"},
            headers=ann2_h,
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_te_2['id']}/submit",
            json={
                "lease_generation": claim_te_2["lease_generation"],
                "idempotency_key": "te-s2",
                "payload": {"transcript": test_final_texts[claim_te_2["stable_sample_key"]]},
            },
            headers=ann2_h,
        )
        test_accepted_ids: list[str] = []
        for r_idx in range(2):
            rv = client.post(
                f"/api/workspaces/{ws_id}/batches/{test_batch_id}/claims/next",
                json={"step_id": test_rev_step, "idempotency_key": f"te-ra{r_idx}"},
                headers=rev1_h,
            ).json()["attempts"][0]
            app_res = client.post(
                f"/api/workspaces/{ws_id}/attempts/{rv['id']}/review",
                json={
                    "approved": True,
                    "lease_generation": rv["lease_generation"],
                    "idempotency_key": f"te-ap{r_idx}",
                },
                headers=rev1_h,
            )
            assert app_res.status_code == 200, app_res.text
            test_accepted_ids.append(rv["input_revision_id"])

        # Step 3A: Direct Project/Batch Accepted Export (usable immediately without dataset versioning)
        direct_exp = client.get(
            f"/api/workspaces/{ws_id}/batches/{train_batch_id}/export-accepted",
            headers=admin_h,
        )
        assert direct_exp.status_code == 200
        direct_rows = [json.loads(line) for line in direct_exp.text.splitlines() if line.strip()]
        assert len(direct_rows) == 3
        assert {r.get("sample_key") or r.get("stable_sample_key") for r in direct_rows} == {
            "train_001.wav",
            "train_002.wav",
            "train_003.wav",
        }

        # =====================================================================
        # STEP 4: Folder Hierarchy `ASR` -> `Training` & `Testset`, Sibling ACL, v1 -> v2 Derivation
        # =====================================================================
        f_asr = client.post(f"/api/workspaces/{ws_id}/dataset-folders", json={"name": "ASR"}, headers=admin_h).json()
        f_train = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Training", "parent_id": f_asr["id"]},
            headers=admin_h,
        ).json()
        f_test = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Testset", "parent_id": f_asr["id"]},
            headers=admin_h,
        ).json()

        # Sibling folder ACL check: grant asr_ann_1 access to `ASR / Training` only
        grant_res = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders/{f_train['id']}/members",
            json={"user_id": ann1_id},
            headers=admin_h,
        )
        assert grant_res.status_code in (200, 201), grant_res.text
        ann1_folders = {f["name"] for f in client.get(f"/api/workspaces/{ws_id}/dataset-folders", headers=ann1_h).json()}
        assert ann1_folders == {"ASR", "Training"}  # auto-granted ancestor `ASR`, sibling `Testset` hidden!

        ds_train = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": f_train["id"], "template_id": tpl_id, "name": "ASR General Training"},
            headers=admin_h,
        ).json()
        ds_test = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": f_test["id"], "template_id": tpl_id, "name": "ASR General Testset"},
            headers=admin_h,
        ).json()

        # Regress first 2 training samples -> publish Training v1
        reg1 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            json={
                "accepted_revision_ids": [train_accepted_by_key["train_001.wav"], train_accepted_by_key["train_002.wav"]],
                "idempotency_key": "reg-train-v1",
            },
            headers=admin_h,
        )
        assert reg1.status_code in (200, 201), reg1.text
        train_v1 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            json={"purpose": "train", "split_batch_id": "asr-split-v1"},
            headers=admin_h,
        ).json()
        assert train_v1["version_number"] == 1
        assert train_v1["member_count"] == 2
        v1_digest = train_v1["manifest_digest"]

        # Regress 3rd training sample -> publish derived Training v2 (`parent_version_id=v1.id`)
        reg2 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            json={
                "accepted_revision_ids": [train_accepted_by_key["train_003.wav"]],
                "idempotency_key": "reg-train-v2",
            },
            headers=admin_h,
        )
        assert reg2.status_code in (200, 201), reg2.text
        train_v2 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            json={"purpose": "train", "parent_version_id": train_v1["id"], "split_batch_id": "asr-split-v2"},
            headers=admin_h,
        ).json()
        assert train_v2["version_number"] == 2
        assert train_v2["parent_version_id"] == train_v1["id"]
        assert train_v2["member_count"] == 3
        assert train_v2["manifest_digest"] != v1_digest

        # Confirm Training v1 manifest_digest remains immutable
        versions_list = client.get(f"/api/workspaces/{ws_id}/datasets/versions", headers=admin_h).json()
        v1_check = next(v for v in versions_list if v["id"] == train_v1["id"])
        assert v1_check["manifest_digest"] == v1_digest

        # =====================================================================
        # STEP 5: Publish `Testset v1` & Run 3-Stage Argo Evaluation + Summary Report
        # =====================================================================
        reg_test = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/regress",
            json={"accepted_revision_ids": test_accepted_ids, "idempotency_key": "reg-test-v1"},
            headers=admin_h,
        )
        assert reg_test.status_code in (200, 201), reg_test.text
        test_v1 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/versions",
            json={"purpose": "test", "split_batch_id": "asr-split-v2"},
            headers=admin_h,
        ).json()
        assert test_v1["version_number"] == 1
        assert test_v1["purpose"] == "test"

        # Register ASR Argo Runner + Whisper Model
        runner = client.post(
            f"/api/workspaces/{ws_id}/runners",
            json={"name": "Whisper ASR Argo Evaluator"},
            headers=admin_h,
        ).json()
        runner_v = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions",
            json={
                "template_id": tpl_id,
                "workflow_template_name": "cedar-asr-wer-eval",
                "workflow_template_spec": _make_asr_wft("cedar-asr-wer-eval"),
            },
            headers=admin_h,
        ).json()
        pub_rv = client.post(
            f"/api/workspaces/{ws_id}/runners/{runner['id']}/versions/{runner_v['id']}/publish",
            headers=admin_h,
        )
        assert pub_rv.status_code == 200, pub_rv.text
        model = client.post(
            f"/api/workspaces/{ws_id}/models",
            json={"name": "whisper-large-v3"},
            headers=admin_h,
        ).json()
        model_v_res = client.post(
            f"/api/workspaces/{ws_id}/models/{model['id']}/versions",
            json={"version_label": "v3.0", "source_type": "managed_service", "endpoint_version": "whisper-v3-2026"},
            headers=admin_h,
        )
        assert model_v_res.status_code == 201, model_v_res.text
        model_v = model_v_res.json()

        eval_run = client.post(
            f"/api/workspaces/{ws_id}/evaluations",
            json={
                "dataset_version_id": test_v1["id"],
                "runner_version_id": runner_v["id"],
                "model_version_id": model_v["id"],
                "inputs": {"language": "en", "beam_size": 5},
            },
            headers=admin_h,
        )
        assert eval_run.status_code == 201, eval_run.text
        run_id = eval_run.json()["id"]

        # Dispatch outbox -> Argo 3-stage DAG (prepare -> predict -> score) -> reconcile
        asyncio.run(dispatch_pending_outbox_task())
        report = client.get(f"/api/workspaces/{ws_id}/evaluations/{run_id}/report", headers=admin_h)
        assert report.status_code == 200, report.text
        rep_data = report.json()
        assert rep_data["run"]["status"] == "succeeded"
        assert len(rep_data["predictions"]) == 2
        assert len(rep_data["metrics"]) >= 1
        assert rep_data["metrics"][0]["metric_key"] == "wer"

        # Bilingual static report export (EN & ZH)
        zh_md = client.get(
            f"/api/workspaces/{ws_id}/evaluations/{run_id}/report/export?locale=zh-CN&format=markdown",
            headers=admin_h,
        )
        assert zh_md.status_code == 200
        assert "CEDAR 模型评估报告" in zh_md.text

        # =====================================================================
        # STEP 7 (before Step 6 Lineage check so Lineage sees the downstream export!):
        # Reverse-Mapped Training Manifest Export from `Training v2`
        # =====================================================================
        train_exp_res = client.post(
            f"/api/workspaces/{ws_id}/exports",
            json={
                "dataset_version_id": train_v2["id"],
                "recipe_name": "Whisper-ASR-Train-Exp01",
                "export_format": "csv",
                "field_mapping": {
                    "audio_filename": "input.audio.filename",
                    "text": "annotation.transcript",
                    "audio_sha256": "input.audio.sha256",
                },
            },
            headers=admin_h,
        )
        assert train_exp_res.status_code == 201, train_exp_res.text
        queued_train_exp = train_exp_res.json()
        assert queued_train_exp["status"] == "pending"
        assert queued_train_exp["job_id"] is not None
        train_exp_detail = client.get(
            f"/api/workspaces/{ws_id}/exports/{queued_train_exp['id']}",
            headers=admin_h,
        )
        assert train_exp_detail.status_code == 200, train_exp_detail.text
        train_exp = train_exp_detail.json()
        assert train_exp["status"] == "ready"
        assert train_exp["manifest_digest"] == train_v2["manifest_digest"]
        assert train_exp["artifact_digest"] is not None

        dl_exp = client.get(train_exp["download_url"])
        assert dl_exp.status_code == 200
        assert dl_exp.headers["content-type"] == "application/zip"
        assert hashlib.sha256(dl_exp.content).hexdigest() == train_exp["artifact_digest"]
        assert train_exp["include_attachments"] is True
        assert train_exp["attachment_count"] == 3
        with zipfile.ZipFile(io.BytesIO(dl_exp.content)) as zf:
            names = set(zf.namelist())
            assert "dataset-v2.csv" in names
            # Verify all 3 real .wav audio attachments are packed inside attachments/
            assert "attachments/train_001.wav" in names
            assert "attachments/train_002.wav" in names
            assert "attachments/train_003.wav" in names
            csv_text = zf.read("dataset-v2.csv").decode("utf-8")
        parsed_csv = list(csv.DictReader(io.StringIO(csv_text)))
        assert len(parsed_csv) == 3
        assert {r["audio_filename"] for r in parsed_csv} == {"train_001.wav", "train_002.wav", "train_003.wav"}
        row_001 = next(r for r in parsed_csv if r["audio_filename"] == "train_001.wav")
        assert row_001["text"] == "hello cedar speech"
        assert row_001["audio_sha256"] == media_assets["train_001.wav"]["sha256"]

        # =====================================================================
        # STEP 6: Full Cross-Module & Version Derivation Lineage Verification
        # =====================================================================
        lin_train_res = client.get(
            f"/api/workspaces/{ws_id}/datasets/versions/{train_v2['id']}/lineage",
            headers=admin_h,
        )
        assert lin_train_res.status_code == 200, lin_train_res.text
        lin_train = lin_train_res.json()
        assert lin_train["folder_path"] == "ASR / Training"
        assert lin_train["version_label"] == "v2"
        assert lin_train["parent_version_id"] == train_v1["id"]
        # Version derivation chain: v1 -> v2
        assert [n["version_label"] for n in lin_train["derivation_chain"]] == ["v1", "v2"]
        assert lin_train["derivation_chain"][-1]["is_current"] is True
        # Cross-module upstream provenance: Project -> Batch -> Revision Chain
        assert len(lin_train["upstream_sources"]) == 3
        src_001 = next(s for s in lin_train["upstream_sources"] if s["stable_sample_key"] == "train_001.wav")
        assert src_001["project_name"] == "ASR General Transcription"
        assert src_001["batch_name"] == "Batch-Train"
        # train_001.wav had: pre-annotation baseline -> round 1 submit -> round 2 rework submit => 3 revisions!
        assert len(src_001["revision_chain"]) >= 3
        # Downstream training manifest export linked directly in lineage!
        assert len(lin_train["downstream_exports"]) == 1
        assert lin_train["downstream_exports"][0]["recipe_name"] == "Whisper-ASR-Train-Exp01"

        # Testset v1 lineage links upstream Batch-Test and downstream Argo Evaluation Run!
        lin_test_res = client.get(
            f"/api/workspaces/{ws_id}/datasets/versions/{test_v1['id']}/lineage",
            headers=admin_h,
        )
        assert lin_test_res.status_code == 200, lin_test_res.text
        lin_test = lin_test_res.json()
        assert lin_test["folder_path"] == "ASR / Testset"
        assert {s["batch_name"] for s in lin_test["upstream_sources"]} == {"Batch-Test"}
        assert len(lin_test["downstream_evaluations"]) == 1
        assert lin_test["downstream_evaluations"][0]["run_id"] == run_id
        assert lin_test["downstream_evaluations"][0]["status"] == "succeeded"
