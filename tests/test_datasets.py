from collections.abc import Generator
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.datasets import DatasetVersion
from apps.api.db.models.workflow import SourceItem
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.cli import __main__ as cli
from packages.contracts.datasets import compute_manifest_digest, compute_sample_digest

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_datasets_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path / "cli_cfg"))
    monkeypatch.setenv("CEDAR_LOCAL_STORAGE_ROOT", str(tmp_path / "storage"))
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE export_records, version_members, dataset_versions, "
                "dataset_members, datasets, dataset_folder_members, dataset_folders, "
                "graph_revisions, active_time_intervals, work_item_skips, "
                "workflow_idempotency, step_reservations, accepted_items, step_attempts, "
                "annotation_revisions, work_items, source_items, batch_steps, draft_versions, "
                "draft_heads, project_group_roles, project_member_roles, workspace_group_members, "
                "workspace_groups, outbox_events, background_jobs, batches, projects, "
                "template_versions, templates, access_audit_logs, sessions, "
                "workspace_module_grants, workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()
    clear_settings_cache()


def _login_cli(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "client_type": "cli"},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _bootstrap_workspace_and_users(client: TestClient) -> dict[str, Any]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    admin_headers = _login_cli(client, "admin", "AdminPass123!")
    ws = client.post(
        "/api/admin/workspaces",
        json={"slug": "speech-lab", "name": "Speech Lab"},
        headers=admin_headers,
    ).json()
    ws_id = ws["id"]

    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=admin_headers,
    )

    # Create ordinary member Alice with datasets + exports module grants
    alice_res = client.post(
        "/api/admin/users",
        json={"username": "alice", "password": "AlicePass123!"},
        headers=admin_headers,
    )
    assert alice_res.status_code == 201, alice_res.text
    alice = alice_res.json()
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": alice["id"], "is_workspace_admin": False},
        headers=admin_headers,
    )
    client.put(
        f"/api/workspaces/{ws_id}/members/{alice['id']}/modules",
        json={"modules": ["datasets", "exports"]},
        headers=admin_headers,
    )
    alice_headers = _login_cli(client, "alice", "AlicePass123!")

    return {
        "ws_id": ws_id,
        "admin_id": str(admin.id),
        "admin_headers": admin_headers,
        "alice_id": alice["id"],
        "alice_headers": alice_headers,
    }


def _create_published_template(
    client: TestClient,
    ws_id: str,
    headers: dict[str, str],
    name: str,
    input_schema: dict[str, Any],
    annotation_schema: dict[str, Any],
) -> tuple[str, str]:
    ui_items: list[dict[str, str]] = []
    for k in sorted((input_schema.get("properties") or {}).keys()):
        ui_items.append({"key": f"in_{k}", "component": "text", "field": f"input.{k}"})
    for k in sorted((annotation_schema.get("properties") or {}).keys()):
        ui_items.append({"key": f"ann_{k}", "component": "text", "field": f"annotation.{k}"})
    tpl_res = client.post(
        f"/api/workspaces/{ws_id}/templates",
        json={
            "name": name,
            "description": name,
            "input_schema": input_schema,
            "annotation_schema": annotation_schema,
            "ui_schema": {"items": ui_items},
        },
        headers=headers,
    )
    assert tpl_res.status_code == 201, tpl_res.text
    tpl = tpl_res.json()
    tpl_id = tpl["id"]
    ver_id = tpl["versions"][0]["id"]
    pub = client.post(
        f"/api/workspaces/{ws_id}/templates/{tpl_id}/versions/{ver_id}/publish",
        headers=headers,
    )
    assert pub.status_code == 200, pub.text
    return tpl_id, ver_id


def _setup_batch_with_review(
    client: TestClient,
    ws_id: str,
    headers: dict[str, str],
    admin_id: str,
    template_version_id: str,
    batch_name: str,
) -> dict[str, str]:
    proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": f"Proj-{batch_name}"}, headers=headers).json()
    client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members",
        json={"user_id": admin_id, "role": "annotator"},
        headers=headers,
    )
    client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members",
        json={"user_id": admin_id, "role": "reviewer"},
        headers=headers,
    )
    batch = client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches",
        json={"name": batch_name, "template_version_id": template_version_id},
        headers=headers,
    ).json()
    steps = client.post(
        f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
        json={
            "steps": [
                {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                {"name": "Review", "kind": "review", "allowed_role": "reviewer", "allow_self_review": True},
            ]
        },
        headers=headers,
    ).json()
    return {
        "project_id": proj["id"],
        "batch_id": batch["id"],
        "annotate_step_id": steps[0]["id"],
        "review_step_id": steps[1]["id"],
    }


def _annotate_and_accept_all(
    client: TestClient,
    ws_id: str,
    headers: dict[str, str],
    batch_info: dict[str, str],
    payload_by_key: dict[str, dict[str, Any]],
    tag: str,
) -> dict[str, str]:
    """Claim, submit annotation, claim review, and accept each item; return {sample_key: accepted_revision_id}."""
    accepted: dict[str, str] = {}
    batch_id = batch_info["batch_id"]
    for idx in range(len(payload_by_key)):
        claim_a = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_id}/claims/next",
            json={"step_id": batch_info["annotate_step_id"], "idempotency_key": f"{tag}-ca-{idx}"},
            headers=headers,
        ).json()["attempts"][0]
        sample_key = claim_a["stable_sample_key"]
        sub_a = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_a['id']}/submit",
            json={
                "payload": payload_by_key[sample_key],
                "lease_generation": claim_a["lease_generation"],
                "idempotency_key": f"{tag}-sa-{idx}",
            },
            headers=headers,
        )
        assert sub_a.status_code == 200, sub_a.text

        claim_r = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_id}/claims/next",
            json={"step_id": batch_info["review_step_id"], "idempotency_key": f"{tag}-cr-{idx}"},
            headers=headers,
        ).json()["attempts"][0]
        sub_r = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_r['id']}/review",
            json={
                "approved": True,
                "lease_generation": claim_r["lease_generation"],
                "idempotency_key": f"{tag}-sr-{idx}",
            },
            headers=headers,
        )
        assert sub_r.status_code == 200, sub_r.text
        accepted[sample_key] = claim_r["input_revision_id"]
    return accepted


def test_a2_folder_inheritance_isolation_cycle_and_revoke() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_workspace_and_users(client)
        ws_id = env["ws_id"]
        admin_h, alice_h = env["admin_headers"], env["alice_headers"]
        alice_id = env["alice_id"]

        tpl_id, _ = _create_published_template(
            client,
            ws_id,
            admin_h,
            "ASR Text",
            {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
            {"type": "object", "required": ["label"], "properties": {"label": {"type": "string"}}},
        )

        # Create parent folder & two sibling child folders
        root_f = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Speech Data"},
            headers=admin_h,
        ).json()
        pub_f = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Public", "parent_id": root_f["id"]},
            headers=admin_h,
        ).json()
        priv_f = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Private", "parent_id": root_f["id"]},
            headers=admin_h,
        ).json()
        # New child folder starts with empty explicit members
        assert pub_f["member_user_ids"] == []
        assert priv_f["member_user_ids"] == []

        ds_pub = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": pub_f["id"], "template_id": tpl_id, "name": "Public Corpus"},
            headers=admin_h,
        ).json()
        ds_priv = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": priv_f["id"], "template_id": tpl_id, "name": "Private Corpus"},
            headers=admin_h,
        ).json()

        # Before grant, Alice sees 0 folders & 0 datasets
        assert client.get(f"/api/workspaces/{ws_id}/dataset-folders", headers=alice_h).json() == []
        assert client.get(f"/api/workspaces/{ws_id}/datasets", headers=alice_h).json() == {"total": 0, "items": []}

        # Grant Alice access to Public -> auto-grants ancestor Speech Data, NOT sibling Private
        granted = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders/{pub_f['id']}/members",
            json={"user_id": alice_id},
            headers=admin_h,
        )
        assert granted.status_code == 200
        assert granted.json()["auto_granted_ancestor_ids"] == [root_f["id"]]

        # Alice sees only Public dataset (total=1), and Private returns 404
        alice_ds = client.get(f"/api/workspaces/{ws_id}/datasets", headers=alice_h).json()
        assert alice_ds["total"] == 1
        assert [item["id"] for item in alice_ds["items"]] == [ds_pub["id"]]

        assert client.get(f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}", headers=alice_h).status_code == 200
        assert client.get(f"/api/workspaces/{ws_id}/datasets/{ds_priv['id']}", headers=alice_h).status_code == 404

        # Moving parent folder into its own descendant fails with 409 datasets.folder_cycle
        cycle = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders/{root_f['id']}/move",
            json={"new_parent_id": pub_f["id"]},
            headers=admin_h,
        )
        assert cycle.status_code == 409
        assert cycle.json()["code"] == "datasets.folder_cycle"

        # Revoking parent folder cascades down to Public atomically
        revoked = client.delete(
            f"/api/workspaces/{ws_id}/dataset-folders/{root_f['id']}/members/{alice_id}",
            headers=admin_h,
        )
        assert revoked.status_code == 200
        assert client.get(f"/api/workspaces/{ws_id}/datasets", headers=alice_h).json() == {"total": 0, "items": []}
        assert client.get(f"/api/workspaces/{ws_id}/datasets/{ds_pub['id']}", headers=alice_h).status_code == 404


def test_regression_and_publication_are_atomic_across_batches_and_datasets() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_workspace_and_users(client)
        ws, admin = env["ws_id"], env["admin_headers"]
        base = f"/api/workspaces/{ws}"
        schema = {"type": "object", "properties": {"text": {"type": "string"}}}
        template, version = _create_published_template(client, ws, admin, "Keys", schema, schema)
        folder = client.post(base + "/dataset-folders", headers=admin, json={"name": "Root"}).json()

        def dataset(name: str) -> str:
            response = client.post(base + "/datasets", headers=admin, json={
                "folder_id": folder["id"], "template_id": template, "name": name,
            })
            assert response.status_code == 201
            return base + "/datasets/" + response.json()["id"]

        def ingest(name: str, keys: list[str]) -> dict[str, str]:
            batch = _setup_batch_with_review(client, ws, admin, env["admin_id"], version, name)
            response = client.post(f"{base}/batches/{batch['batch_id']}/samples", headers=admin, json={
                "samples": [{"stable_sample_key": key, "input_payload": {"text": key}} for key in keys],
            })
            assert response.status_code == 201
            return _annotate_and_accept_all(client, ws, admin, batch, {k: {"text": name} for k in keys}, name)

        first, second = dataset("First"), dataset("Second")
        a = ingest("batch-a", ["shared"])
        b = ingest("batch-b", ["shared", "unique"])
        collision = client.post(first + "/regress", headers=admin, json={
            "accepted_revision_ids": [a["shared"], b["shared"]], "idempotency_key": "same-request",
        })
        assert collision.status_code == 409
        assert client.get(first + "/items", headers=admin).json() == []
        for path in (first, second):
            result = client.post(path + "/regress", headers=admin, json={
                "accepted_revision_ids": [a["shared"], a["shared"]], "idempotency_key": str(uuid4()),
            })
            assert result.status_code == 200 and len(result.json()) == 1
        item_id = result.json()[0]["source_item_id"]
        conflict = client.post(first + "/regress", headers=admin, json={
            "accepted_revision_ids": [b["unique"], b["shared"]], "idempotency_key": "conflict",
        })
        assert conflict.status_code == 409
        assert conflict.json()["details"] == [{"stable_sample_key": "shared"}]
        assert len(client.get(first + "/items", headers=admin).json()) == 1

        foreign = client.post(second + "/versions", headers=admin, json={"purpose": "test"}).json()["id"]
        for parent_id in [foreign, str(uuid4())]:
            result = client.post(first + "/versions", headers=admin, json={
                "purpose": "test", "parent_version_id": parent_id,
            })
            assert result.status_code == 404 and result.json()["code"] == "datasets.version_not_found"
        missing = str(uuid4())
        for selection in ([item_id, missing], [missing], [item_id, item_id], []):
            result = client.post(first + "/versions", headers=admin, json={
                "purpose": "test", "source_item_ids": selection,
            })
            assert result.status_code == 422
            if missing in selection:
                assert result.json()["details"] == [{"source_item_id": missing}]

        published = client.post(first + "/versions", headers=admin, json={"purpose": "test"}).json()
        assert published["version_number"] == published["member_count"] == 1
        # A legacy invalid pointer must not leak a sibling's ID or feed the version diff.
        with get_session_factory(TEST_DATABASE_URL).begin() as db:
            db.get_one(DatasetVersion, UUID(published["id"])).parent_version_id = UUID(foreign)
        url = base + "/datasets/versions/" + published["id"]
        for suffix in ("", "/lineage", "/members"):
            response = client.get(url + suffix, headers=admin)
            assert response.status_code == 200 and foreign not in response.text
        assert response.json()["counts"]["added"] == 1


def test_d1_d2_d3_regression_three_layer_hash_derivation_and_split_overlap() -> None:
    # Pure contract invariance tests for Layer 2 & Layer 3 hashes (including multi-audio arrays)
    audio_a_v1 = {"storage_key": "ws1/raw/a.wav", "sha256": "aaaa1111", "label": "caller"}
    audio_a_moved = {"storage_key": "ws1/archive/renamed_a.wav", "sha256": "AAAA1111", "label": "caller"}
    audio_b = {"storage_key": "ws1/raw/b.wav", "sha256": "bbbb2222", "label": "agent"}

    d_orig = compute_sample_digest(
        input_payload={"audios": [audio_a_v1, audio_b], "meta": {"lang": "zh", "dur": 1.20}},
        annotation_payload={"transcript": "hello world", "score": 1.0},
    )
    d_moved_and_reordered_keys = compute_sample_digest(
        input_payload={"meta": {"dur": 1.2, "lang": "zh"}, "audios": [audio_a_moved, audio_b]},
        annotation_payload={"score": 1.00, "transcript": "hello world"},
    )
    d_audio_order_swapped = compute_sample_digest(
        input_payload={"audios": [audio_b, audio_a_v1], "meta": {"lang": "zh", "dur": 1.2}},
        annotation_payload={"transcript": "hello world", "score": 1.0},
    )
    d_text_changed = compute_sample_digest(
        input_payload={"audios": [audio_a_v1, audio_b], "meta": {"lang": "zh", "dur": 1.2}},
        annotation_payload={"transcript": "hello world!", "score": 1.0},
    )
    assert d_orig == d_moved_and_reordered_keys
    assert d_orig != d_audio_order_swapped
    assert d_orig != d_text_changed

    m1 = compute_manifest_digest(
        purpose="train",
        template_id="tpl-1",
        template_version="1",
        members=[("s-2", "d2"), ("s-1", "d1")],
    )
    m2 = compute_manifest_digest(
        purpose="train",
        template_id="tpl-1",
        template_version="1",
        members=[("s-1", "d1"), ("s-2", "d2")],
    )
    assert m1 == m2

    # End-to-end DB verification for D1 (regression), D2 (immutable versions + derivation), D3 (split overlap)
    with TestClient(create_app()) as client:
        env = _bootstrap_workspace_and_users(client)
        ws_id, admin_id, admin_h = env["ws_id"], env["admin_id"], env["admin_headers"]

        audio_input_schema = {
            "type": "object",
            "required": ["audios"],
            "properties": {"audios": {"type": "array"}},
        }
        audio_ann_schema = {
            "type": "object",
            "required": ["transcript"],
            "properties": {"transcript": {"type": "string"}},
        }
        tpl_audio_id, tpl_audio_ver = _create_published_template(
            client, ws_id, admin_h, "Multi-Audio ASR", audio_input_schema, audio_ann_schema
        )
        tpl_other_id, tpl_other_ver = _create_published_template(
            client,
            ws_id,
            admin_h,
            "Other Template",
            {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
            {"type": "object", "required": ["tag"], "properties": {"tag": {"type": "string"}}},
        )

        folder = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "ASR Root"},
            headers=admin_h,
        ).json()
        ds_train = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": tpl_audio_id, "name": "ASR Train Pool"},
            headers=admin_h,
        ).json()
        ds_test = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": tpl_audio_id, "name": "ASR Test Pool"},
            headers=admin_h,
        ).json()

        batch_audio = _setup_batch_with_review(client, ws_id, admin_h, admin_id, tpl_audio_ver, "Audio Batch")
        imp_a = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_audio['batch_id']}/samples",
            json={
                "samples": [
                    {"stable_sample_key": "utt-001", "input_payload": {"audios": [audio_a_v1]}},
                    {"stable_sample_key": "utt-002", "input_payload": {"audios": [audio_b]}},
                ]
            },
            headers=admin_h,
        )
        assert imp_a.status_code == 201, imp_a.text
        accepted_audio = _annotate_and_accept_all(
            client,
            ws_id,
            admin_h,
            batch_audio,
            {"utt-001": {"transcript": "first"}, "utt-002": {"transcript": "second"}},
            tag="aud",
        )

        # Also create an accepted item under a DIFFERENT template
        batch_other = _setup_batch_with_review(client, ws_id, admin_h, admin_id, tpl_other_ver, "Other Batch")
        imp_o = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_other['batch_id']}/samples",
            json={"samples": [{"stable_sample_key": "other-001", "input_payload": {"text": "hi"}}]},
            headers=admin_h,
        )
        assert imp_o.status_code == 201, imp_o.text
        accepted_other = _annotate_and_accept_all(
            client, ws_id, admin_h, batch_other, {"other-001": {"tag": "greeting"}}, tag="oth"
        )

        # D1: Cross-template revision rejected atomically (dataset stays empty)
        bad_reg = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            json={
                "accepted_revision_ids": [accepted_audio["utt-001"], accepted_other["other-001"]],
                "idempotency_key": "reg-bad",
            },
            headers=admin_h,
        )
        assert bad_reg.status_code == 422
        assert bad_reg.json()["code"] == "datasets.template_mismatch"
        assert client.get(f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}", headers=admin_h).json()["member_count"] == 0

        # Valid regression + idempotency
        reg_ok = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            json={
                "accepted_revision_ids": [accepted_audio["utt-001"], accepted_audio["utt-002"]],
                "idempotency_key": "reg-ok-1",
            },
            headers=admin_h,
        )
        assert reg_ok.status_code == 200
        assert len(reg_ok.json()) == 2

        reg_replay = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/regress",
            json={"accepted_revision_ids": [accepted_audio["utt-001"]], "idempotency_key": "reg-ok-2"},
            headers=admin_h,
        )
        assert reg_replay.status_code == 200
        assert len(reg_replay.json()) == 2

        members_by_key = {m["stable_sample_key"]: m["source_item_id"] for m in reg_ok.json()}

        # D2 & D3: Publish train v1 (only utt-001) under split_batch_id="split-2026"
        v1 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            json={
                "purpose": "train",
                "split_batch_id": "split-2026",
                "split_seed": 42,
                "source_item_ids": [members_by_key["utt-001"]],
            },
            headers=admin_h,
        )
        assert v1.status_code == 201, v1.text
        v1_body = v1.json()
        assert v1_body["version_number"] == 1
        assert v1_body["member_count"] == 1
        assert v1_body["rule_version"] == "cedar-manifest-v1"

        items_url = f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/items"
        page = client.get(f"{items_url}/page?limit=1&offset=1", headers=admin_h).json()
        assert page == {"total": 2, "items": [{"source_item_id": members_by_key["utt-002"], "stable_sample_key": "utt-002", "draft_version": 0}]}
        assert client.get(f"{items_url}/page?limit=0", headers=admin_h).status_code == 422
        frozen_params = {"version_id": v1_body["id"]}
        assert client.get(f"{items_url}/page", params=frozen_params, headers=admin_h).json()["total"] == 1
        detail = client.get(f"{items_url}/{members_by_key['utt-001']}", params=frozen_params, headers=admin_h).json()
        assert detail["template_version_id"] == str(tpl_audio_ver)
        assert client.get(f"{items_url}/{members_by_key['utt-002']}", params=frozen_params, headers=admin_h).status_code == 404

        for suffix in ("page", members_by_key["utt-001"]):
            assert client.get(f"{items_url}/{suffix}", headers=env["alice_headers"]).status_code == 404
        assert client.get(f"{items_url}/page?offset=100", headers=admin_h).json()["items"] == []

        # Publish derived v2 referencing parent_version_id=v1.id (with both utt-001 & utt-002, new split batch)
        v2 = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_train['id']}/versions",
            json={"purpose": "train", "parent_version_id": v1_body["id"]},
            headers=admin_h,
        )
        assert v2.status_code == 201
        v2_body = v2.json()
        assert v2_body["version_number"] == 2
        assert v2_body["parent_version_id"] == v1_body["id"]
        assert v2_body["member_count"] == 2
        assert v2_body["manifest_digest"] != v1_body["manifest_digest"]

        # Re-read v1: frozen manifest_digest and member list are untouched
        v1_reread = client.get(f"/api/workspaces/{ws_id}/datasets/versions/{v1_body['id']}", headers=admin_h).json()
        assert v1_reread["manifest_digest"] == v1_body["manifest_digest"]
        assert v1_reread["member_count"] == 1

        # D3: Regress utt-001 & utt-002 into ds_test; publishing test with overlapping utt-001 in split-2026 fails 409!
        client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/regress",
            json={
                "accepted_revision_ids": [accepted_audio["utt-001"], accepted_audio["utt-002"]],
                "idempotency_key": "reg-test",
            },
            headers=admin_h,
        )
        overlap_res = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/versions",
            json={
                "purpose": "test",
                "split_batch_id": "split-2026",
                "source_item_ids": [members_by_key["utt-001"], members_by_key["utt-002"]],
            },
            headers=admin_h,
        )
        assert overlap_res.status_code == 409
        assert overlap_res.json()["code"] == "datasets.split_overlap"
        assert overlap_res.json()["details"] == [{"stable_sample_key": "utt-001"}]

        # Disjoint test split (only utt-002) succeeds!
        disjoint_res = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds_test['id']}/versions",
            json={
                "purpose": "test",
                "split_batch_id": "split-2026",
                "split_seed": 42,
                "source_item_ids": [members_by_key["utt-002"]],
            },
            headers=admin_h,
        )
        assert disjoint_res.status_code == 201
        assert disjoint_res.json()["purpose"] == "test"


def test_d4_d5_csv_split_multiaudio_import_reverse_export_local_s3_and_cli(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_workspace_and_users(client)
        ws_id, admin_id = env["ws_id"], env["admin_id"]
        admin_h, alice_h, alice_id = env["admin_headers"], env["alice_headers"], env["alice_id"]

        # 1. Upload two local S3 audio blobs (a.wav, b.wav)
        up_a = client.put(
            f"/api/workspaces/{ws_id}/storage/objects/raw/a.wav",
            content=b"RIFF-fake-audio-A",
            headers={**admin_h, "Content-Type": "audio/wav"},
        )
        up_b = client.put(
            f"/api/workspaces/{ws_id}/storage/objects/raw/b.wav",
            content=b"RIFF-fake-audio-B",
            headers={**admin_h, "Content-Type": "audio/wav"},
        )
        assert up_a.status_code == 200 and up_b.status_code == 200
        asset_a = {**up_a.json(), "filename": "a.wav"}
        asset_b = {**up_b.json(), "filename": "b.wav"}

        # Verify presigned download URL for uploaded audio works & tampered signature returns 403
        dl_a = client.get(asset_a["download_url"])
        assert dl_a.status_code == 200
        assert dl_a.content == b"RIFF-fake-audio-A"
        assert client.get(asset_a["download_url"] + "tampered").status_code == 403

        # 2. Create Multi-Audio + Timing template and batch
        tpl_id, tpl_ver = _create_published_template(
            client,
            ws_id,
            admin_h,
            "Multi-Track Audio",
            {
                "type": "object",
                "required": ["audios"],
                "properties": {"audios": {"type": "array"}},
            },
            {
                "type": "object",
                "required": ["transcript", "begin_sec"],
                "properties": {
                    "transcript": {"type": "string"},
                    "begin_sec": {"type": "number"},
                    "quality": {"type": "string"},
                },
            },
        )
        batch_info = _setup_batch_with_review(client, ws_id, admin_h, admin_id, tpl_ver, "CSV Preann Batch")

        # 3. D5: CSV with multi-audio column `a.wav|b.wav` using split + bind_media + scale(ms -> sec) + enum_map
        csv_content = "sample_id,audios,text,start_ms,q_code\ncall-001,a.wav|b.wav,hello dual track,1250,1\n"
        import_payload = {
            "file_format": "csv",
            "content": csv_content,
            "sample_key_field": "sample_id",
            "input_mapping": {
                "audios": {"source": "audios", "op": "split", "delimiter": "|", "bind_media": True},
            },
            "annotation_mapping": {
                "transcript": "text",
                "begin_sec": {"source": "start_ms", "op": "scale", "factor": 0.001},
                "quality": {"source": "q_code", "op": "enum_map", "mapping": {"1": "clean", "2": "noisy"}},
            },
            "media_assets": {
                "a.wav": {"filename": "a.wav", "storage_key": asset_a["storage_key"], "sha256": asset_a["sha256"]},
                "b.wav": {"filename": "b.wav", "storage_key": asset_b["storage_key"], "sha256": asset_b["sha256"]},
            },
            "preview_only": True,
        }

        # Preview mode does NOT write to DB
        preview = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_info['batch_id']}/import-preannotations",
            json=import_payload,
            headers=admin_h,
        )
        assert preview.status_code == 201, preview.text
        preview_item = preview.json()[0]
        assert len(preview_item["input_payload"]["audios"]) == 2
        assert preview_item["input_payload"]["audios"][0]["sha256"] == asset_a["sha256"]
        assert preview_item["input_payload"]["audios"][1]["sha256"] == asset_b["sha256"]
        assert preview_item["annotation_payload"] == {
            "transcript": "hello dual track",
            "begin_sec": 1.25,
            "quality": "clean",
        }
        assert preview_item["work_item_id"] is None

        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            assert session.scalar(select(func.count(SourceItem.id))) == 0
        finally:
            session.close()

        # Confirmed import creates SourceItem + baseline pre-annotation echoed on claim
        import_payload["preview_only"] = False
        confirmed = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_info['batch_id']}/import-preannotations",
            json=import_payload,
            headers=admin_h,
        )
        assert confirmed.status_code == 201
        assert confirmed.json()[0]["baseline_revision_id"] is not None

        claim_a = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_info['batch_id']}/claims/next",
            json={"step_id": batch_info["annotate_step_id"], "idempotency_key": "d5-claim"},
            headers=admin_h,
        ).json()["attempts"][0]
        assert len(claim_a["input_payload"]["audios"]) == 2
        assert claim_a["input_revision_payload"] == {
            "transcript": "hello dual track",
            "begin_sec": 1.25,
            "quality": "clean",
        }

        # Annotator refines transcript, reviewer approves
        sub = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_a['id']}/submit",
            json={
                "payload": {"transcript": "hello dual track verified", "begin_sec": 1.25, "quality": "clean"},
                "lease_generation": claim_a["lease_generation"],
                "idempotency_key": "d5-sub",
            },
            headers=admin_h,
        )
        assert sub.status_code == 200
        claim_r = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_info['batch_id']}/claims/next",
            json={"step_id": batch_info["review_step_id"], "idempotency_key": "d5-rev-claim"},
            headers=admin_h,
        ).json()["attempts"][0]
        rev_ok = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim_r['id']}/review",
            json={
                "approved": True,
                "lease_generation": claim_r["lease_generation"],
                "idempotency_key": "d5-rev-ok",
            },
            headers=admin_h,
        )
        assert rev_ok.status_code == 200, rev_ok.text
        accepted_rev_id = claim_r["input_revision_id"]

        # 4. Regress into dataset, grant Alice access, publish version, and export with REVERSE mapping to CSV
        folder = client.post(
            f"/api/workspaces/{ws_id}/dataset-folders",
            json={"name": "Exportable Audio"},
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/dataset-folders/{folder['id']}/members",
            json={"user_id": alice_id},
            headers=admin_h,
        )
        ds = client.post(
            f"/api/workspaces/{ws_id}/datasets",
            json={"folder_id": folder["id"], "template_id": tpl_id, "name": "Dual Track Corpus"},
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds['id']}/regress",
            json={"accepted_revision_ids": [accepted_rev_id], "idempotency_key": "reg-dual"},
            headers=admin_h,
        )
        ver = client.post(
            f"/api/workspaces/{ws_id}/datasets/{ds['id']}/versions",
            json={"purpose": "train"},
            headers=admin_h,
        ).json()

        reverse_mapping = {
            "sample_id": "sample_key",
            "audios": {"source": "input.audios", "op": "join", "delimiter": "|"},
            "text": "annotation.transcript",
            "start_ms": {"source": "annotation.begin_sec", "op": "scale", "factor": 1000},
            "q_code": {"source": "annotation.quality", "op": "enum_map", "mapping": {"clean": "1", "noisy": "2"}},
        }
        exp = client.post(
            f"/api/workspaces/{ws_id}/exports",
            json={
                "dataset_version_id": ver["id"],
                "recipe_name": "Whisper Dual-Track CSV",
                "export_format": "csv",
                "field_mapping": reverse_mapping,
                "notes": "Reverse mapped back to external CSV",
            },
            headers=alice_h,
        )
        assert exp.status_code == 201, exp.text
        queued_exp = exp.json()
        assert queued_exp["status"] == "pending"
        assert queued_exp["job_id"] is not None
        assert queued_exp["requested_by_username"] == "alice"

        exp_detail = client.get(f"/api/workspaces/{ws_id}/exports/{queued_exp['id']}", headers=alice_h)
        assert exp_detail.status_code == 200, exp_detail.text
        exp_body = exp_detail.json()
        assert exp_body["status"] == "ready"
        assert exp_body["progress_percent"] == 100
        assert exp_body["manifest_digest"] == ver["manifest_digest"]
        assert exp_body["download_url"]

        # Download ZIP via local S3 presigned URL and verify SHA-256 + reverse-mapped CSV inside ZIP
        dl = client.get(exp_body["download_url"])
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "application/zip"
        assert hashlib.sha256(dl.content).hexdigest() == exp_body["artifact_digest"]

        with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
            csv_names = [n for n in zf.namelist() if n.endswith(".csv")]
            assert len(csv_names) == 1
            csv_text = zf.read(csv_names[0]).decode("utf-8")
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        assert len(rows) == 1
        assert rows[0]["sample_id"] == "call-001"
        assert rows[0]["audios"] == "a.wav|b.wav"
        assert rows[0]["text"] == "hello dual track verified"
        assert float(rows[0]["start_ms"]) == 1250.0
        assert rows[0]["q_code"] == "1"

        # Revoking Alice's folder access blocks re-fetching ExportRecord / re-issuing presigned URL (404)
        client.delete(
            f"/api/workspaces/{ws_id}/dataset-folders/{folder['id']}/members/{alice_id}",
            headers=admin_h,
        )
        assert client.get(f"/api/workspaces/{ws_id}/exports/{exp_body['id']}", headers=alice_h).status_code == 404

        # 5. CLI `cedar dataset list | publish | export` end-to-end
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

        mapping_file = tmp_path / "reverse_map.json"
        mapping_file.write_text(json.dumps(reverse_mapping), encoding="utf-8")

        with patch.object(cli, "api_request", side_effect=fake_api_request):
            with patch.object(sys, "argv", ["cedar", "login", "--username", "admin", "--password", "AdminPass123!"]):
                assert cli.main() == 0
            capsys.readouterr()

            with patch.object(sys, "argv", ["cedar", "dataset", "list"]):
                assert cli.main() == 0
            listed = json.loads(capsys.readouterr().out)
            assert listed["total"] == 1
            assert listed["items"][0]["id"] == ds["id"]

            with patch.object(
                sys,
                "argv",
                ["cedar", "dataset", "publish", "--dataset", ds["id"], "--purpose", "test"],
            ):
                assert cli.main() == 0
            pub_cli = json.loads(capsys.readouterr().out)
            assert pub_cli["version_number"] == 2

            with patch.object(
                sys,
                "argv",
                [
                    "cedar",
                    "dataset",
                    "export",
                    "--version",
                    pub_cli["id"],
                    "--recipe",
                    "CLI Export",
                    "--format",
                    "jsonl",
                    "--mapping-file",
                    str(mapping_file),
                ],
            ):
                assert cli.main() == 0
            exp_cli = json.loads(capsys.readouterr().out)
            assert exp_cli["status"] == "ready"
            dl_cli = client.get(exp_cli["download_url"])
            assert dl_cli.status_code == 200
            with zipfile.ZipFile(io.BytesIO(dl_cli.content)) as zf:
                jsonl_names = [n for n in zf.namelist() if n.endswith(".jsonl")]
                assert len(jsonl_names) == 1
                jsonl_text = zf.read(jsonl_names[0]).decode("utf-8")
            exported_json = json.loads(jsonl_text.strip())
            assert exported_json["audios"] == "a.wav|b.wav"
            assert exported_json["start_ms"] == 1250.0
