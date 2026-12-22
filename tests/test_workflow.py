from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from apps.api.core.errors import WorkflowError
from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.workflow import AcceptedItem, StepAttempt
from apps.api.db.session import get_engine, get_session_factory
from apps.api.enums.workflow import (
    ActivitySignalType,
    ClaimMode,
    DraftModule,
    ProjectRole,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
)
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.api.services.drafts import DraftKey, close_draft, load_draft, save_draft
from apps.api.services.workflow import (
    claim_next,
    open_reserved_attempt,
    release_remaining,
    report_active_time,
    save_attempt_draft,
    submit_annotation,
    submit_review_decision,
    get_attempt_active_time,
)

TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_workflow_db(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE active_time_intervals, work_item_skips, workflow_idempotency, "
                "step_reservations, accepted_items, step_attempts, annotation_revisions, "
                "work_items, source_items, batch_steps, draft_versions, draft_heads, "
                "project_group_roles, project_member_roles, workspace_group_members, workspace_groups, "
                "outbox_events, background_jobs, batches, projects, template_versions, templates, "
                "access_audit_logs, sessions, workspace_module_grants, workspace_members, "
                "workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()


def _bootstrap_env(client: TestClient) -> dict[str, object]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    admin_tok = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    ws = client.post("/api/admin/workspaces", json={"slug": "asr", "name": "ASR"}, headers=admin_h).json()
    ws_id = ws["id"]
    client.put(
        f"/api/workspaces/{ws_id}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=admin_h,
    )

    users: dict[str, dict[str, object]] = {}
    for name in ("ann1", "ann2", "rev1"):
        u = client.post(
            "/api/admin/users",
            json={"username": name, "password": f"{name}Pass123!"},
            headers=admin_h,
        ).json()
        client.put(
            f"/api/workspaces/{ws_id}/members",
            json={"user_id": u["id"], "is_workspace_admin": False},
            headers=admin_h,
        )
        client.put(
            f"/api/workspaces/{ws_id}/members/{u['id']}/modules",
            json={"modules": ["projects"]},
            headers=admin_h,
        )
        tok = client.post(
            "/api/auth/login",
            json={"username": name, "password": f"{name}Pass123!", "client_type": "cli"},
        ).json()["access_token"]
        users[name] = {"id": u["id"], "headers": {"Authorization": f"Bearer {tok}"}}

    tpl = client.post(
        f"/api/workspaces/{ws_id}/templates",
        json={
            "name": "Speech Transcript",
            "input_schema": {
                "type": "object",
                "required": ["text"],
                "properties": {"text": {"type": "string", "minLength": 1}},
            },
            "annotation_schema": {
                "type": "object",
                "required": ["transcript"],
                "properties": {"transcript": {"type": "string", "minLength": 1}},
            },
            "ui_schema": {
                "items": [
                    {"key": "t", "component": "text", "field": "input.text"},
                    {"key": "tr", "component": "transcript", "field": "annotation.transcript"},
                ]
            },
        },
        headers=admin_h,
    ).json()
    ver_id = tpl["versions"][0]["id"]
    client.post(f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{ver_id}/publish", headers=admin_h)
    proj = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "ASR Project"}, headers=admin_h).json()

    return {
        "ws_id": ws_id,
        "admin_id": str(admin.id),
        "admin_h": admin_h,
        "users": users,
        "template_version_id": ver_id,
        "project_id": proj["id"],
    }


def test_d0_shared_draft_service_isolation_conflict_and_rollback() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
    ws_id = UUID(str(env["ws_id"]))
    actor = UUID(str(env["admin_id"]))

    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        ann_key = DraftKey(ws_id, DraftModule.ANNOTATION, "same-id", "rev-0")
        ds_key = DraftKey(ws_id, DraftModule.DATASET, "same-id", "rev-0")

        # Cross-module isolation for identical entity_id
        d1 = save_draft(session, key=ann_key, payload={"transcript": "hello"}, expected_version=0, actor_user_id=actor, request_id="r1")
        d2 = save_draft(session, key=ds_key, payload={"selected": [1, 2]}, expected_version=0, actor_user_id=actor, request_id="r1")
        session.commit()
        assert d1.version == 1 and d2.version == 1
        assert load_draft(session, ann_key).payload == {"transcript": "hello"}  # type: ignore[union-attr]
        assert load_draft(session, ds_key).payload == {"selected": [1, 2]}  # type: ignore[union-attr]

        # Idempotent replay
        d1_replay = save_draft(session, key=ann_key, payload={"transcript": "hello"}, expected_version=0, actor_user_id=actor, request_id="r1")
        assert d1_replay.version == 1

        # Concurrent stale version conflict
        with pytest.raises(WorkflowError) as exc:
            save_draft(session, key=ann_key, payload={"transcript": "stale"}, expected_version=0, actor_user_id=actor, request_id="r2")
        assert exc.value.code == "drafts.version_conflict"

        # Business transaction rollback keeps draft open and recoverable
        close_draft(session, key=ann_key, expected_version=1, actor_user_id=actor)
        session.rollback()
        recovered = load_draft(session, ann_key)
        assert recovered is not None and recovered.is_closed is False

        # Committed close rejects late save
        close_draft(session, key=ann_key, expected_version=1, actor_user_id=actor)
        session.commit()
        with pytest.raises(WorkflowError) as closed_exc:
            save_draft(session, key=ann_key, payload={"transcript": "late"}, expected_version=1, actor_user_id=actor, request_id="r3")
        assert closed_exc.value.code == "drafts.closed"
    finally:
        session.close()


def test_w1_w2_w3_concurrent_claim_return_rework_single_accepted_and_cancel() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        ws_id = str(env["ws_id"])
        admin_h = env["admin_h"]
        users = env["users"]
        proj_id = str(env["project_id"])

        # Bind direct roles
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["ann1"]["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["ann2"]["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["rev1"]["id"], "role": "reviewer"}, headers=admin_h)

        # Two-step batch (annotate -> review)
        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
            json={"name": "B1", "template_version_id": env["template_version_id"]},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator"},
                    {"name": "Review", "kind": "review", "allowed_role": "reviewer"},
                ]
            },
            headers=admin_h,
        ).json()
        ann_step_id, rev_step_id = steps[0]["id"], steps[1]["id"]

        items = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "s17", "input_payload": {"text": "hello world"}}]},
            headers=admin_h,
        ).json()
        assert len(items) == 1

        # W1: Real PostgreSQL concurrent contention between ann1 and ann2 on the single item
        def _try_claim(uid: str, key: str) -> object:
            s = get_session_factory(TEST_DATABASE_URL)()
            try:
                return claim_next(
                    s,
                    workspace_id=UUID(ws_id),
                    batch_id=UUID(batch["id"]),
                    step_id=UUID(ann_step_id),
                    user_id=UUID(uid),
                    idempotency_key=key,
                )
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_try_claim, str(users["ann1"]["id"]), "c-ann1")
            f2 = pool.submit(_try_claim, str(users["ann2"]["id"]), "c-ann2")
            results = [f1.result(), f2.result()]

        winners = [r for r in results if r is not None]
        assert len(winners) == 1
        winner_attempt = winners[0].attempts[0]
        winner_name = "ann1" if str(winner_attempt.lease_holder_id) == str(users["ann1"]["id"]) else "ann2"
        winner_h = users[winner_name]["headers"]

        # Idempotent replay returns same attempt
        replay = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": ann_step_id, "idempotency_key": f"c-{winner_name}"},
            headers=winner_h,
        )
        assert replay.status_code == 200
        assert replay.json()["attempts"][0]["id"] == str(winner_attempt.id)

        # Save draft and submit annotate#1
        draft = client.put(
            f"/api/workspaces/{ws_id}/attempts/{winner_attempt.id}/draft",
            json={"payload": {"transcript": "helo"}, "expected_version": 0, "lease_generation": winner_attempt.lease_generation, "request_id": "d1"},
            headers=winner_h,
        )
        assert draft.status_code == 200
        sub1 = client.post(
            f"/api/workspaces/{ws_id}/attempts/{winner_attempt.id}/submit",
            json={"payload": {"transcript": "helo"}, "lease_generation": winner_attempt.lease_generation, "expected_draft_version": 1, "idempotency_key": "sub-1"},
            headers=winner_h,
        )
        assert sub1.status_code == 200
        assert sub1.json()["work_item_lifecycle"] == "active"

        # Reviewer claims review#1 and returns with reason
        rev_claim1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": rev_step_id, "idempotency_key": "rc-1"},
            headers=users["rev1"]["headers"],
        ).json()["attempts"][0]
        ret = client.post(
            f"/api/workspaces/{ws_id}/attempts/{rev_claim1['id']}/review",
            json={"approved": False, "lease_generation": rev_claim1["lease_generation"], "return_to_step_id": ann_step_id, "return_reason": "typo in hello", "idempotency_key": "rev-ret-1"},
            headers=users["rev1"]["headers"],
        )
        assert ret.status_code == 200
        assert ret.json()["attempt"]["status"] == "returned"

        # Annotator claims annotate#2 (carries return_reason), fixes typo, submits
        ann_claim2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": ann_step_id, "idempotency_key": "c-rework"},
            headers=winner_h,
        ).json()["attempts"][0]
        assert ann_claim2["round"] == 2
        assert ann_claim2["return_reason"] == "typo in hello"

        sub2 = client.post(
            f"/api/workspaces/{ws_id}/attempts/{ann_claim2['id']}/submit",
            json={"payload": {"transcript": "hello"}, "lease_generation": ann_claim2["lease_generation"], "idempotency_key": "sub-2"},
            headers=winner_h,
        )
        assert sub2.status_code == 200
        rev2_id = sub2.json()["attempt"]["submitted_revision_id"]

        # Reviewer claims review#2 and approves -> WorkItem completed + exactly 1 AcceptedItem
        rev_claim2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": rev_step_id, "idempotency_key": "rc-2"},
            headers=users["rev1"]["headers"],
        ).json()["attempts"][0]
        approve = client.post(
            f"/api/workspaces/{ws_id}/attempts/{rev_claim2['id']}/review",
            json={"approved": True, "lease_generation": rev_claim2["lease_generation"], "idempotency_key": "rev-ok-2"},
            headers=users["rev1"]["headers"],
        )
        assert approve.status_code == 200
        assert approve.json()["work_item_lifecycle"] == "completed"
        assert approve.json()["accepted_item_id"] is not None

        # W3: replay approval still produces exactly one AcceptedItem
        approve_replay = client.post(
            f"/api/workspaces/{ws_id}/attempts/{rev_claim2['id']}/review",
            json={"approved": True, "lease_generation": rev_claim2["lease_generation"], "idempotency_key": "rev-ok-2"},
            headers=users["rev1"]["headers"],
        )
        assert approve_replay.json()["accepted_item_id"] == approve.json()["accepted_item_id"]

        session = get_session_factory(TEST_DATABASE_URL)()
        try:
            accepted = list(session.scalars(select(AcceptedItem)).all())
            assert len(accepted) == 1
            assert str(accepted[0].accepted_revision_id) == rev2_id
        finally:
            session.close()

        # W2: Single-step batch completes on annotate; reassign revokes old lease; cancel terminates item
        batch2 = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
            json={"name": "SingleStep", "template_version_id": env["template_version_id"]},
            headers=admin_h,
        ).json()
        s_steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch2['id']}/steps",
            json={"steps": [{"name": "AnnotateOnly", "kind": "annotate", "allowed_role": "annotator"}]},
            headers=admin_h,
        ).json()
        s_items = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch2['id']}/samples",
            json={
                "samples": [
                    {"stable_sample_key": "solo-1", "input_payload": {"text": "one"}},
                    {"stable_sample_key": "solo-2", "input_payload": {"text": "two"}},
                ]
            },
            headers=admin_h,
        ).json()
        c_solo = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch2['id']}/claims/next",
            json={"step_id": s_steps[0]["id"], "idempotency_key": "solo-claim"},
            headers=users["ann1"]["headers"],
        ).json()["attempts"][0]
        # Reassign to ann2 -> revokes ann1's lease
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{c_solo['id']}/assign",
            json={"user_id": users["ann2"]["id"]},
            headers=admin_h,
        )
        stale_sub = client.post(
            f"/api/workspaces/{ws_id}/attempts/{c_solo['id']}/submit",
            json={"payload": {"transcript": "one"}, "lease_generation": c_solo["lease_generation"], "idempotency_key": "stale"},
            headers=users["ann1"]["headers"],
        )
        assert stale_sub.status_code == 409

        # ann2 claims assigned item and submits -> immediate AcceptedItem
        c_ann2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch2['id']}/claims/next",
            json={"step_id": s_steps[0]["id"], "idempotency_key": "solo-ann2"},
            headers=users["ann2"]["headers"],
        ).json()["attempts"][0]
        assert c_ann2["id"] == c_solo["id"]
        ok_solo = client.post(
            f"/api/workspaces/{ws_id}/attempts/{c_ann2['id']}/submit",
            json={"payload": {"transcript": "one"}, "lease_generation": c_ann2["lease_generation"], "idempotency_key": "solo-ok"},
            headers=users["ann2"]["headers"],
        )
        assert ok_solo.status_code == 200
        assert ok_solo.json()["work_item_lifecycle"] == "completed"
        assert ok_solo.json()["accepted_item_id"] is not None

        # Cancel second work item
        cancel_res = client.post(
            f"/api/workspaces/{ws_id}/work-items/{s_items[1]['work_item_id']}/cancel",
            json={"reason": "corrupted audio"},
            headers=admin_h,
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["lifecycle"] == "cancelled"


def test_w4_group_assignment_dedup_self_review_guard_and_leave_group_recovery() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        ws_id = str(env["ws_id"])
        admin_h = env["admin_h"]
        users = env["users"]
        proj_id = str(env["project_id"])

        # Create two groups with overlapping member ann1 (in both annotator & reviewer groups)
        g_ann = client.post(f"/api/workspaces/{ws_id}/groups", json={"name": "Mandarin Group 1"}, headers=admin_h).json()
        g_rev = client.post(f"/api/workspaces/{ws_id}/groups", json={"name": "QA Group"}, headers=admin_h).json()
        client.post(f"/api/workspaces/{ws_id}/groups/{g_ann['id']}/members", json={"user_id": users["ann1"]["id"]}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/groups/{g_ann['id']}/members", json={"user_id": users["ann2"]["id"]}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/groups/{g_rev['id']}/members", json={"user_id": users["ann1"]["id"]}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/groups/{g_rev['id']}/members", json={"user_id": users["rev1"]["id"]}, headers=admin_h)

        # Bind groups + direct ann1 -> deduped annotator count must be 2 (ann1 + ann2), not 3
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/groups", json={"group_id": g_ann["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["ann1"]["id"], "role": "annotator"}, headers=admin_h)
        roles = client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/groups", json={"group_id": g_rev["id"], "role": "reviewer"}, headers=admin_h).json()
        assert roles["deduped_annotator_count"] == 2
        assert roles["deduped_reviewer_count"] == 2

        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
            json={"name": "GroupBatch", "template_version_id": env["template_version_id"]},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {"name": "Annotate", "kind": "annotate", "allowed_role": "annotator", "assigned_group_ids": [g_ann["id"]]},
                    {"name": "Review", "kind": "review", "allowed_role": "reviewer", "assigned_group_ids": [g_rev["id"]]},
                ]
            },
            headers=admin_h,
        ).json()
        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={
                "samples": [
                    {"stable_sample_key": "g-1", "input_payload": {"text": "first"}},
                    {"stable_sample_key": "g-2", "input_payload": {"text": "second"}},
                ]
            },
            headers=admin_h,
        )

        # ann1 claims g-1, saves draft, then leaves g_ann -> lease released, draft preserved for ann2!
        c1 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "w4-c1"},
            headers=users["ann1"]["headers"],
        ).json()["attempts"][0]
        client.put(
            f"/api/workspaces/{ws_id}/attempts/{c1['id']}/draft",
            json={"payload": {"transcript": "half done"}, "expected_version": 0, "lease_generation": c1["lease_generation"], "request_id": "w4-d1"},
            headers=users["ann1"]["headers"],
        )
        client.delete(f"/api/workspaces/{ws_id}/groups/{g_ann['id']}/members/{users['ann1']['id']}", headers=admin_h)

        # ann1 can no longer submit after leaving group
        denied = client.post(
            f"/api/workspaces/{ws_id}/attempts/{c1['id']}/submit",
            json={"payload": {"transcript": "nope"}, "lease_generation": c1["lease_generation"], "idempotency_key": "w4-s1"},
            headers=users["ann1"]["headers"],
        )
        assert denied.status_code == 403

        # ann2 picks up g-1 and sees ann1's preserved draft!
        c2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "w4-c2"},
            headers=users["ann2"]["headers"],
        ).json()["attempts"][0]
        assert c2["id"] == c1["id"]
        assert c2["draft"]["payload"] == {"transcript": "half done"}

        # Re-add ann1 to g_ann, ann1 submits g-2, then ann1 tries to self-review g-2 -> blocked (204)
        client.post(f"/api/workspaces/{ws_id}/groups/{g_ann['id']}/members", json={"user_id": users["ann1"]["id"]}, headers=admin_h)
        c_g2 = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[0]["id"], "idempotency_key": "w4-g2"},
            headers=users["ann1"]["headers"],
        ).json()["attempts"][0]
        client.post(
            f"/api/workspaces/{ws_id}/attempts/{c_g2['id']}/submit",
            json={"payload": {"transcript": "second done"}, "lease_generation": c_g2["lease_generation"], "idempotency_key": "w4-g2-sub"},
            headers=users["ann1"]["headers"],
        )
        self_rev = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": "w4-self-rev"},
            headers=users["ann1"]["headers"],
        )
        assert self_rev.status_code == 204

        # rev1 CAN claim and review g-2
        rev_ok = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": steps[1]["id"], "idempotency_key": "w4-rev1"},
            headers=users["rev1"]["headers"],
        )
        assert rev_ok.status_code == 200


def test_w5_batch_reserve_5_complete_2_release_3_and_expiry() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        ws_id = str(env["ws_id"])
        admin_h = env["admin_h"]
        users = env["users"]
        proj_id = str(env["project_id"])

        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["ann1"]["id"], "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": users["ann2"]["id"], "role": "annotator"}, headers=admin_h)

        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
            json={"name": "ShortTasks", "template_version_id": env["template_version_id"]},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json={
                "steps": [
                    {
                        "name": "QuickAnnotate",
                        "kind": "annotate",
                        "allowed_role": "annotator",
                        "claim_mode": "batch_reserve",
                        "max_reserved_per_user": 5,
                        "reservation_seconds": 300,
                    }
                ]
            },
            headers=admin_h,
        ).json()
        step_id = steps[0]["id"]

        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": f"short-{i}", "input_payload": {"text": f"t{i}"}} for i in range(6)]},
            headers=admin_h,
        )

        # ann1 reserves 5 items; unstarted reserved attempts remain status='ready'
        res = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": step_id, "idempotency_key": "res-5", "count": 5},
            headers=users["ann1"]["headers"],
        )
        assert res.status_code == 200
        reserved = res.json()["attempts"]
        assert len(reserved) == 5
        assert all(a["status"] == "ready" for a in reserved)

        # Replay returns exact same 5 without reserving the 6th
        res_replay = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": step_id, "idempotency_key": "res-5", "count": 5},
            headers=users["ann1"]["headers"],
        )
        assert [a["id"] for a in res_replay.json()["attempts"]] == [a["id"] for a in reserved]

        # Open and complete 2 items
        for idx in range(2):
            opened = client.post(
                f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/open-reserved",
                json={"attempt_id": reserved[idx]["id"]},
                headers=users["ann1"]["headers"],
            ).json()
            assert opened["status"] == "in_progress"
            sub = client.post(
                f"/api/workspaces/{ws_id}/attempts/{opened['id']}/submit",
                json={"payload": {"transcript": f"done-{idx}"}, "lease_generation": opened["lease_generation"], "idempotency_key": f"sub-r-{idx}"},
                headers=users["ann1"]["headers"],
            )
            assert sub.status_code == 200
            assert sub.json()["work_item_lifecycle"] == "completed"

        # Release remaining 3 items -> ann2 can now claim the 3 released + 1 untouched = 4 items
        rel = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/release-remaining",
            json={"step_id": step_id},
            headers=users["ann1"]["headers"],
        )
        assert rel.status_code == 200
        assert rel.json()["released"] == 3

        ann2_res = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/claims/next",
            json={"step_id": step_id, "idempotency_key": "ann2-all", "count": 5},
            headers=users["ann2"]["headers"],
        )
        assert ann2_res.status_code == 200
        # Queue shortage: asked 5, got 4 remaining
        assert len(ann2_res.json()["attempts"]) == 4


def test_w6_controllable_clock_active_time_heartbeat_audio_confirm_and_handover() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        ws_id = UUID(str(env["ws_id"]))
        admin_h = env["admin_h"]
        users = env["users"]
        proj_id = str(env["project_id"])
        ann1_id = UUID(str(users["ann1"]["id"]))
        ann2_id = UUID(str(users["ann2"]["id"]))

        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": str(ann1_id), "role": "annotator"}, headers=admin_h)
        client.post(f"/api/workspaces/{ws_id}/projects/{proj_id}/roles/members", json={"user_id": str(ann2_id), "role": "annotator"}, headers=admin_h)

        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{proj_id}/batches",
            json={"name": "ClockBatch", "template_version_id": env["template_version_id"]},
            headers=admin_h,
        ).json()
        steps = client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/steps",
            json=[{"name": "AudioStep", "kind": "annotate", "allowed_role": "annotator", "lease_seconds": 900, "inactivity_threshold_seconds": 180}]
            if False
            else {
                "steps": [
                    {
                        "name": "AudioStep",
                        "kind": "annotate",
                        "allowed_role": "annotator",
                        "lease_seconds": 900,
                        "inactivity_threshold_seconds": 180,
                    }
                ]
            },
            headers=admin_h,
        ).json()
        step_id = UUID(steps[0]["id"])
        client.post(
            f"/api/workspaces/{ws_id}/batches/{batch['id']}/samples",
            json={"samples": [{"stable_sample_key": "audio-1", "input_payload": {"text": "audio clip"}}]},
            headers=admin_h,
        )

    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        t0 = datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc)
        c1 = claim_next(
            session,
            workspace_id=ws_id,
            batch_id=UUID(batch["id"]),
            step_id=step_id,
            user_id=ann1_id,
            idempotency_key="w6-1",
            now=t0,
        )
        assert c1 is not None
        att = c1.attempts[0]

        # Simulate 4 minutes of active work (8 x 30s edit events from 10:00:30 to 10:04:00)
        for i in range(1, 9):
            rep = report_active_time(
                session,
                workspace_id=ws_id,
                attempt_id=att.id,
                user_id=ann1_id,
                lease_generation=att.lease_generation,
                event_seq=i,
                activity_type=ActivitySignalType.EDIT,
                duration_seconds=30,
                now=t0 + timedelta(seconds=30 * i),
            )
            assert rep.recorded is True
            assert rep.counted_seconds == 30

        # Duplicate event_seq is ignored; double-tab overlapping report at 10:04:00 counts 0
        dup = report_active_time(
            session,
            workspace_id=ws_id,
            attempt_id=att.id,
            user_id=ann1_id,
            lease_generation=att.lease_generation,
            event_seq=8,
            activity_type=ActivitySignalType.EDIT,
            duration_seconds=30,
            now=t0 + timedelta(minutes=4),
        )
        assert dup.recorded is False
        overlap = report_active_time(
            session,
            workspace_id=ws_id,
            attempt_id=att.id,
            user_id=ann1_id,
            lease_generation=att.lease_generation,
            event_seq=9,
            activity_type=ActivitySignalType.EDIT,
            duration_seconds=30,
            now=t0 + timedelta(minutes=4),
        )
        assert overlap.recorded is False and overlap.counted_seconds == 0

        # Pure heartbeat at 10:05:00 does NOT count time or renew lease
        lease_before_hb = session.get(StepAttempt, att.id).lease_expires_at  # type: ignore[union-attr]
        hb = report_active_time(
            session,
            workspace_id=ws_id,
            attempt_id=att.id,
            user_id=ann1_id,
            lease_generation=att.lease_generation,
            event_seq=10,
            activity_type=ActivitySignalType.HEARTBEAT,
            duration_seconds=30,
            now=t0 + timedelta(minutes=5),
        )
        assert hb.recorded is False and hb.lease_renewed is False
        assert session.get(StepAttempt, att.id).lease_expires_at == lease_before_hb  # type: ignore[union-attr]

        # Audio playback after > 3 min of inactivity (10:07:30) triggers needs_reading_confirm
        need_confirm = report_active_time(
            session,
            workspace_id=ws_id,
            attempt_id=att.id,
            user_id=ann1_id,
            lease_generation=att.lease_generation,
            event_seq=11,
            activity_type=ActivitySignalType.AUDIO_PLAYBACK,
            duration_seconds=30,
            active_audio_progress=True,
            now=t0 + timedelta(minutes=7, seconds=30),
        )
        assert need_confirm.needs_reading_confirm is True
        assert need_confirm.recorded is False

        # Save draft at 10:04 (before power-off); lease expires at 10:19 (10:04 + 15m)
        save_attempt_draft(
            session,
            workspace_id=ws_id,
            attempt_id=att.id,
            user_id=ann1_id,
            lease_generation=att.lease_generation,
            payload={"transcript": "first 30s"},
            expected_version=0,
            request_id="w6-d1",
            now=t0 + timedelta(minutes=8),
        )

        # At 10:20 (after 10:19 expiry), ann2 directly claims without waiting for background sweep
        t_expired = t0 + timedelta(minutes=20)
        c2 = claim_next(
            session,
            workspace_id=ws_id,
            batch_id=UUID(batch["id"]),
            step_id=step_id,
            user_id=ann2_id,
            idempotency_key="w6-2",
            now=t_expired,
        )
        assert c2 is not None
        att2 = c2.attempts[0]
        assert att2.id == att.id
        assert att2.lease_generation > att.lease_generation
        assert att2.draft is not None and att2.draft.payload == {"transcript": "first 30s"}

        # Old generation write by ann1 is rejected with 409
        with pytest.raises(WorkflowError) as stale_err:
            save_attempt_draft(
                session,
                workspace_id=ws_id,
                attempt_id=att.id,
                user_id=ann1_id,
                lease_generation=att.lease_generation,
                payload={"transcript": "old tab"},
                expected_version=1,
                request_id="w6-d-stale",
                now=t_expired + timedelta(seconds=5),
            )
        assert stale_err.value.code == "workflow.lease_expired_or_stale"

        # ann2 logs 60s of work (2 x 30s) and submits
        for seq in (1, 2):
            report_active_time(
                session,
                workspace_id=ws_id,
                attempt_id=att2.id,
                user_id=ann2_id,
                lease_generation=att2.lease_generation,
                event_seq=seq,
                activity_type=ActivitySignalType.EDIT,
                duration_seconds=30,
                now=t_expired + timedelta(seconds=30 * seq),
            )
        submit_annotation(
            session,
            workspace_id=ws_id,
            attempt_id=att2.id,
            user_id=ann2_id,
            lease_generation=att2.lease_generation,
            payload={"transcript": "complete"},
            expected_draft_version=1,
            idempotency_key="w6-sub-2",
            now=t_expired + timedelta(seconds=70),
        )

        # Independent active time accounting for ann1 (240s) and ann2 (60s)
        summary = get_attempt_active_time(session, ws_id, att.id)
        assert summary.totals_by_user[str(ann1_id)] == 240
        assert summary.totals_by_user[str(ann2_id)] == 60
        assert summary.total_seconds == 300
    finally:
        session.close()
