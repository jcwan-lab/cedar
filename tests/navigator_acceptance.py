"""Opt-in loopback browser smoke test. Run through ./dev/test.sh after the Web build."""

import json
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
from navigator_script import with_answers
from navigator_stream_fixture import install_stream
import uvicorn
from fastapi import FastAPI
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
from apps.api.db.models.access import User, WorkspaceMember
from apps.api.db.models.datasets import Dataset, DatasetVersion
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
    for version, (tool, query) in enumerate(key_to_query.items(), 1):
        payload = {
            "text": query,
            "language": "zh-CN",
            "version": version,
            "request_id": str(uuid4()),
            "timezone": "Asia/Shanghai",
        }
        payload["allow_model"] = True
        res = app_client.post(url + "/" + cid + "/messages", headers=head, json=payload)
        assert res.status_code == 200, tool
        answer = Message.model_validate(res.json()["answer"])
        evidence = answer.evidence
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
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WRITES_ENABLED", "true")
    now = datetime(2026, 12, 29, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(tools, "utcnow", lambda: now)
    # 66 guide checks plus cross-page, audit and confirmation scenarios for one synthetic user.
    monkeypatch.setenv("CEDAR_NAVIGATOR_QUERIES_PER_MINUTE", "160")
    clear_settings_cache()
    from dataclasses import replace
    from navigator_script import approve_fixture, synthetic_prose
    from apps.api.services.navigator import agent, catalog, chat, gateway
    from apps.api.services.navigator.structured import StructuredTurn

    app = create_app()
    settings = app.state.settings
    app.state.settings = replace(settings, navigator=replace(
        settings.navigator, key="synthetic-browser-only", review_text=approve_fixture,
        workspace_daily_micros=100000, platform_daily_micros=100000,
    ))
    monkeypatch.setattr(agent, "utcnow", lambda: now)
    monkeypatch.setattr(chat, "roll", lambda *args: None)
    monkeypatch.setattr(gateway, "post", lambda *args: pytest.fail("Unexpected network call"))

    # Exact browser fixtures only. Exercise the production planner validator,
    # ACL, tool calls, persistence and navigation without sending user data.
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
        assert c.post(
            base + "/datasets/" + e["dataset_id"] + "/derive-draft",
            headers=e["admin_h"],
        ).is_success
        for username in ("unassigned", "exporter", "platform"):
            person = c.post(
                "/api/admin/users",
                headers=e["admin_h"],
                json={"username": username, "password": ALICE_TEST_PASSWORD},
            ).json()
            if username == "platform":
                # Separate synthetic platform user with no workspace administrator grant.
                assert c.put(
                    base + "/members",
                    headers=e["admin_h"],
                    json={"user_id": person["id"], "is_workspace_admin": False},
                ).is_success
                with get_session_factory(TEST_DATABASE_URL)() as db:
                    platform = db.get(User, UUID(person["id"]))
                    assert platform
                    platform.is_platform_admin = True
                    db.commit()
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
        other_project = c.post(
            base + "/projects",
            headers=e["admin_h"],
            json={"name": "Empty project B"},
        )
        assert other_project.is_success
        project = base + "/projects/" + project_id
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
                        "assigned_user_ids": [e["alice_id"]],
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
        job_number = f"#{old_job.display_id}"
    plans: dict[str, gateway.Payload] = {
        "算 WER": dict(tool="navigate_to", feature_id="evaluations.create"),
        "如何发起评估": dict(tool="search_features", feature_id="evaluations.create"),
        "查看指南": dict(tool="get_feature_guide", feature_id="evaluations.create"),
        "为什么没有出分？": dict(tool="inspect_attempt", target="page"),
        "当前版本有多少条样本": dict(tool="get_dataset_version", target="page"),
        "昨天失败的评估任务": dict(tool="list_workflow_tasks", failed=True, yesterday=True),
        "第二个为什么没有出分？": dict(tool="inspect_attempt", positions=[2]),
        "第二个为什么没有出分": dict(tool="inspect_attempt", positions=[2]),
        "刚才用的模型": dict(tool="get_evaluation_context", target="previous", detail="model_name"),
        "第二个用的什么模型": dict(tool="get_evaluation_context", positions=[2], detail="model_name"),
        "第二个的流水线": dict(tool="get_pipeline_snapshot", positions=[2]),
        "第二个用的哪版数据": dict(tool="get_dataset_version", positions=[2]),
        "第二个的版本血缘": dict(tool="trace_version", positions=[2]),
        "第二个的指标": dict(tool="summarize_report", positions=[2]),
        "对比第一个和第二个": dict(tool="compare_runs", positions=[1, 2]),
        "查找项目 ASR Proj": dict(tool="search_projects", keyword="ASR Proj"),
        "我的预留任务": dict(tool="list_my_tasks", task_status="reserved"),
        "列出测试数据集": dict(tool="search_datasets", purpose="test"),
        "异步任务 " + job_number: dict(tool="inspect_background_job", keyword=job_number),
        "异步任务 " + old_job_id: dict(tool="inspect_background_job", keyword=old_job_id),
        "训练导出": dict(tool="navigate_to", feature_id="exports.home"),
        "现在有几个 runner": dict(tool="list_runners"),
        "当前项目进展如何": dict(tool="get_project_overview", project_source="page"),
        "刚才的项目进度": dict(tool="get_project_overview", project_source="previous"),
        "本页第1行": dict(tool="inspect_page_rows", page_positions=[1]),
        "send an email": dict(tool="search_capabilities", reason="outside_product"),
        **{"产品指南" + str(i) + "x" * 3700: dict(direct_answer="你好") for i in range(5)},
        **{"guide " + d.feature.id: dict(tool="navigate_to", feature_id=d.feature.id)
           for d in catalog.documents("zh-CN")},
    }
    for prompt, features in (
        ("先创建标注项目，然后创建数据集，然后发起评估", ["projects.create", "datasets.create", "evaluations.create"]),
        ("创建标注项目", ["projects.create"]),
        ("创建数据集", ["datasets.create"]),
        ("发起评估", ["evaluations.create"]),
        ("create project", ["projects.create"]),
        ("冻结数据集", ["datasets.freeze"]),
    ):
        plans[prompt] = dict(tool="search_capabilities", creation=dict(
            feature_id=features[0], request_quote=prompt, following=features[1:],
        ))

    def complete_turn(turn: StructuredTurn) -> str:
        if turn.purpose == "answer":
            source = turn.document["source"]
            if "steps" in turn.schema["required"]:
                steps = gateway.sentences(turn.document["guides"][source])
                return json.dumps(dict(source=source, steps=list(range(len(steps))), markdown="查看评估指南。"))
            if turn.ask.text == "send an email":
                return json.dumps(dict(source=source, markdown="Email is unavailable."))
            return synthetic_prose(source, turn.ask.language == "zh-CN",
                                   "placement" in turn.schema["required"], turn.observations[-1].code.value)
        call = plans[turn.ask.text]
        if call.get("tool") == "get_project_overview" and "get_project_overview" not in turn.document["contracts"]:
            return json.dumps(dict(call=dict(tool="search_capabilities", action="get_project_overview"), finish=False))
        return json.dumps(dict(call=call, finish=True))

    monkeypatch.setattr(StructuredTurn, "complete", complete_turn)

    app.mount("/assets", StaticFiles(directory="apps/web/dist/assets"))

    @app.get("/favicon.svg")
    def favicon() -> FileResponse:
        return FileResponse("apps/web/dist/favicon.svg")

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
                    job_number,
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
                    e["asr_tpl_id"],
                    e["train_ver_id"],
                    e["test_ver_id"],
                    e["dataset_id"],
                    project_id,
                    other_project.json()["id"],
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=120,
            )
            for identity in ("exporter", "unassigned", "platform", "zoom"):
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
            # Only this isolated process may exercise irreversible transitions.
            from dataclasses import replace
            from sqlalchemy import func

            settings = app.state.settings
            app.state.settings = replace(
                settings, navigator=replace(settings.navigator, isolated_actions=True)
            )
            with TestClient(app) as grants:
                assert grants.put(
                    base + "/members/" + e["alice_id"] + "/modules",
                    headers=e["admin_h"],
                    json={"modules": ["projects", "datasets", "evaluations"]},
                ).is_success
            with get_session_factory(TEST_DATABASE_URL)() as db:
                ds_count = select(func.count(DatasetVersion.id)).where(
                    DatasetVersion.dataset_id == UUID(e["dataset_id"])
                )
                old_count = db.scalar(ds_count)
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_name("navigator_acceptance.mjs")),
                    str(port),
                    "controlled",
                    e["dataset_id"],
                    project_id,
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=60,
            )
            with get_session_factory(TEST_DATABASE_URL)() as db:
                assert old_count and db.scalar(ds_count) == old_count + 1
                assert (
                    db.get(Dataset, UUID(e["dataset_id"])).description
                    == "Navigator local edit"
                )
        finally:
            server.should_exit = True
            th.join(10)


def test_standard_consent_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """An ordinary chat requires fresh confirmation before sending a request."""
    from apps.api.core.settings import AppSettings
    from apps.api.services.navigator import gateway
    from apps.api.services.navigator.protocol import ModelRoute

    assert "cedar-test." in os.environ["CEDAR_DATABASE_URL"]
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-browser-only")
    for key, value in {
        "ENABLED": "true", "ALLOW_MODEL": "true", "TEXT_POLICY": "screened-v1",
        "PLATFORM_DAILY_MICROS": "100000", "WORKSPACE_DAILY_MICROS": "100000",
    }.items():
        monkeypatch.setenv("CEDAR_NAVIGATOR_" + key, value)

    def provider(
        route: ModelRoute, method: str, key: str, body: gateway.Payload, timeout: float
    ) -> gateway.Payload:
        if method == "countTokens":
            return {"totalTokens": 500}
        plan = dict(call=dict(direct_answer="你好，我是 Navigator。"), finish=True)
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=550),
            candidates=[dict(content=dict(parts=[dict(text=json.dumps(plan))]))],
        )

    app = create_app(AppSettings.from_env())
    install_stream(monkeypatch, app.state.settings.navigator, provider)
    with TestClient(app) as client:
        _setup_asr_eval_fixture(client)
    _run_browser(app, "consent")


def test_gemini_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the dev entry point, transport failure and the remaining structured buttons."""
    import json
    from dev.navigator_api import application
    from apps.api.services.navigator import gateway
    from apps.api.services.navigator.protocol import ModelRoute

    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-browser-only")
    monkeypatch.delenv("CEDAR_NAVIGATOR_ALLOW_MODEL", raising=False)
    calls = iter(["get_page_context", "list_workspace_members", "list_workspace_members", "cancel", None])

    def provider(
        route: ModelRoute, method: str, key: str, body: gateway.Payload, timeout: float
    ) -> gateway.Payload:
        assert key == "synthetic-browser-only"
        if method == "countTokens":
            return {"totalTokens": 500}
        name = next(calls)
        if not name:
            raise gateway.Unavailable("provider")
        if name in ("get_page_context", "cancel"):
            # Hold an in-flight direct answer while the browser shows progress or cancels it.
            time.sleep(0.7)
            call = dict(direct_answer="**你好！** 我是 CEDAR Navigator。")
        else:
            call = dict(tool=name)
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=550),
            candidates=[
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    dict(call=call, finish=True)
                                )
                            }
                        ]
                    }
                }
            ],
        )

    app = application()
    install_stream(monkeypatch, app.state.settings.navigator, with_answers(provider), delay=0.8)
    with TestClient(app) as client:
        env = _setup_asr_eval_fixture(client)
        assert client.put(
            f"/api/workspaces/{env['ws_id']}/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success

    _run_browser(app, "gemini")


def test_select_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise the actual evaluation form without a model or an external runner."""
    assert "cedar-test." in os.environ["CEDAR_DATABASE_URL"]
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "false")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WRITES_ENABLED", "true")
    clear_settings_cache()
    app = create_app()
    with TestClient(app) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success
        _publish_eval_inputs(client, base, env["admin_h"], env["asr_tpl_id"])
    # Expose the project export form in this isolated process. No action is confirmed.
    from dataclasses import replace

    settings = app.state.settings
    app.state.settings = replace(
        settings, navigator=replace(settings.navigator, isolated_actions=True)
    )
    _run_browser(app, "select")


def test_memory_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirm and dismiss proposals through the Web UI using only a local double."""
    import json
    from apps.api.services.navigator import gateway
    from apps.api.services.navigator.protocol import ModelRoute
    from dev.navigator_api import application

    assert "cedar-test." in os.environ["CEDAR_DATABASE_URL"]
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-browser-only")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "true")

    def provider(
        route: ModelRoute, method: str, key: str, body: gateway.Payload, timeout: float
    ) -> gateway.Payload:
        if method == "countTokens":
            return {"totalTokens": 500}
        quote = "看语音评估先展示 WER"
        plan = dict(call=dict(tool="propose_memory"), finish=True, remember=dict(quote=quote))
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=550),
            candidates=[dict(content=dict(parts=[dict(text=json.dumps(plan))]))],
        )

    app = application()
    install_stream(monkeypatch, app.state.settings.navigator, with_answers(provider), delay=0.8)
    with TestClient(app) as client:
        _setup_asr_eval_fixture(client)
    _run_browser(app, "memory")


def _run_browser(app: FastAPI, scenario: str) -> None:
    dist = Path(os.environ.get("NAV_TEST_DIST", "apps/web/dist"))
    app.mount("/assets", StaticFiles(directory=dist / "assets"))

    @app.get("/{rest:path}")
    def home(rest: str) -> FileResponse:
        return FileResponse(dist / "index.html")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                app, access_log=False, log_level="warning", timeout_graceful_shutdown=2
            )
        )
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_suffix(".mjs")),
                    str(sock.getsockname()[1]),
                    scenario,
                ],
                input=ALICE_TEST_PASSWORD,
                text=True,
                check=True,
                timeout=35,
            )
        finally:
            server.should_exit = True
            worker.join(timeout=5)


def test_export_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Manual Web exports on loopback. The planner can only select a reader."""
    from dev.navigator_api import application
    from apps.api.services.navigator import gateway
    from apps.api.services.navigator.protocol import ModelRoute

    assert "cedar-test." in os.environ["CEDAR_DATABASE_URL"]
    monkeypatch.delenv("CEDAR_NAVIGATOR_ENABLED", raising=False)
    monkeypatch.delenv("CEDAR_NAVIGATOR_WRITES_ENABLED", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-browser-only")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "true")
    clear_settings_cache()
    app = application()
    with TestClient(app) as client:
        env = _setup_asr_eval_fixture(client)
        assert client.put(
            f"/api/workspaces/{env['ws_id']}/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success
    with get_session_factory(TEST_DATABASE_URL)() as db:
        number = str(db.scalar(select(Dataset.display_id).where(Dataset.id == UUID(env["dataset_id"]))))
    monkeypatch.setenv("NAV_TEST_DATASET", number)
    calls = iter([
        dict(tool="list_exports", keyword=number),
        dict(tool="list_project_exports", keyword="ASR Proj"),
    ])

    def provider(
        route: ModelRoute, method: str, key: str, body: gateway.Payload, timeout: float
    ) -> gateway.Payload:
        if method == "countTokens":
            return {"totalTokens": 500}
        assert "download_url" not in str(body) and "/storage/signed/" not in str(body)
        answer = json.dumps(dict(call=next(calls), finish=True))
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=550),
            candidates=[dict(content=dict(parts=[dict(text=answer)]))],
        )

    install_stream(monkeypatch, app.state.settings.navigator, with_answers(provider))
    _run_browser(app, "downloads")
