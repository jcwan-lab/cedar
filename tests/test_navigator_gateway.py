import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_evaluations import TEST_DATABASE_URL, _setup_asr_eval_fixture
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import AppSettings, NavigatorSettings
from apps.api.db.models.navigator import ModelCallRow, RunRow
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.navigator import gateway
from apps.api.services.navigator.accounting import (
    prune_anonymous,
    reserve,
    route_for,
    settle,
)
from apps.api.services.navigator.gateway import Payload, Unavailable
from apps.api.services.navigator.protocol import ModelRoute


def approved_guide(_member: UUID, _cid: UUID, role: str, text: str) -> str | None:
    if role == "current":
        return text.replace("private-raw-query","[redacted]")
    return None


def is_plan(body: Payload) -> bool:
    config = body.get("generationConfig")
    if not isinstance(config, dict):
        return False
    schema = config.get("responseJsonSchema")
    return isinstance(schema, dict) and schema.get("required") == ["call", "finish"]


GUIDE_PLAN = {"text": json.dumps({"call":{"tool":"get_feature_guide","feature_id":"evaluations.create"},"finish":True})}


def enabled() -> NavigatorSettings:
    return NavigatorSettings(
        enabled=True,
        review_text=approved_guide,
        allow_model=True,
        key="fixture",
        workspace_daily_micros=100000,
        platform_daily_micros=200000,
    )


def test_offline_model_and_anonymous_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    case = "ok"

    def mock(route: ModelRoute, method: str, key: str, body: Payload, timeout: float) -> Payload:
        assert 0 < timeout <= 30
        assert get_engine(TEST_DATABASE_URL).pool.checkedout() == 0
        seen.append(method)
        serialized = json.dumps(body)
        assert "private-raw-query" not in serialized and "fixture" not in serialized
        if method == "countTokens":
            assert "generateContentRequest" in body
            if case == "count":
                raise Unavailable("provider")
            return {"totalTokens": 30000 if case == "overflow" else 500}
        if case == "fail":
            raise Unavailable("rate_limited")
        if is_plan(body):
            part = GUIDE_PLAN
        elif "synthetic-signature" in serialized:
            assert "functionResponse" in serialized
            assert "tools" not in body and "toolConfig" not in body
            assert body["generationConfig"]["responseJsonSchema"]["required"] == ["source", "steps"]
            part = {"text": '{"source":"evaluations.create","steps":[0,1]}'}
        elif case == "bad":
            part = {"text": '{"source":"admin.delete","steps":[0]}'}
        else:
            assert body["toolConfig"]["functionCallingConfig"] == {
                "mode": "ANY", "allowedFunctionNames": ["get_feature_guide"]
            }
            part = {
                "functionCall": {"name": "get_feature_guide", "args": {"id": "evaluations.create"}},
                "thoughtSignature": "synthetic-signature",
            }
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 500, "totalTokenCount": 550},
            "candidates": [{"content": {"parts": [part]}}],
        }

    monkeypatch.setattr(gateway, "post", mock)
    with TestClient(create_app(replace(AppSettings.from_env(), navigator=enabled()))) as client:
        env = _setup_asr_eval_fixture(client)
        head = login(client)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"]
        for i, case in enumerate(("local", "ok", "count", "overflow", "bad", "fail"), 1):
            res = client.post(
                path + "/messages",
                headers=head,
                json={
                    "text": "如何发起评估 private-raw-query",
                    "request_id": str(uuid4()),
                    "allow_model": case != "local",
                    "language": "zh-CN",
                    "version": i,
                },
            )
            assert res.status_code == 200, res.text
            data = res.json()
            assert data["state"] == "completed"
            assert data["answer"]["evidence"]["generated"] is (case == "ok"), data
            assert "synthetic-signature" not in res.text and "admin.delete" not in res.text
            if case == "local":
                assert not seen
            if case == "ok":
                assert seen == ["countTokens", "generateContent"] * 3
            if case == "fail":
                assert data["fallback"] == "rate_limited"
            if case == "bad":
                assert data["fallback"] == "missing_tool_call"
        assert client.delete(path, headers=head).status_code == 204
        with get_session_factory(TEST_DATABASE_URL)() as db:
            ledger = db.scalars(select(ModelCallRow).order_by(ModelCallRow.created_at)).all()
            assert [call.actual_micros for call in ledger] == [275, 275, 275, 275, 275, None]
            assert all(call.run_id is None for call in ledger)
            assert ledger[-1].reserved_micros == 20160
            assert prune_anonymous(db, enabled(), ledger[-1].created_at) == 0
            assert prune_anonymous(db, enabled(), ledger[-1].created_at + timedelta(days=91)) == 5
            assert db.scalar(select(func.count()).select_from(ModelCallRow)) == 1
            assert not db.scalar(select(func.count()).select_from(RunRow))


def test_budget_across_days_and_workspaces() -> None:
    with TestClient(create_app(replace(AppSettings.from_env(), navigator=enabled()))) as client:
        env = _setup_asr_eval_fixture(client)
        head = login(client)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"]
        result = client.post(
            path + "/messages",
            headers=head,
            json={"text": "模型评估", "request_id": str(uuid4()), "language": "zh-CN", "version": 1},
        )
        run = UUID(result.json()["id"])
        workspace = UUID(env["ws_id"])
        settings = enabled()
        route = route_for(settings)
        today = datetime(2026, 12, 29, 23, 59, tzinfo=UTC)
        with get_session_factory(TEST_DATABASE_URL)() as db:
            charge = reserve(db, settings, route, workspace, run, 1, "answer", 100000, now=today)
            assert charge
            db.commit()
            assert not reserve(db, settings, route, workspace, run, 2, "answer", 1, now=today)
            assert reserve(db, settings, route, uuid4(), run, 2, "answer", 100000, now=today)
            assert not reserve(db, settings, route, uuid4(), run, 3, "answer", 1, now=today)
            assert reserve(
                db, settings, route, workspace, run, 3, "answer", 1, now=today + timedelta(minutes=1)
            )
            settle(db, charge, 30, None, 100, 20)
            assert reserve(db, settings, route, workspace, run, 4, "answer", 20000, now=today)

        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        barrier = Barrier(2)

        def spend(ordinal: int) -> bool:
            with get_session_factory(TEST_DATABASE_URL)() as db:
                barrier.wait(timeout=5)
                record = reserve(
                    db,
                    settings,
                    route,
                    workspace,
                    run,
                    ordinal,
                    "answer",
                    60000,
                    now=today + timedelta(days=2),
                )
                db.commit()
                return record is not None

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(spend, [5, 6])) == [False, True]


def test_safe_defaults() -> None:
    assert not replace(enabled(), key="").model_enabled
    assert not replace(enabled(), model="other").model_enabled
    assert not replace(enabled(), workspace_daily_micros=0).model_enabled
    assert "fixture" not in repr(enabled())


@pytest.mark.parametrize(
    "case",
    [
        "delete",
        "cancel",
        "permission",
        "revoked_at_write",
        "disabled_account",
        "memory",
        "budget",
        "rate",
        "redirect",
        "bad_call",
        "recount",
        "timeout",
        "expired",
    ],
)
def test_late_reply_and_guards(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    settings = enabled()
    if case == "budget":
        settings = replace(settings, workspace_daily_micros=1)
    if case == "rate":
        settings = replace(settings, queries_per_minute=1)
    calls: list[str] = []
    rid = str(uuid4())

    def fake(route: ModelRoute, method: str, key: str, body: Payload, timeout: float) -> Payload:
        calls.append(method)
        if method == "countTokens":
            if case == "permission":
                res = client.put(
                    base + "/members/" + env["alice_id"] + "/modules",
                    headers=env["admin_h"],
                    json={"modules": ["datasets"]},
                )
                assert res.status_code == 200
            return {"totalTokens": 25600 if case == "recount" and len(calls) == 1 else 400}
        if case == "revoked_at_write":
            assert other.put(
                base + "/members/" + env["alice_id"] + "/modules",
                headers=env["admin_h"],
                json={"modules": ["datasets"]},
            ).is_success
        if case == "disabled_account":
            from apps.api.db.models.access import User

            with get_session_factory(TEST_DATABASE_URL)() as db:
                user = db.get(User, UUID(env["alice_id"]))
                assert user
                user.is_active = False
                db.commit()
        if case == "timeout":
            raise Unavailable("timeout")
        if case == "expired":
            with get_session_factory(TEST_DATABASE_URL)() as db:
                active = db.scalar(select(RunRow).where(RunRow.request_id == UUID(rid)))
                assert active
                active.deadline = datetime.now(UTC) - timedelta(seconds=5)
                db.commit()
            assert other.get(path + "/requests/" + rid).json()["state"] == "timed_out"
        if case == "delete":
            assert other.delete(path, headers=second).status_code == 204
        if case == "cancel":
            assert (
                other.post(path + "/requests/" + rid + "/cancel", headers=second).json()["state"]
                == "cancelled"
            )
        if case == "memory":
            assert (
                other.post(
                    base + "/navigator/memories",
                    headers=second,
                    json={"confirmed": True, "key": "format", "value": "brief"},
                ).status_code
                == 200
            )
        part = {"text": '{"source":"evaluations.create","steps":[0]}'}
        if case == "recount" and is_plan(body):
            part = GUIDE_PLAN
        if case == "recount" and "tools" in body:
            part = {
                "functionCall": {"name": "get_feature_guide", "args": {"id": "evaluations.create"}},
                "thoughtSignature": "fixture",
            }
        if case == "bad_call":
            part = {"functionCall": {"name": "write", "args": {"id": "forbidden"}}}
        return {
            "modelVersion": "unverified" if case == "redirect" else route.model,
            "usageMetadata": {"promptTokenCount": 400, "totalTokenCount": 420},
            "candidates": [{"content": {"parts": [part]}}],
        }

    monkeypatch.setattr(gateway, "post", fake)
    cfg = replace(AppSettings.from_env(), navigator=settings)
    with TestClient(create_app(cfg)) as client, TestClient(create_app(cfg)) as other:
        env = _setup_asr_eval_fixture(client)
        head, second = login(client), login(other)
        base = f"/api/workspaces/{env['ws_id']}"
        url = base + "/navigator/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"]
        payload = {
            "text": "如何发起评估",
            "request_id": rid,
            "allow_model": True,
            "language": "zh-CN",
            "version": 1,
        }
        res = client.post(path + "/messages", json=payload, headers=head)
        if case == "disabled_account":
            assert res.status_code == 401, res.text
            with get_session_factory(TEST_DATABASE_URL)() as db:
                run = db.scalar(select(RunRow).where(RunRow.request_id == UUID(rid)))
                assert run and not run.answer_id
            return
        if case == "delete":
            assert res.status_code == 404
            assert other.get(path).status_code == 404
            with get_session_factory(TEST_DATABASE_URL)() as db:
                call = db.scalar(select(ModelCallRow))
                assert call and call.run_id is None and call.actual_micros == 170
            return
        assert res.status_code == 200, res.text
        result = res.json()
        if case == "expired":
            assert result["state"] == "timed_out" and not result["answer"]
            assert len(other.get(path + "/messages").json()) == 1
            return
        if case == "timeout":
            assert result["fallback"] == "timeout" and not result["answer"]["evidence"]["generated"]
            with get_session_factory(TEST_DATABASE_URL)() as db:
                record = db.scalar(select(ModelCallRow))
                assert record and record.actual_micros is None and record.reserved_micros > 0
        if case in ("cancel", "permission", "memory", "revoked_at_write"):
            assert result["state"] == "cancelled" and not result["answer"]
            assert not any(m["role"] == "assistant" for m in other.get(path + "/messages").json())
        if case == "permission":
            assert calls == ["countTokens"]
        if case == "budget":
            assert calls == []
        if case in ("redirect", "budget", "bad_call"):
            assert (
                result["fallback"]
                == {"redirect": "model_version", "budget": "daily_limit", "bad_call": "invalid_tool"}[case]
            )
            assert not result["answer"]["evidence"]["generated"]
        if case == "rate":
            assert (
                client.post(
                    path + "/messages", json=dict(payload, version=2, request_id=str(uuid4())), headers=head
                ).status_code
                == 429
            )
        if case == "recount":
            assert calls == ["countTokens"] + ["countTokens","generateContent"]*3
            assert result["answer"]["evidence"]["generated"]


@pytest.mark.parametrize("parallel", [1, 4, 5])
def test_generation_limits(monkeypatch: pytest.MonkeyPatch, parallel: int) -> None:
    from apps.api.db.models.navigator import ToolCallRow

    generations = 0

    def fake(route: ModelRoute, method: str, key: str, body: Payload, timeout: float) -> Payload:
        nonlocal generations
        if method == "countTokens":
            return {"totalTokens": 800}
        generations += 1
        parts: list[Payload] = [
            {
                "functionCall": {
                    "name": "get_feature_guide",
                    "args": {"id": "evaluations.create"},
                    "id": f"{generations}-{i}",
                }
            }
            for i in range(parallel)
        ]
        parts[0]["thoughtSignature"] = "ephemeral"
        if is_plan(body):
            parts=[GUIDE_PLAN]
        elif "tools" not in body:
            assert parallel < 5
            parts = [{"text": '{"source":"evaluations.create","steps":[0,1]}'}]
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 800, "totalTokenCount": 900},
            "candidates": [{"content": {"parts": parts}}],
        }

    monkeypatch.setattr(gateway, "post", fake)
    with TestClient(create_app(replace(AppSettings.from_env(), navigator=enabled()))) as client:
        env = _setup_asr_eval_fixture(client)
        head = login(client)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"]
        res = client.post(
            path + "/messages",
            headers=head,
            json={
                "text": "如何发起评估",
                "request_id": str(uuid4()),
                "version": 1,
                "language": "zh-CN",
                "allow_model": True,
            },
        )
        assert res.status_code == 200
        assert "ephemeral" not in res.text
        assert res.json()["answer"]["evidence"]["generated"] is (parallel < 5)
        # Once the requested guide has been fetched the next turn must be the structured answer.
        assert generations == {1: 3, 4: 3, 5: 2}[parallel]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert db.scalar(select(func.count()).select_from(ToolCallRow)) == {1: 1, 4: 4, 5: 1}[parallel]
            assert db.scalar(select(func.count()).select_from(ModelCallRow)) == generations
