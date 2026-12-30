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
from apps.api.enums.navigator import Destination
from apps.api.main import create_app
from apps.api.schemas.navigator import Feature, Language
from apps.api.services.navigator import composition, gateway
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


@pytest.mark.parametrize(
    "markdown",
    ["Untranslated text", "点击 https://example.org", "查看 <script>", "查看 {{facts}}", "点击 [链接](foo)"],
)
def test_composition_must_be_safe_and_localized(markdown: str) -> None:
    answer = gateway.Answer(source="exports.create", steps=[0, 1], markdown=markdown)
    with pytest.raises(Unavailable):
        answer.checked("exports.create", chinese=True)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Runner 有多少个？", "zh-CN"),
        ("How do I export 「测试数据集」?", "en"),
        ("查看 `ASR Demo` 的进展", "zh-CN"),
        ("How many runners?", "en"),
        ("2", None),
        ("WER?", None),
    ],
)
def test_chat_language_is_independent_of_ui(
    question: str, expected: str | None
) -> None:
    from apps.api.services.navigator.natural import question_language

    assert question_language(question) == expected


def test_fact_placement_never_changes_values_or_grants_controls() -> None:
    from pydantic import ValidationError

    result = "共有 2 名成员。"
    for placement, text in (
        ("before", result + "\n\n**成员统计**"),
        ("after", "**成员统计**\n\n" + result),
    ):
        answer = gateway.FactAnswer(
            source="reader", markdown="**成员统计**", placement=placement
        )
        assert answer.render("reader", True, result) == text
        with pytest.raises(Unavailable, match="invalid_source"):
            answer.render("other", True, result)
    for markdown in ("共有 99 人", "查看 {{facts}}", "![链接](foo)", "<img src=x>"):
        with pytest.raises(Unavailable):
            gateway.FactAnswer(
                source="reader", markdown=markdown, placement="before"
            ).render("reader", True, result)
    for extra in ({"operation": "create_user"}, {"confirmed": True}, {"action_id": "fake"}):
        with pytest.raises(ValidationError):
            gateway.ResponseText.model_validate(
                dict(source="reader", markdown="请确认", **extra)
            )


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

    def mock(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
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
        elif case == "bad":
            part = {"text": '{"source":"admin.delete","steps":[0,1],"markdown":"错误来源"}'}
        else:
            assert "functionResponse" not in serialized
            assert "tools" not in body and "toolConfig" not in body
            assert body["generationConfig"]["responseJsonSchema"]["required"] == ["source", "markdown", "steps"]
            part = {"text": '{"source":"evaluations.create","steps":[0,1],"markdown":"准备冻结版本、模型和执行器。核对版本再提交评估。"}'}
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
                assert seen == ["countTokens", "generateContent"] * 2
            if case == "fail":
                assert data["fallback"] == "rate_limited"
            if case == "bad":
                assert data["fallback"] == "invalid_source"
        assert client.delete(path, headers=head).status_code == 204
        with get_session_factory(TEST_DATABASE_URL)() as db:
            ledger = db.scalars(select(ModelCallRow).order_by(ModelCallRow.created_at)).all()
            assert [call.actual_micros for call in ledger] == [275, 275, 275, 275, None]
            assert all(call.run_id is None for call in ledger)
            assert ledger[-1].reserved_micros == 20160
            assert prune_anonymous(db, enabled(), ledger[-1].created_at) == 0
            assert prune_anonymous(db, enabled(), ledger[-1].created_at + timedelta(days=91)) == 4
            assert db.scalar(select(func.count()).select_from(ModelCallRow)) == 1
            assert not db.scalar(select(func.count()).select_from(RunRow))


def test_export_guide_validates_english_indices_before_localizing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_navigator_views import snapshot

    original = composition.get_feature_guide
    target = "exports.create"
    source = target
    indices = [0, 1, 2, 3]

    def guide(
        allowed: set[Destination], language: Language, feature_id: str
    ) -> Feature | None:
        card = original(allowed, language, feature_id)
        if card and language == "en" and feature_id == target:
            # The guide is always English, regardless of interface language.
            return card.model_copy(
                update={"guide": "Select a version. Choose a format. Export. Download."}
            )
        return card

    def provider(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 500}
        part: Payload
        if is_plan(body):
            part = {
                "text": json.dumps(
                    {
                        "call": {"tool": "get_feature_guide", "feature_id": target},
                        "finish": True,
                    }
                )
            }
        else:
            assert "Choose a format." in json.dumps(body)
            assert "我应该如何" in json.dumps(body, ensure_ascii=False)
            part = {"text": json.dumps({
                "source": source, "steps": indices,
                "markdown": "**选择冻结版本**，选择导出格式。生成导出文件。从导出历史下载。",
            })}
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 500, "totalTokenCount": 550},
            "candidates": [{"content": {"parts": [part]}}],
        }

    monkeypatch.setattr(composition, "get_feature_guide", guide)
    monkeypatch.setattr(gateway, "post", provider)
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=enabled()))
    ) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success
        head = login(client)
        url = base + "/navigator/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"] + "/messages"
        page = snapshot("datasets", "dataset", object_id=env["dataset_id"])
        page["version_id"] = env["test_ver_id"]
        for version, (source, indices) in enumerate(
            [
                (target, [0, 1, 2, 3]),
                (target, [0]),
                (target, [0, 4]),
                (target, [0, 0]),
                (target, [1]),
                (target, [0, 2, 1]),
                ("exports.home", [0]),
            ],
            1,
        ):
            response = client.post(
                path,
                headers=head,
                json={
                    "text": "我应该如何导出这个数据集",
                    "page": page,
                    "request_id": str(uuid4()),
                    "version": version,
                    "language": "en",
                    "allow_model": True,
                },
            )
            assert response.is_success
            run = response.json()
            answer = run["answer"]
            assert answer["language"] == "zh-CN"
            assert not answer["evidence"]["operation"]
            if version == 1:
                assert not run["fallback"]
                assert "生成导出文件" in answer["text"] and "导出历史" in answer["text"]
                assert "Choose a format" not in answer["text"]
                assert answer["evidence"]["features"][0]["id"] == target
            else:
                assert run["fallback"] == "invalid_source"
                assert not answer["evidence"]["features"]
                assert "Navigator" in answer["text"] and "Gemini" not in answer["text"]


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
        "still_full",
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
            if case == "still_full":
                return {"totalTokens": 25600}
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
        part = {"text": '{"source":"evaluations.create","steps":[0,1],"markdown":"准备冻结版本、模型和执行器。核对版本再提交评估。"}'}
        if case == "recount" and is_plan(body):
            part = GUIDE_PLAN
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
        if case == "still_full":
            assert calls == ["countTokens", "countTokens"]
            assert result["fallback"] == "context_limit"
            assert not result["answer"]["evidence"]["generated"]
            with get_session_factory(TEST_DATABASE_URL)() as db:
                assert db.scalar(select(ModelCallRow)) is None
        if case == "recount":
            assert calls == ["countTokens"] + ["countTokens","generateContent"]*2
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
        assert "tools" not in body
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
        assert res.json()["fallback"] == "invalid_tool"
        assert not res.json()["answer"]["evidence"]["generated"]
        # Any provider attempt to select another tool in the answer phase is rejected.
        assert generations == 2
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert db.scalar(select(func.count()).select_from(ToolCallRow)) == 1
            assert db.scalar(select(func.count()).select_from(ModelCallRow)) == generations


def test_direct_answer_is_checked_and_billed_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.api.db.models.navigator import ActionRow, ToolCallRow

    calls: list[str] = []
    candidate: Payload = {}

    def respond(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        calls.append(method)
        if method == "countTokens":
            return {"totalTokens": 500}
        assert is_plan(body)
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 500, "totalTokenCount": 520},
            "candidates": [{"content": {"parts": [{"text": json.dumps(candidate)}]}}],
        }

    monkeypatch.setattr(gateway, "post", respond)
    variants = [
        ({"direct_answer": "你好！"}, True),
        ({"direct_answer": "Hello"}, False),
        ({"direct_answer": "共有 20 名成员。"}, False),
        ({"direct_answer": "查看 [说明](https://example.org)"}, False),
        ({"direct_answer": "你好！", "tool": "create_dataset"}, False),
    ]
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=enabled()))
    ) as c:
        env = _setup_asr_eval_fixture(c)
        head = login(c)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        for call, valid in variants:
            candidate = {"call": call, "finish": True}
            path = url + "/" + c.post(url, headers=head).json()["id"] + "/messages"
            request = dict(
                text="你好",
                version=1,
                request_id=str(uuid4()),
                language="en",
                allow_model=True,
            )
            calls.clear()
            for _ in range(2):
                response = c.post(path, headers=head, json=request)
                assert response.is_success
                run = response.json()
                assert run["answer"]["evidence"]["generated"] is valid
                if valid:
                    assert not run["fallback"] and run["answer"]["text"] == "你好！"
                else:
                    assert run["fallback"] == "invalid_reply"
            assert calls == ["countTokens", "generateContent"]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert not db.scalar(select(func.count()).select_from(ToolCallRow))
            assert not db.scalar(select(func.count()).select_from(ActionRow))
            assert db.scalar(select(func.count()).select_from(ModelCallRow)) == len(
                variants
            )


def test_standard_chat_needs_selected_policy_and_current_consent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in {
        "ENABLED": "true", "ALLOW_MODEL": "true",
        "WORKSPACE_DAILY_MICROS": "100000", "PLATFORM_DAILY_MICROS": "100000",
    }.items():
        monkeypatch.setenv("CEDAR_NAVIGATOR_" + name, value)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-browser-only")
    for policy in ("", "true", "screened-v2"):
        monkeypatch.setenv("CEDAR_NAVIGATOR_TEXT_POLICY", policy)
        assert AppSettings.from_env().navigator.review_text is None
    monkeypatch.setenv("CEDAR_NAVIGATOR_TEXT_POLICY", "screened-v1")
    settings = AppSettings.from_env()
    assert settings.navigator.generated_history_only
    assert settings.navigator.requires_external_consent
    assert not settings.navigator.isolated_actions
    seen: list[str] = []

    def mock(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        seen.append(method)
        assert "synthetic@example.org" not in json.dumps(body)
        if method == "countTokens":
            return {"totalTokens": 500}
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 500, "totalTokenCount": 550},
            "candidates": [{"content": {"parts": [
                {"text": json.dumps({"call": {"direct_answer": "Hello!"}, "finish": True})}
            ]}}],
        }

    monkeypatch.setattr(gateway, "post", mock)
    with TestClient(create_app(settings)) as client:
        env = _setup_asr_eval_fixture(client)
        head = login(client)
        base = f"/api/workspaces/{env['ws_id']}/navigator"
        assert client.get(base + "/capabilities", headers=head).json()["requires_external_consent"]
        url = base + "/conversations"
        path = url + "/" + client.post(url, headers=head).json()["id"] + "/messages"
        for version, (text, consent, expected) in enumerate((
            ("Hello", False, False),
            ("synthetic@example.org", True, False),
            ("Hello", True, True),
            ("Hello", False, False),
        ), 1):
            seen.clear()
            res = client.post(path, headers=head, json={
                "text": text, "request_id": str(uuid4()), "allow_model": True,
                "language": "en", "external_consent": consent, "version": version,
            })
            assert res.status_code == 200
            assert seen == (["countTokens", "generateContent"] if expected else [])
            assert res.json()["answer"]["evidence"]["generated"] is expected
