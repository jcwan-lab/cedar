"""Opt-in loopback browser smoke test. Run through ./dev/test.sh after the Web build."""

import os
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from test_evaluations import (
    ALICE_TEST_PASSWORD,
    TEST_DATABASE_URL,
    _publish_eval_inputs,
    _setup_asr_eval_fixture,
)
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.datasets import DatasetVersion
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.navigator import ToolCallRow
from apps.api.db.models.runner import WorkflowAttempt, WorkflowTask
from apps.api.db.models.templates import Batch
from apps.api.db.models.workflow import StepAttempt
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Message
from apps.api.services.jobs.enqueue import workspace_scope_key
from apps.api.services.navigator import tools
from apps.api.services.navigator.registry import TOOLS


def business_versions() -> dict[str, list[str]]:
    # PostgreSQL tuple versions detect updates even if a workflow status is subsequently restored.
    tables = (
        "projects",
        "batches",
        "step_attempts",
        "step_reservations",
        "draft_heads",
        "draft_versions",
        "datasets",
        "dataset_members",
        "dataset_versions",
        "version_members",
        "export_records",
        "workflow_tasks",
        "workflow_attempts",
        "evaluation_tasks",
        "evaluation_metrics",
        "evaluation_predictions",
        "background_jobs",
    )
    with get_session_factory(TEST_DATABASE_URL)() as db:
        return {
            table: list(
                db.scalars(text(f"SELECT xmin::text FROM {table} ORDER BY xmin::text"))
            )
            for table in tables
        }


def audit_tools(app_client: TestClient, base: str, job_id: str, user_id: UUID) -> None:
    """Exercise all audited projections against the same three attempts and access policy."""
    head = login(app_client)
    url = base + "/navigator/conversations"
    cid = app_client.post(url, headers=head).json()["id"]
    key_to_query = {
        "search_features": "如何发起评估",
        "get_feature_guide": "查看指南",
        "search_projects": "查找项目 ASR Proj",
        "list_my_tasks": "我的预留任务",
        "search_datasets": "列出测试数据集",
        "inspect_background_job": "异步任务 " + job_id,
        "list_workflow_tasks": "昨天失败的评估任务",
        "get_evaluation_context": "第二个用的什么模型",
        "inspect_attempt": "第二个为什么没有出分",
        "get_pipeline_snapshot": "第二个的流水线",
        "get_dataset_version": "第二个用的哪版数据",
        "trace_version": "第二个的版本血缘",
        "summarize_report": "第二个的指标",
        "compare_runs": "对比第一个和第二个",
    }
    assert len(key_to_query) == 14 and key_to_query.keys() <= TOOLS.keys()
    guide_id = None
    for version, (tool, query) in enumerate(key_to_query.items(), 1):
        payload = {
            "text": query,
            "language": "zh-CN",
            "version": version,
            "request_id": str(uuid4()),
            "timezone": "Asia/Shanghai",
        }
        if tool == "get_feature_guide":
            payload.update(choice=guide_id, position=1)
        res = app_client.post(url + "/" + cid + "/messages", headers=head, json=payload)
        assert res.status_code == 200, tool
        answer = Message.model_validate(res.json()["answer"])
        evidence = answer.evidence
        if tool == "search_features":
            guide_id = str(answer.id)
        assert evidence.features or evidence.resources or evidence.evaluations, tool
        if TOOLS[tool].origin == "mcp_shared":
            from apps.api.schemas.agent_tools import (
                InspectAttemptResult,
                ListWorkflowTasksResult,
                ReportSummary,
                RunComparison,
                VersionTrace,
            )
            from apps.mcp.tools import READ_ONLY_TOOLS

            mcp = next(
                entry for entry in READ_ONLY_TOOLS if entry.definition.name == tool
            )
            refs = evidence.evaluations
            args: dict[str, object] = {"workspace_id": base.split("/")[-1]}
            if tool == "list_workflow_tasks":
                args.update(type="evaluation", status="failed")
            elif tool == "trace_version":
                args.update(version_id=str(refs[0].dataset_version_id))
            elif tool == "compare_runs":
                args.update(
                    baseline_task_id=str(refs[0].task_id),
                    candidate_task_id=str(refs[1].task_id),
                )
            else:
                args.update(
                    task_id=str(refs[0].task_id), attempt_id=str(refs[0].attempt_id)
                )
            actual = mcp.invoke(args, lambda _: user_id)
            if isinstance(actual, ListWorkflowTasksResult):
                assert [(r.task_id, r.latest_attempt_id) for r in actual.items] == [
                    (r.task_id, r.attempt_id) for r in refs
                ]
            elif isinstance(actual, (InspectAttemptResult, ReportSummary)):
                assert (actual.task_id, actual.attempt_id) == (
                    refs[0].task_id,
                    refs[0].attempt_id,
                )
            elif isinstance(actual, RunComparison):
                assert (
                    actual.baseline_attempt_id,
                    actual.candidate_attempt_id,
                ) == tuple(r.attempt_id for r in refs)
            elif isinstance(actual, VersionTrace):
                assert actual.version_id == refs[0].dataset_version_id
            else:
                pytest.fail(tool)
        assert all(
            item.observed_at.tzinfo
            for item in [*evidence.resources, *evidence.evaluations]
        )
        with get_session_factory(TEST_DATABASE_URL)() as db:
            record = db.scalar(
                select(ToolCallRow).where(ToolCallRow.request_id == answer.request_id)
            )
            assert (
                record
                and record.name == tool
                and record.ordinal == 1
                and record.result_count > 0
            ), tool


def test_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "cedar-test." in os.environ["CEDAR_DATABASE_URL"]
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "false")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WRITES_ENABLED", "true")
    now = datetime(2026, 12, 29, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(tools, "utcnow", lambda: now)
    monkeypatch.setenv("CEDAR_NAVIGATOR_QUERIES_PER_MINUTE", "100")
    clear_settings_cache()
    app = create_app()
    with TestClient(app) as c:
        e = _setup_asr_eval_fixture(c)
        other = c.post(
            "/api/admin/workspaces",
            headers=e["admin_h"],
            json={"slug": "zzz-other", "name": "ZZZ Other"},
        ).json()
        assert c.put(
            "/api/workspaces/" + other["id"] + "/members",
            headers=e["admin_h"],
            json={"user_id": e["alice_id"], "is_workspace_admin": False},
        ).is_success
        base = "/api/workspaces/" + e["ws_id"]
        for username in ("unassigned", "exporter"):
            person = c.post(
                "/api/admin/users",
                headers=e["admin_h"],
                json={"username": username, "password": ALICE_TEST_PASSWORD},
            ).json()
            if username == "exporter":
                assert c.put(
                    base + "/members",
                    headers=e["admin_h"],
                    json={"user_id": person["id"], "is_workspace_admin": False},
                ).is_success
                assert c.put(
                    base + "/members/" + person["id"] + "/modules",
                    headers=e["admin_h"],
                    json={"modules": ["exports"]},
                ).is_success
        with get_session_factory(TEST_DATABASE_URL)() as db:
            existing = db.scalar(
                select(Batch).where(Batch.workspace_id == UUID(e["ws_id"]))
            )
            assert existing
            project_id = str(existing.project_id)
            template_version = str(existing.template_version_id)
        project = base + "/projects/" + project_id
        assert c.post(
            project + "/roles/members",
            headers=e["admin_h"],
            json={"user_id": e["alice_id"], "role": "annotator"},
        ).is_success
        batch = c.post(
            project + "/batches",
            headers=e["admin_h"],
            json={"name": "Navigator queue", "template_version_id": template_version},
        ).json()
        queue = base + "/batches/" + batch["id"]
        step = c.post(
            queue + "/steps",
            headers=e["admin_h"],
            json={
                "steps": [
                    {
                        "name": "Annotate",
                        "kind": "annotate",
                        "allowed_role": "annotator",
                        "claim_mode": "batch_reserve",
                        "max_reserved_per_user": 5,
                        "reservation_seconds": 300,
                    }
                ]
            },
        ).json()[0]
        assert c.post(
            queue + "/samples",
            headers=e["admin_h"],
            json={
                "samples": [
                    {
                        "stable_sample_key": "nav-01",
                        "input_payload": {"audio_name": "nav.wav"},
                    }
                ]
            },
        ).is_success
        reserved = c.post(
            queue + "/claims/next",
            headers=e["alice_h"],
            json={"step_id": step["id"], "idempotency_key": "nav", "count": 1},
        ).json()["attempts"][0]
        assert reserved["status"] == "ready"
        runner, model = _publish_eval_inputs(c, base, e["admin_h"], e["asr_tpl_id"])
        body = {
            "runner_version_id": runner,
            "model_version_id": model,
            "dataset_version_id": e["test_ver_id"],
            "inputs": {},
        }
        tasks = [
            c.post(base + "/evaluations", json=body, headers=e["alice_h"]).json()
            for i in range(3)
        ]
    with get_session_factory(TEST_DATABASE_URL)() as db:
        version = db.get(DatasetVersion, UUID(e["test_ver_id"]))
        assert version
        version.version_number = 3
        for index, row in enumerate(tasks):
            task = db.get(WorkflowTask, UUID(row["id"]))
            assert task
            task.status = "failed"
            task.created_at = now - timedelta(days=1, hours=index)
            attempt = db.get(WorkflowAttempt, task.latest_attempt_id)
            assert attempt
            attempt.status = "failed"
            if index == 1:
                attempt.attempt_number = 2
                attempt.alerts = [
                    {
                        "code": "eval.alert.missing_prediction",
                        "sample_key": f"item-{i}",
                        "message": "missing",
                    }
                    for i in range(12)
                ]
        old_job = BackgroundJob(
            scope_key=workspace_scope_key(UUID(e["ws_id"])),
            task_name="fixture",
            idempotency_key="archived",
            subject_type="test",
            subject_id="archived",
            status="succeeded",
            title="Archived navigator job",
            created_at=now - timedelta(days=60),
        )
        db.add(old_job)
        for i in range(61):
            db.add(
                BackgroundJob(
                    scope_key=old_job.scope_key,
                    task_name="fixture",
                    idempotency_key=f"recent-{i}",
                    subject_type="test",
                    subject_id=str(i),
                    status="succeeded",
                    created_at=now - timedelta(minutes=i),
                )
            )
        db.commit()
        old_job_id = str(old_job.id)
    app.mount("/assets", StaticFiles(directory="apps/web/dist/assets"))

    @app.get("/{rest:path}")
    def home(rest: str) -> FileResponse:
        return FileResponse("apps/web/dist/index.html")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="warning")
        )
        th = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        th.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            before = business_versions()
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_name("navigator_acceptance.mjs")),
                    str(port),
                    tasks[0]["id"],
                    tasks[0]["latest_attempt"]["id"],
                    tasks[1]["latest_attempt"]["id"],
                    e["test_ver_id"],
                    reserved["id"],
                    project_id,
                    old_job_id,
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=65,
            )
            with get_session_factory(TEST_DATABASE_URL)() as db:
                pending = db.get(StepAttempt, UUID(reserved["id"]))
                assert (
                    pending
                    and pending.status == "ready"
                    and not pending.lease_holder_id
                )
                member = db.scalar(
                    select(WorkspaceMember).where(
                        WorkspaceMember.workspace_id == UUID(e["ws_id"]),
                        WorkspaceMember.user_id == UUID(e["alice_id"]),
                    )
                )
                assert member
                member.is_workspace_admin = True
                db.commit()
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_name("navigator_acceptance.mjs")),
                    str(port),
                    "catalog",
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=120,
            )
            for identity in ("exporter", "unassigned"):
                subprocess.run(
                    [
                        "node",
                        str(Path(__file__).with_name("navigator_acceptance.mjs")),
                        str(port),
                        identity,
                    ],
                    input=ALICE_TEST_PASSWORD,
                    text=True,
                    check=True,
                    timeout=45,
                )
            with TestClient(app) as verifier:
                audit_tools(verifier, base, old_job_id, UUID(e["alice_id"]))
            assert before == business_versions()
            from apps.api.db.models.navigator import ActionRow
            from apps.api.schemas.navigator import ActionView, Confirmation
            from apps.api.services.navigator import actions
            from apps.api.services.navigator.scope import Scope

            original_review = actions.review

            def revoke_before_confirm(
                scope: Scope,
                cid: UUID,
                aid: UUID,
                approval: Confirmation | None = None,
                *,
                cancel: bool = False,
            ) -> ActionView:
                if approval:
                    with get_session_factory(TEST_DATABASE_URL)() as db:
                        row = db.get(ActionRow, aid)
                        if (
                            row
                            and (row.payload or {}).get("name")
                            == "Revoke before confirmation"
                        ):
                            member = db.get(WorkspaceMember, scope.member_id)
                            assert member and member.is_workspace_admin
                            member.is_workspace_admin = False
                            db.commit()
                return original_review(scope, cid, aid, approval, cancel=cancel)

            monkeypatch.setattr(actions, "review", revoke_before_confirm)
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_name("navigator_acceptance.mjs")),
                    str(port),
                    "actions",
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=60,
            )
            after = business_versions()
            for name, versions in before.items():
                assert len(after[name]) - len(versions) == int(
                    name
                    in {
                        "projects",
                        "datasets",
                        "evaluation_tasks",
                        "workflow_tasks",
                        "workflow_attempts",
                        "background_jobs",
                    }
                ), name
        finally:
            server.should_exit = True
            th.join(10)
