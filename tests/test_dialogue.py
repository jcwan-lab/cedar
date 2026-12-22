from collections.abc import Generator
import copy
import json
import os
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.workflow import SourceItem
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.cli import __main__ as cli
from packages.contracts.dialogue import compute_graph_digest
from packages.contracts.templates import BUILTIN_DIALOGUE_VERSION_V1_ID

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "harness" / "plan" / "release_1.0.0" / "fixtures"
GOLDEN_BRANCHES = FIXTURES / "dialogue-branches.json"
EXCHANGE_DIR = FIXTURES / "dialogue-exchange"

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_dialogue_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path))
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE graph_revisions, active_time_intervals, work_item_skips, "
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


def _setup_dialogue_project(client: TestClient) -> dict[str, Any]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    token = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = client.post("/api/admin/workspaces", json={"slug": "dlg", "name": "Dialogue WS"}, headers=headers).json()
    ws_id = ws["id"]
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=headers,
    )

    proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "Dialogue Proj"}, headers=headers).json()
    client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members",
        json={"user_id": str(admin.id), "role": "annotator"},
        headers=headers,
    )
    client.post(
        f"/api/workspaces/{ws_id}/projects/{proj['id']}/roles/members",
        json={"user_id": str(admin.id), "role": "reviewer"},
        headers=headers,
    )

    def _make_batch(name: str) -> tuple[str, str]:
        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj['id']}/batches",
            json={"name": name, "template_version_id": str(BUILTIN_DIALOGUE_VERSION_V1_ID)},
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
        return batch["id"], steps[0]["id"]

    return {"ws_id": ws_id, "headers": headers, "proj_id": proj["id"], "make_batch": _make_batch}


def test_g1_g2_g3_golden_branch_roundtrip_diff_and_corrupt_rollback() -> None:
    golden_graph = json.loads(GOLDEN_BRANCHES.read_text(encoding="utf-8"))

    with TestClient(create_app()) as client:
        env = _setup_dialogue_project(client)
        ws_id, headers = env["ws_id"], env["headers"]
        batch1_id, step1_id = env["make_batch"]("Batch 1")
        batch2_id, _ = env["make_batch"]("Empty Target Batch")

        # G1: Import golden graph -> claim -> submit -> export -> re-import into empty batch
        sample_line = json.dumps(
            {
                "sample_key": "order-001",
                "template_id": "builtin.dialogue",
                "template_version": "1",
                "input": {},
                "annotation": {"graph": golden_graph},
            },
            ensure_ascii=False,
        )
        imp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{batch1_id}/import-package",
            json={"mode": "full_package", "content": sample_line},
            headers=headers,
        )
        assert imp.status_code == 201
        assert len(imp.json()) == 1

        claimed = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch1_id}/claims/next",
            json={"step_id": step1_id, "idempotency_key": "g1-claim"},
            headers=headers,
        ).json()["attempts"][0]
        assert claimed["input_revision_payload"]["graph"]["edges"] == golden_graph["edges"]

        submitted = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claimed['id']}/submit",
            json={
                "payload": {"graph": golden_graph},
                "lease_generation": claimed["lease_generation"],
                "idempotency_key": "g1-sub",
            },
            headers=headers,
        )
        assert submitted.status_code == 200
        rev_id = submitted.json()["attempt"]["submitted_revision_id"]

        exported = client.post(
            f"/api/workspaces/{ws_id}/dialogue/export",
            json={"revision_ids": [rev_id]},
            headers=headers,
        )
        assert exported.status_code == 200
        pkg = exported.json()

        # Re-import exported package into empty batch and compare all 5 edges & ports
        reimp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{batch2_id}/import-package",
            json={"mode": "full_package", "content": pkg["samples_jsonl"]},
            headers=headers,
        )
        assert reimp.status_code == 201
        reimp_rev_id = reimp.json()[0]["baseline_revision_id"]
        reloaded = client.get(
            f"/api/workspaces/{ws_id}/dialogue/revisions/{reimp_rev_id}",
            headers=headers,
        ).json()["graph_snapshot"]

        diff_same = client.post(
            f"/api/workspaces/{ws_id}/dialogue/diff",
            json={"left": golden_graph, "right": reloaded},
            headers=headers,
        ).json()
        assert diff_same["identical"] is True
        assert diff_same["left_digest"] == compute_graph_digest(golden_graph)
        assert len(reloaded["edges"]) == 5

        # G2: Swapping ports, changing order, or dropping lateral edge MUST be detected
        swapped = copy.deepcopy(golden_graph)
        swapped["edges"][0]["source_port"] = "out:left"
        swapped["edges"][1]["source_port"] = "out:right"
        diff_ports = client.post(
            f"/api/workspaces/{ws_id}/dialogue/diff",
            json={"left": golden_graph, "right": swapped},
            headers=headers,
        ).json()
        assert diff_ports["identical"] is False
        assert any("branch-delivery" in d for d in diff_ports["differences"])

        no_lateral = copy.deepcopy(golden_graph)
        no_lateral["edges"] = [e for e in no_lateral["edges"] if e["kind"] != "lateral"]
        diff_lat = client.post(
            f"/api/workspaces/{ws_id}/dialogue/diff",
            json={"left": golden_graph, "right": no_lateral},
            headers=headers,
        ).json()
        assert diff_lat["identical"] is False
        assert any("edge removed: switch" in d for d in diff_lat["differences"])

        # G3: Importing a batch containing a corrupted graph (nonexistent port) rolls back entire import!
        bad_batch_id, _ = env["make_batch"]("Corrupt Rollback Batch")
        corrupt = copy.deepcopy(golden_graph)
        corrupt["edges"][0]["target_port"] = "in:nonexistent"
        two_lines = "\n".join(
            [
                sample_line,
                json.dumps(
                    {
                        "sample_key": "order-broken",
                        "template_id": "builtin.dialogue",
                        "template_version": "1",
                        "input": {},
                        "annotation": {"graph": corrupt},
                    }
                ),
            ]
        )
        bad_imp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{bad_batch_id}/import-package",
            json={"mode": "full_package", "content": two_lines},
            headers=headers,
        )
        assert bad_imp.status_code == 422
        assert any(d["code"] == "dialogue.invalid_port" for d in bad_imp.json()["details"])

        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            count_in_bad_batch = session.scalar(
                select(func.count(SourceItem.id)).where(SourceItem.batch_id == bad_batch_id)
            )
            assert count_in_bad_batch == 0
        finally:
            session.close()


def test_g4_g5_dual_export_tool_dialogue_revision_isolation_and_cli(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    golden_samples_jsonl = (EXCHANGE_DIR / "samples.jsonl").read_text(encoding="utf-8")
    golden_convs = [
        json.loads(line)
        for line in (EXCHANGE_DIR / "conversations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    with TestClient(create_app()) as client:
        env = _setup_dialogue_project(client)
        ws_id, headers = env["ws_id"], env["headers"]
        batch_id, step_id = env["make_batch"]("Exchange Batch")

        # G4: Import golden 2-sample exchange package (branches + tool-use)
        imp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{batch_id}/import-package",
            json={"mode": "full_package", "content": golden_samples_jsonl},
            headers=headers,
        )
        assert imp.status_code == 201
        items = imp.json()
        assert len(items) == 2
        rev_ids = [items[0]["baseline_revision_id"], items[1]["baseline_revision_id"]]

        # Export both as cedar-exchange-v1 + OpenAI JSONL -> verify exact match with golden conversations.jsonl
        exp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/export",
            json={"revision_ids": rev_ids},
            headers=headers,
        )
        assert exp.status_code == 200
        exp_body = exp.json()
        exported_convs = [
            json.loads(line) for line in exp_body["conversations_jsonl"].splitlines() if line.strip()
        ]
        assert len(exported_convs) == 3
        assert exported_convs == golden_convs
        assert exp_body["manifest"]["format"] == "cedar-exchange-v1"
        assert len(exp_body["manifest"]["paths"]) == 3

        # Standard OpenAI JSONL re-import yields 3 linear graphs
        linear_batch_id, _ = env["make_batch"]("Linear Preview Batch")
        lin_imp = client.post(
            f"/api/workspaces/{ws_id}/dialogue/batches/{linear_batch_id}/import-package",
            json={"mode": "openai_jsonl", "content": exp_body["conversations_jsonl"]},
            headers=headers,
        )
        assert lin_imp.status_code == 201
        assert len(lin_imp.json()) == 3

        # G5: Modify port in R2 while R1 remains unchanged; failed submit preserves draft; replay creates single revision
        claim1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch_id}/claims/next",
            json={"step_id": step_id, "idempotency_key": "g5-c1"},
            headers=headers,
        ).json()["attempts"][0]
        r1_id = claim1["input_revision_id"]
        r1_graph = claim1["input_revision_payload"]["graph"]

        # Save valid draft first
        draft = client.put(
            f"/api/workspaces/{ws_id}/attempts/{claim1['id']}/draft",
            json={
                "payload": {"graph": r1_graph},
                "expected_version": 0,
                "lease_generation": claim1["lease_generation"],
                "request_id": "g5-d1",
            },
            headers=headers,
        )
        assert draft.status_code == 200

        # Submitting invalid graph fails 422 AND leaves draft recoverable
        broken_graph = copy.deepcopy(r1_graph)
        broken_graph["edges"][0]["target_port"] = "in:missing"
        bad_sub = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim1['id']}/submit",
            json={
                "payload": {"graph": broken_graph},
                "lease_generation": claim1["lease_generation"],
                "expected_draft_version": 1,
                "idempotency_key": "g5-bad",
            },
            headers=headers,
        )
        assert bad_sub.status_code == 422

        # Submit modified valid R2 (change confirm merge-b target_port from in:right -> in:left)
        r2_graph = copy.deepcopy(r1_graph)
        for edge in r2_graph["edges"]:
            if edge["id"] == "merge-b":
                edge["target_port"] = "in:left"
        sub_r2 = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim1['id']}/submit",
            json={
                "payload": {"graph": r2_graph},
                "lease_generation": claim1["lease_generation"],
                "expected_draft_version": 1,
                "idempotency_key": "g5-r2",
            },
            headers=headers,
        )
        assert sub_r2.status_code == 200
        r2_id = sub_r2.json()["attempt"]["submitted_revision_id"]

        # Replay produces exact same R2 revision without duplicating GraphRevision
        sub_r2_replay = client.post(
            f"/api/workspaces/{ws_id}/attempts/{claim1['id']}/submit",
            json={
                "payload": {"graph": r2_graph},
                "lease_generation": claim1["lease_generation"],
                "expected_draft_version": 1,
                "idempotency_key": "g5-r2",
            },
            headers=headers,
        )
        assert sub_r2_replay.json()["attempt"]["submitted_revision_id"] == r2_id

        # R1 export still reads old port (in:right), R2 reads new port (in:left)
        r1_read = client.get(f"/api/workspaces/{ws_id}/dialogue/revisions/{r1_id}", headers=headers).json()
        r2_read = client.get(f"/api/workspaces/{ws_id}/dialogue/revisions/{r2_id}", headers=headers).json()
        assert next(e for e in r1_read["graph_snapshot"]["edges"] if e["id"] == "merge-b")["target_port"] == "in:right"
        assert next(e for e in r2_read["graph_snapshot"]["edges"] if e["id"] == "merge-b")["target_port"] == "in:left"

        # CLI dialogue validate & export roundtrip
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
            with patch.object(sys, "argv", ["cedar", "login", "--username", "admin", "--password", "AdminPass123!"]):
                assert cli.main() == 0
            capsys.readouterr()

            with patch.object(sys, "argv", ["cedar", "dialogue", "validate", str(GOLDEN_BRANCHES)]):
                assert cli.main() == 0
            assert json.loads(capsys.readouterr().out)["valid"] is True

            out_dir = tmp_path / "exported_pkg"
            with patch.object(
                sys,
                "argv",
                ["cedar", "dialogue", "export", "--revisions", f"{r1_id},{r2_id}", "--out-dir", str(out_dir)],
            ):
                assert cli.main() == 0
            capsys.readouterr()
            assert (out_dir / "manifest.json").exists()
            assert (out_dir / "samples.jsonl").exists()
            assert (out_dir / "conversations.jsonl").exists()
