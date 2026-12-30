from datetime import datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from navigator_script import scripted
from test_evaluations import (
    ALICE_TEST_PASSWORD,
    TEST_DATABASE_URL,
    _publish_eval_inputs,
    _setup_asr_eval_fixture,
)
from test_evaluations import (
    clean_eval_db as clean_eval_db,
)

from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.db.models.navigator import ConversationRow
from apps.api.db.models.runner import WorkflowAttempt, WorkflowTask
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Message
from apps.api.services.navigator import tools


@pytest.fixture(autouse=True)
def enable_navigator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    clear_settings_cache()


def login(client: TestClient) -> dict[str, str]:
    auth = client.post(
        "/api/auth/login",
        json={
            "username": "alice",
            "password": ALICE_TEST_PASSWORD,
            "client_type": "web",
        },
    )
    assert auth.json()["navigator_enabled"]
    return {"X-CSRF-Token": auth.json()["csrf_token"]}


def test_private_chat_and_memory() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        nav = base + "/navigator"
        url = nav + "/conversations"
        assert client.get(url).status_code == 401
        assert client.get(url, headers=env["alice_h"]).status_code == 403
        headers = login(client)
        assert client.post(url).status_code == 403
        assert client.get(f"/api/workspaces/{uuid4()}/navigator/features").status_code == 409
        assert client.get(nav + "/features?q=模块权限").json() == []
        assert client.get(nav + "/capabilities").json()["model_enabled"] is False
        thread = client.post(url, headers=headers).json()
        path = url + "/" + thread["id"]
        mem = nav + "/memories"
        data = {"key": "language", "value": "en", "confirmed": True}
        for bad in [
            dict(data, value="secret"),
            dict(data, value="W" * 256),
            dict(data, value="W" * 257),
            dict(data, confirmed=False),
            dict(data, user_id=env["admin_id"].hex),
        ]:
            assert client.post(mem, headers=headers, json=bad).status_code == 422
        pref = client.post(mem, headers=headers, json=data).json()
        assert client.post(mem, headers=headers, json=data).status_code == 409
        ask = {"text": "算 WER", "version": 1, "language": "zh-CN", "request_id": str(uuid4())}
        for invalid in [dict(ask, text=" "), dict(ask, timezone=".."), dict(ask, owner="other")]:
            assert client.post(path + "/messages", json=invalid, headers=headers).status_code == 422
        response = client.post(path + "/messages", json=ask, headers=headers)
        assert response.status_code == 200, response.text
        run = response.json()
        assert client.get(path).json()["title"] == "工作区查询"
        assert run["fallback"] == "model_disabled"
        assert not run["answer"]["evidence"]["features"]
        assert run["answer"]["evidence"]["memory_ids"] == []
        assert client.post(path + "/messages", json=ask, headers=headers).json() == run
        for change in [dict(ask, text="其他"), dict(ask, request_id=str(uuid4()))]:
            assert client.post(path + "/messages", json=change, headers=headers).status_code == 409
        status = path + "/requests/" + ask["request_id"]
        assert client.post(status + "/cancel", headers=headers).json()["state"] == "completed"
        assert (
            client.put(status + "/feedback", json={"feedback": "helpful"}, headers=headers).status_code == 200
        )
        assert len(client.get(path + "/messages").json()) == 2
        assert (
            client.patch(path, json={"title": "My title", "version": 2}, headers=headers).json()["version"]
            == 3
        )
        assert client.delete(path, headers=headers).status_code == 204
        assert client.get(path).status_code == 404
        assert client.get(mem).json() == [pref]
        key = mem + "/" + pref["id"]
        assert (
            client.patch(key, headers=headers, json=dict(data, version=1, enabled=False)).status_code == 200
        )
        assert client.delete(key + "?version=1", headers=headers).status_code == 409
        assert client.delete(key + "?version=2", headers=headers).status_code == 204
        assert client.get(mem).json() == []
        pref = client.post(mem, headers=headers, json=dict(data, expires_at="2001-01-01T00:00:00Z")).json()
        expired_thread = client.post(url, headers=headers).json()["id"]
        resp = client.post(url + "/" + expired_thread + "/messages", json=ask, headers=headers)
        assert resp.json()["answer"]["evidence"]["memory_ids"] == []
        clear = {"confirmed": True, "versions": {pref["id"]: pref["version"]}}
        assert client.post(mem + "/clear", json=dict(clear, versions={}), headers=headers).status_code == 422
        assert (
            client.post(
                mem + "/clear", json=dict(clear, versions={pref["id"]: 99}), headers=headers
            ).status_code
            == 409
        )
        assert client.post(mem + "/clear", json=clear, headers=headers).status_code == 204
        assert client.get(mem).json() == []
        assert client.post(mem, headers=headers, json=data).status_code == 200
        client.post(url, headers=headers)
        assert client.delete(base + "/members/" + env["alice_id"], headers=env["admin_h"]).status_code == 204
        assert (
            client.put(
                base + "/members",
                json={"user_id": env["alice_id"], "is_workspace_admin": False},
                headers=env["admin_h"],
            ).status_code
            == 200
        )
        login(client)
        assert client.get(mem).json() == []
        assert client.get(url).json() == []


def test_follow_up_keeps_original_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 29, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
    from apps.api.services.navigator import agent

    monkeypatch.setattr(agent, "utcnow", lambda: now)
    monkeypatch.setattr(tools, "utcnow", lambda: now)
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        runner, model = _publish_eval_inputs(client, base, env["admin_h"], env["asr_tpl_id"])
        body = {
            "runner_version_id": runner,
            "model_version_id": model,
            "dataset_version_id": env["test_ver_id"],
            "inputs": {},
        }
        runs = [
            client.post(base + "/evaluations", json=body, headers=env["alice_h"]).json()["id"]
            for _ in range(5)
        ]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            for task_id, (day, hour, minute) in zip(
                runs, [(28, 23, 59), (28, 12, 0), (28, 0, 0), (27, 23, 59), (29, 0, 0)], strict=True
            ):
                task = db.get(WorkflowTask, UUID(task_id))
                assert task
                task.status = "failed"
                task.created_at = now.replace(day=day, hour=hour, minute=minute)
                attempt = db.get(WorkflowAttempt, task.latest_attempt_id)
                assert attempt
                attempt.status = "failed"
                if task_id == runs[0]:
                    attempt.error_code = "evaluations.runner_spec_drift"
                    attempt.error_message = "private-raw-message"
                if task_id == runs[2]:
                    task.latest_attempt_id = None
                if task_id == runs[1]:
                    evaluation = db.get(EvaluationTask, task.id)
                    assert evaluation
                    evaluation.request_snapshot = {
                        **evaluation.request_snapshot,
                        "inputs": {"concurrency": 1, "token": "private-raw"},
                    }
                    evaluation.inputs = {"concurrency": 3}
                    attempt.attempt_number = 2
                    attempt.alerts = [
                        {
                            "code": "eval.alert.missing_prediction",
                            "sample_key": f"private-{i}",
                            "message": "missing",
                        }
                        for i in range(12)
                    ]
                    second = str(attempt.id)
            db.commit()
        headers = login(client)
        url = base + "/navigator/conversations"
        path = url + "/" + client.post(url, headers=headers).json()["id"]

        listing_call = dict(tool="list_workflow_tasks", yesterday=True, failed=True)
        second_call = dict(tool="inspect_attempt", positions=[2])
        calls = {
            1: listing_call,
            2: dict(tool="get_evaluation_context", detail="inputs", positions=[2], saved_inputs=True),
            3: dict(tool="get_evaluation_context", detail="inputs", positions=[2]),
            9: second_call,
            10: dict(tool="get_evaluation_context", detail="model_name", positions=[2]),
            11: second_call,
            12: dict(tool="get_pipeline_snapshot", positions=[2]),
            13: dict(tool="get_dataset_version", positions=[2]),
            14: dict(tool="compare_runs", positions=[1, 2]),
            15: second_call,
            16: dict(tool="inspect_attempt", positions=[1]),
            17: listing_call,
            20: dict(tool="inspect_attempt", positions=[3]),
            21: dict(tool="resolve_reference"),
        }

        def ask(question: str, version: int) -> Message:
            with scripted(client, *([calls[version]] if version in calls else [])):
                res = client.post(
                    path + "/messages",
                    headers=headers,
                    json={
                        "text": question,
                        "allow_model": version in calls,
                        "version": version,
                        "request_id": str(uuid4()),
                        "language": "zh-CN",
                        "timezone": "Asia/Shanghai",
                    },
                )
            assert res.status_code == 200, res.text
            assert "private-" not in res.text
            return Message.model_validate(res.json()["answer"])

        listing = ask("昨天创建目前失败的评估", 1)
        assert [str(row.task_id) for row in listing.evidence.evaluations] == runs[:3]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            task = db.get(WorkflowTask, UUID(runs[1]))
            assert task
            evaluation = db.get(EvaluationTask, task.id)
            assert evaluation
            evaluation.inputs = {"concurrency": 8, "batch_size": True, "token": "private-abc"}
            db.commit()
        historical = ask("第二个重试前的参数", 2)
        assert "concurrency=1" in historical.text and "concurrency=3" in historical.text
        assert "concurrency=8" in ask("第二个当前配置", 3).text
        with get_session_factory(TEST_DATABASE_URL)() as db:
            task = db.get(WorkflowTask, UUID(runs[1]))
            assert task
            retry = WorkflowAttempt(
                task_id=task.id,
                workspace_id=task.workspace_id,
                attempt_number=3,
                status="running",
                argo_namespace="test",
                argo_workflow_name="new",
                run_manifest_storage_key="test",
                output_prefix="test",
            )
            db.add(retry)
            db.flush()
            task.latest_attempt_id = retry.id
            db.commit()
        for version in range(4, 9):
            ask("产品指南" + "x" * 3700, version)
        with get_session_factory(TEST_DATABASE_URL)() as db:
            thread = db.get(ConversationRow, UUID(path.split("/")[-1]))
            assert thread and thread.summary_version >= 2
            from apps.api.services.navigator.context import LocalHistory

            history = LocalHistory.model_validate(thread.context)
            assert history.segments[0].last_list_sequence == 2
            cursor = 0
            for segment in history.segments:
                assert segment.start == cursor + 1 and segment.end == cursor + 2 * segment.turns
                cursor = segment.end
            assert thread.cursor == cursor
            from sqlalchemy import select
            from apps.api.db.models.navigator import RunRow as BudgetRun

            ranges = sorted(
                (entry["previous_cursor"], entry["cursor"])
                for raw in db.scalars(select(BudgetRun.budget).where(BudgetRun.conversation_id == thread.id))
                if raw and (entry := raw["local"])["compacted"] and "working" in entry["triggers"]
            )
            assert len(ranges) >= 2 and ranges[0][0] == 0 and ranges[-1][1] == cursor
            assert all(a[1] == b[0] for a, b in zip(ranges, ranges[1:]))
        answer = ask("第二个为什么没有出分？", 9)
        assert "12 条预测" in answer.text
        assert str(answer.evidence.evaluations[0].attempt_id) == second
        assert "Acceptance model" in ask("刚才第二个用的什么模型", 10).text
        assert "12 条预测" in ask("第二个的第2次为什么没有出分", 11).text
        assert "流水线快照" in ask("第二个的流水线", 12).text
        assert "条样本" in ask("第二个用的哪版数据", 13).text
        assert "执行已更新" in ask("对比第一个和第二个", 14).text
        assert "12 条预测" in ask("不是第一个，是第二个", 15).text
        first = ask("那第一个呢", 16)
        assert "暂无缺失" in first.text and "runner_spec_drift" in first.text
        assert ask("还是昨天的", 17).evidence.search == listing.evidence.search
        with scripted(client, second_call):
            conflict = client.post(
                path + "/messages",
                headers=headers,
                json={
                    "version": 18,
                    "allow_model": True,
                    "text": "第二个为什么没有出分？",
                    "language": "zh-CN",
                    "request_id": str(uuid4()),
                    "page": {"page": "evaluations", "task_id": runs[0]},
                },
            ).json()["answer"]
        assert conflict["evidence"]["pending"]
        resolved = client.post(
            path + "/messages",
            headers=headers,
            json={
                "version": 19,
                "text": "选择此执行",
                "language": "zh-CN",
                "request_id": str(uuid4()),
                "choice": conflict["id"],
                "position": 2,
            },
        ).json()["answer"]
        assert "第 3 次执行" in resolved["text"]
        assert "尚无执行记录" in ask("第三个为什么失败", 20).text
        assert (
            client.delete(
                base + f"/dataset-folders/{env['folder_id']}/members/{env['alice_id']}",
                headers=env["admin_h"],
            ).status_code
            == 200
        )
        assert all(
            "产品指南" in row["text"] or "Navigator 聊天暂不可用" in row["text"]
            for row in client.get(path + "/messages").json()
        )
        assert not client.get(path).json()["title"]
        assert not ask("第二个", 21).evidence.evaluations


def test_two_sessions_ownership_and_switch() -> None:
    with TestClient(create_app()) as client, TestClient(create_app()) as admin:
        env = _setup_asr_eval_fixture(client)
        headers = login(client)
        admin.post(
            "/api/auth/login", json={"username": "admin", "password": "AdminPass123!", "client_type": "web"}
        )
        ws = env["ws_id"]
        base = f"/api/workspaces/{ws}"
        nav = base + "/navigator"
        path = nav + "/conversations"
        thread = client.post(path, headers=headers).json()
        assert admin.get(path + "/" + thread["id"]).status_code == 404
        assert admin.get(nav + "/features?q=工作区成员").json()[0]["id"] == "acl.members"
        assert client.get(nav + "/features?q=工作区成员").json() == []
        assert (
            client.put(
                base + "/members/" + env["alice_id"] + "/modules",
                headers=env["admin_h"],
                json={"modules": ["evaluations"]},
            ).status_code
            == 200
        )
        assert client.get(nav + "/features?q=冻结数据集").json() == []
        assert client.get(nav + "/features?q=模型评估").json()
        other = client.post(
            "/api/admin/workspaces", headers=env["admin_h"], json={"slug": "other", "name": "Other"}
        ).json()["id"]
        other_base = f"/api/workspaces/{other}"
        assert (
            client.put(
                other_base + "/members",
                headers=env["admin_h"],
                json={"user_id": env["alice_id"], "is_workspace_admin": False},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/auth/active-workspace", json={"workspace_id": other}, headers=headers
            ).status_code
            == 200
        )
        assert client.get(path).status_code == 409
        assert client.get(other_base + "/navigator/conversations/" + thread["id"]).status_code == 404


def test_cancel_during_tool_and_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from apps.api.schemas.navigator import Ask
    from apps.api.services.navigator import chat

    started, release = Event(), Event()
    from apps.api.services.navigator.scope import Scope

    original = chat.shortcuts.click

    def slow(scope: Scope, ask: Ask) -> tools.Result:
        started.set()
        assert release.wait(8)
        return original(scope, ask)

    monkeypatch.setattr(chat.shortcuts, "click", slow)
    with TestClient(create_app()) as client, TestClient(create_app()) as second:
        env = _setup_asr_eval_fixture(client)
        first_headers, second_headers = login(client), login(second)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        path = url + "/" + client.post(url, headers=first_headers).json()["id"]
        revision = str(uuid4())
        payload = {
            "text": "我的队列",
            "language": "zh-CN",
            "version": 1,
            "request_id": str(uuid4()),
            "page": dict(page="tasks", schema_version=2, revision=revision),
            "quick": dict(key="tasks.queues", revision=revision),
        }
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(client.post, path + "/messages", json=payload, headers=first_headers)
            try:
                assert started.wait(5)
                duplicate = second.post(path + "/messages", json=payload, headers=second_headers)
                assert duplicate.json()["state"] == "running"
                competing = dict(payload, version=2, request_id=str(uuid4()))
                assert (
                    second.post(path + "/messages", json=competing, headers=second_headers).status_code == 409
                )
                cancel = path + "/requests/" + payload["request_id"] + "/cancel"
                assert second.post(cancel, headers=second_headers).json()["state"] == "cancelled"
            finally:
                release.set()
            assert future.result().json()["state"] == "cancelled"
        assert len(client.get(path + "/messages").json()) == 1
        retry = dict(payload, version=2, request_id=str(uuid4()), quick=None, retry_of=payload["request_id"])
        assert (
            client.post(path + "/messages", json=retry, headers=first_headers).json()["state"] == "completed"
        )
        assert len(client.get(path + "/messages").json()) == 3


@pytest.mark.parametrize("enabled", [True, False], ids=["default", "opt-out"])
def test_navigator_web_availability(monkeypatch: pytest.MonkeyPatch, enabled: bool) -> None:
    if enabled:
        monkeypatch.delenv("CEDAR_NAVIGATOR_ENABLED")
    else:
        monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "false")
    for flag in ("ALLOW_MODEL", "WRITES_ENABLED"):
        monkeypatch.delenv("CEDAR_NAVIGATOR_" + flag, raising=False)
    clear_settings_cache()
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        response = client.post(
            "/api/auth/login",
            json={"username": "alice", "password": ALICE_TEST_PASSWORD, "client_type": "web"},
        )
        assert response.json()["navigator_enabled"] is enabled
        base = f"/api/workspaces/{env['ws_id']}"
        capabilities = client.get(base + "/navigator/capabilities")
        if enabled:
            assert capabilities.status_code == 200
            assert capabilities.json()["model_enabled"] is False
            assert capabilities.json()["operations"] == []
        else:
            assert capabilities.status_code == 404
        assert client.get(base + "/evaluations").status_code == 200


def test_migration_round_trip_on_isolated_database() -> None:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    from apps.api.db.migrations.versions import (
        d104_navigator,
        d105_navigator_usage,
        d106_navigator_topics,
        d107_navigator_actions,
        d109_navigator_memory,
    )
    from apps.api.db.session import get_engine

    if "cedar-test." not in TEST_DATABASE_URL:
        pytest.skip("Migration rehearsal requires the disposable dev/test.sh cluster")
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        with get_engine(TEST_DATABASE_URL).begin() as conn:
            before = set(inspect(conn).get_table_names())
            with Operations.context(MigrationContext.configure(conn)):
                d109_navigator_memory.downgrade()
                d107_navigator_actions.downgrade()
                d106_navigator_topics.downgrade()
                d105_navigator_usage.downgrade()
                d104_navigator.downgrade()
                assert len(before - set(inspect(conn).get_table_names())) == 8
                d104_navigator.upgrade()
                d105_navigator_usage.upgrade()
                d106_navigator_topics.upgrade()
                d107_navigator_actions.upgrade()
                d109_navigator_memory.upgrade()
            assert set(inspect(conn).get_table_names()) == before
            assert (
                conn.scalar(text("SELECT count(*) FROM datasets WHERE id=:id"), {"id": env["dataset_id"]})
                == 1
            )


def test_restart_prefs_and_trace_permissions() -> None:
    from apps.api.db.models.evaluation import EvaluationMetric

    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        runner, model = _publish_eval_inputs(client, base, env["admin_h"], env["asr_tpl_id"])
        task = client.post(
            base + "/evaluations",
            json={
                "runner_version_id": runner,
                "model_version_id": model,
                "dataset_version_id": env["test_ver_id"],
                "inputs": {},
            },
            headers=env["alice_h"],
        ).json()
        with get_session_factory(TEST_DATABASE_URL)() as db:
            for key in ("WER", "CER"):
                db.add(
                    EvaluationMetric(
                        workspace_id=UUID(env["ws_id"]),
                        run_id=UUID(task["id"]),
                        attempt_id=UUID(task["latest_attempt"]["id"]),
                        metric_key=key,
                        value=2.0,
                        unit="%",
                    )
                )
            db.commit()
        headers = login(client)
        nav = base + "/navigator"
        saved = client.post(
            nav + "/memories", json={"key": "metric", "value": "WER", "confirmed": True}, headers=headers
        ).json()
    clear_settings_cache()
    with TestClient(create_app()) as client:
        headers = login(client)
        url = nav + "/conversations"
        path = url + "/" + client.post(url, headers=headers).json()["id"]

        def ask(text: str, version: int, ignore: bool = False) -> Message:
            call = {
                1: dict(tool="resolve_reference"),
                3: dict(tool="summarize_report", metric_keys=["CER"]),
                5: dict(tool="navigate_to", feature_id="tasks.claim"),
                8: dict(tool="trace_version"),
                9: dict(tool="trace_version"),
                10: dict(tool="trace_version"),
            }.get(version, dict(tool="summarize_report"))
            with scripted(client, call):
                res = client.post(
                    path + "/messages",
                    headers=headers,
                    json={
                        "request_id": str(uuid4()),
                        "version": version,
                        "text": text,
                        "language": "zh-CN",
                        "ignore_memory": ignore,
                        "allow_model": True,
                        "page": {"page": "evaluations", "task_id": task["id"]},
                    },
                )
            assert res.status_code == 200, res.text
            return Message.model_validate(res.json()["answer"])

        assert not ask("第二个", 1).evidence.evaluations
        first = ask("看看指标", 2)
        assert first.text.startswith("WER 2 %") and first.evidence.memory_ids == [UUID(saved["id"])]
        assert ask("本轮看CER", 3).text.startswith("CER")
        assert ask("看看指标", 4, True).text.startswith("CER")
        assert not ask("领取任务", 5).evidence.memory_ids
        mem = nav + "/memories/" + saved["id"]
        change = {"key": "metric", "value": "CER", "confirmed": True, "version": 1}
        assert client.patch(mem, json=change, headers=headers).status_code == 200
        assert client.patch(mem, json=change, headers=headers).status_code == 409
        assert ask("看看指标", 6).text.startswith("CER")
        assert client.delete(mem + "?version=2", headers=headers).status_code == 204
        assert not ask("指标", 7).evidence.memory_ids
        modules = base + "/members/" + env["alice_id"] + "/modules"
        assert not ask("版本血缘", 8).evidence.resources
        assert client.put(
            modules, headers=env["admin_h"], json={"modules": ["datasets", "evaluations", "projects"]}
        ).is_success
        source = ask("版本血缘", 9)
        assert source.evidence.resources[0].label == "ASR Proj"
        assert client.put(
            modules, headers=env["admin_h"], json={"modules": ["datasets", "evaluations"]}
        ).is_success
        assert "ASR Proj" not in client.get(path + "/messages").text
        assert not ask("版本血缘", 10).evidence.resources


def test_acceptance_metrics_and_stale_reference() -> None:
    from pathlib import Path

    from sqlalchemy import text

    from apps.api.db.models.navigator import RunRow

    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        head = login(client)
        base = f"/api/workspaces/{env['ws_id']}"
        nav = base + "/navigator"
        url = nav + "/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"]

        def send(query: str, version: int) -> Message:
            with scripted(
                client, *([dict(tool="navigate_to", feature_id="evaluations.home")] if version == 1 else [])
            ):
                response = client.post(
                    path + "/messages",
                    headers=head,
                    json={
                        "text": query,
                        "allow_model": version == 1,
                        "version": version,
                        "language": "zh-CN",
                        "request_id": str(uuid4()),
                    },
                )
            assert response.status_code == 200
            return Message.model_validate(response.json()["answer"])

        first = send("打开模型评估", 1)
        action = path + f"/requests/{first.request_id}/feedback"
        assert (
            client.put(
                action, headers=head, json={"feedback": "helpful", "feature_id": "acl.modules"}
            ).status_code
            == 422
        )
        assert (
            client.put(
                action, headers=head, json={"navigation": "arrived", "feature_id": "evaluations.home"}
            ).status_code
            == 200
        )
        assert client.put(action, headers=head, json={"feedback": "helpful"}).status_code == 200
        another = url + "/" + client.post(url, headers=head).json()["id"]
        assert (
            client.post(
                another + "/messages",
                headers=head,
                json={
                    "request_id": str(uuid4()),
                    "version": 1,
                    "text": "choose",
                    "language": "en",
                    "choice": str(first.id),
                    "position": 1,
                },
            ).status_code
            == 404
        )
        for version in range(2, 7):
            send("sensitive-local-text" + "a" * 3600, version)
        with get_session_factory(TEST_DATABASE_URL)() as db:
            sql = (
                Path(__file__).resolve().parents[1] / "harness/plan/release_1.0.3/acceptance_metrics.sql"
            ).read_text()
            rows = db.execute(text(sql)).mappings().all()
            assert sum(r["requests"] for r in rows) == 6
            assert sum(r["compacted"] for r in rows) >= 2
            assert any(r["feedback"] == "helpful" and r["navigation"] == "arrived" for r in rows)
            assert "sensitive-local-text" not in str(rows)
            from sqlalchemy import select

            assert all("sensitive-local-text" not in str(r.budget) for r in db.scalars(select(RunRow)))
        assert client.put(
            base + "/members/" + env["alice_id"] + "/modules",
            headers=env["admin_h"],
            json={"modules": ["datasets"]},
        ).is_success
        assert client.put(action, headers=head, json={"feedback": "unhelpful"}).status_code == 404
        assert not client.get(path + f"/requests/{first.request_id}").json()["answer"]
