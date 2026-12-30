"""Exercise the planner and semantic history via a deterministic, network-free provider."""

import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from navigator_script import with_answers
from fastapi.testclient import TestClient
from navigator_gemini_acceptance import fixture_plan
from sqlalchemy import select
from test_evaluations import TEST_DATABASE_URL, _setup_asr_eval_fixture
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login
from test_navigator_gateway import enabled

from apps.api.core.settings import AppSettings
from apps.api.db.models.navigator import ConversationRow, ModelCallRow, ToolCallRow
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.services.navigator import gateway
from apps.api.services.navigator.context import Part, Unit, compact
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.protocol import ModelRoute


@pytest.mark.parametrize("boundary", [2560, 3840, 8960, 10080, 11200, 25600, 27200])
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_exact_boundaries(boundary: int, delta: int) -> None:
    policy = enabled().context
    part = (
        Part.HISTORY
        if boundary == 2560
        else Part.BUSINESS
        if boundary == 3840
        else Part.WORKING
    )
    size = boundary + delta
    window = compact(
        policy, {part: [Unit("old", size - 500), Unit("current", 500, True)]}
    )
    assert window.global_pressure == (size >= policy.global_high)
    assert window.urgent == (part == Part.WORKING and size >= policy.urgent)
    assert window.after == (size if size < min(boundary, 8960) else 500)
    assert window.can_generate
    forced = compact(policy, {part: [Unit("protected", size, True)]})
    if size >= 25600:
        assert not forced.can_generate


def approve_fixture(member: UUID, cid: UUID, role: str, text: str) -> str:
    return text.replace("sensitive-local", "[redacted]").replace(
        "测试名称", "[redacted]"
    )


def test_planner_and_rolling_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    steps: list[dict[str, object]] = []
    invalid = False
    summaries = 0

    def fake(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        nonlocal summaries
        text = json.dumps(body, ensure_ascii=False)
        assert "sensitive-local" not in text and "测试名称" not in text
        if method == "countTokens":
            return {"totalTokens": 660}
        config = body["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        schema = config["responseJsonSchema"]
        assert schema["additionalProperties"] is False
        if "Summarize reviewed" in text:
            assert set(schema["required"]) == {
                "summary",
                "retire",
                "current_goal",
                "corrections",
                "key_facts",
                "decisions",
                "pending_tasks",
            }
            ids = schema["$defs"]["Quote"]["enum"]
            assert ids
            headline = schema["properties"]["summary"]
            if summaries:
                assert headline["enum"] == [k for k in ids if not k.startswith("P")]
            else:
                assert headline["$ref"] == "#/$defs/Quote"
            summaries += 1
            ctx = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
            seq = ctx["sources"][-1]["sequence"]
            if summaries > 1:
                assert ctx["previous"] and ctx["previous"]["schema_version"] == 2
            reply = {
                "summary": "Q999999.1" if invalid else f"Q{seq}.1",
                "retire": [],
                "current_goal": None,
                "key_facts": [],
                "corrections": [],
                "decisions": [],
                "pending_tasks": [],
            }
        else:
            request = json.loads(body["contents"][0]["parts"][0]["text"])
            assert request["context"]["question"] and "terms" not in request["context"]
            assert "candidates" not in request["context"]
            assert (
                schema["$defs"]["feature_id"]["enum"] == request["context"]["features"]
            )
            allowed = {
                t
                for b in schema["properties"]["call"]["anyOf"]
                if "tool" in b["properties"]
                for t in b["properties"]["tool"]["enum"]
            }
            assert set(request["context"]["contracts"]) == allowed
            assert schema["required"] == ["call", "finish"]
            checked = any(
                item["data"]["tool"] == "create_dataset"
                and item["data"].get("confirmation_required")
                for item in request["observations"]
            )
            assert ("create_dataset" in allowed) == checked
            assert "create_project" not in allowed
            assert "search_datasets" in allowed
            reply = fixture_plan(steps.pop(0))
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 660, "totalTokenCount": 720},
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}],
        }

    monkeypatch.setattr(gateway, "post", with_answers(fake))
    cfg = replace(
        AppSettings.from_env(),
        navigator=replace(
            enabled(),
            writes_enabled=True,
            review_text=approve_fixture,
            workspace_daily_micros=1000000,
            platform_daily_micros=2000000,
        ),
    )
    with TestClient(create_app(cfg)) as c:
        env = _setup_asr_eval_fixture(c)
        headers = login(c)
        url = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        cid = c.post(url, headers=headers).json()["id"]
        path = url + "/" + cid

        def submit(v: int, q: str, model: bool = True) -> dict[str, object]:
            resp = c.post(
                path + "/messages",
                headers=headers,
                json={
                    "text": q,
                    "language": "en",
                    "version": v,
                    "request_id": str(uuid4()),
                    "allow_model": model,
                },
            )
            assert resp.is_success, resp.text
            return resp.json()

        steps.extend(
            [
                {
                    "tool": "search_capabilities",
                    "creation": {
                        "feature_id": "datasets.create",
                        "request_quote": "新建一个数据集",
                    },
                },
                {"tool": "list_dataset_options"},
                {"tool": "create_dataset", "finish": True},
            ]
        )
        reply = submit(1, "新建一个数据集 测试名称 sensitive-local")
        assert not steps
        assert reply["answer"]["evidence"]["generated"]
        assert reply["answer"]["evidence"]["operation"] == "create_dataset"
        assert reply["answer"]["evidence"]["action_id"] is None
        sessions = get_session_factory(TEST_DATABASE_URL)
        with sessions() as db:
            calls = db.scalars(select(ToolCallRow).order_by(ToolCallRow.ordinal)).all()
            assert len(calls) == 3 and all(
                row.origin == "navigator_native" for row in calls
            )
        steps.append({"tool": "delete_all", "finish": True})
        assert submit(2, "sensitive-local")["fallback"] == "invalid_tool"
        steps.extend([{"tool": "get_page_context"}] * 2)
        assert submit(3, "当前页面")["fallback"] == "invalid_tool"

        def snapshot() -> dict[str, object]:
            with sessions() as db:
                return db.get(ConversationRow, UUID(cid)).semantic

        for i in (4, 5, 6):
            submit(i, "sensitive-local" + "评估" * 480, False)
        steps.append({"tool": "search_datasets", "finish": False})
        listed = submit(7, "列出数据集")
        assert not steps and not listed["fallback"]
        assert {ref["id"] for ref in listed["answer"]["evidence"]["resources"]} == {
            env["test_ver_id"],
            env["train_ver_id"],
        }
        first = snapshot()
        assert first and summaries == 1
        for i in (8, 9, 10):
            submit(i, "sensitive-local" + "评估" * 480, False)
        invalid = True
        steps.append({"tool": "search_datasets", "finish": True})
        submit(11, "列出数据集")
        assert snapshot() == first
        invalid = False
        steps.append({"tool": "search_datasets", "finish": True})
        submit(12, "列出数据集")
        second = snapshot()
        assert second["version"] == 2 and second["cursor"] > first["cursor"]
        assert "sensitive-local" not in str(second)
        for i in (13, 14, 15):
            submit(i, "评估" * 480, False)
        calls: list[str] = []

        def unavailable(
            route: ModelRoute, method: str, key: str, body: Payload, timeout: float
        ) -> Payload:
            calls.append(method)
            raise gateway.Unavailable("model_unavailable")

        monkeypatch.setattr(gateway, "post", unavailable)
        assert submit(16, "列出数据集")["fallback"] == "model_unavailable"
        assert calls == ["countTokens"] and snapshot() == second
        monkeypatch.setattr(gateway, "post", with_answers(fake))
        steps.append({"tool": "create_dataset", "finish": True})
        blocked = submit(17, "帮我创建数据集")
        assert blocked["fallback"] == "invalid_tool"
        assert not blocked["answer"]["evidence"]["action_id"]
        steps.append({"tool": "search_datasets", "purpose": "test", "finish": False})
        filtered = submit(18, "列出测试数据集")
        assert [item["id"] for item in filtered["answer"]["evidence"]["resources"]] == [
            env["test_ver_id"]
        ]
        steps.append(
            {
                "tool": "search_capabilities",
                "feature_id": "evaluations.create",
                "finish": True,
            }
        )
        read_only = submit(19, "List failed evaluations, newest first")
        assert read_only["answer"]["evidence"]["operation"] is None
        assert read_only["answer"]["evidence"]["decision"] == "AMBIGUOUS"
        for n, facts in enumerate(
            (
                ["failure", "failure"],
                ["failure", "create_dataset"],
                ["failure", "search_capabilities"],
            ),
            20,
        ):
            steps.append({"tool": "inspect_attempt", "facts": facts, "finish": True})
            assert submit(n, "check failed evaluations")["fallback"] == (
                "invalid_tool" if n == 20 else "invalid_reply"
            )
        assert not steps

        # A long offline stretch requires two separately accounted batches in one run.
        before = snapshot()
        for n in range(23, 29):
            submit(n, "评估" * 540, False)
        steps.append({"tool": "search_datasets", "finish": True})
        resumed = submit(29, "列出数据集")
        assert not resumed["fallback"] and not steps
        assert snapshot()["version"] == before["version"] + 2
        with sessions() as db:
            ordinals = db.scalars(
                select(ModelCallRow.ordinal)
                .where(ModelCallRow.run_id == UUID(resumed["id"]))
                .order_by(ModelCallRow.ordinal)
            ).all()
            assert ordinals == [1, 2, 5, 6]
        steps.append(
            {
                "tool": "search_capabilities",
                "feature_id": "create_dataset",
                "finish": True,
            }
        )
        unknown = submit(30, "帮我建个数据集")
        assert unknown["fallback"] == "invalid_source"
        assert not unknown["answer"]["evidence"]["action_id"]


def test_unapproved_text_never_leaves(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> Payload:
        pytest.fail("Unexpected counting or generation request")

    monkeypatch.setattr(gateway, "post", fail)
    settings = replace(enabled(), review_text=lambda *_: None)
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=settings))
    ) as client:
        env = _setup_asr_eval_fixture(client)
        headers = login(client)
        base = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        cid = client.post(base, headers=headers).json()["id"]
        for version in range(1, 6):
            response = client.post(
                f"{base}/{cid}/messages",
                headers=headers,
                json={
                    "version": version,
                    "language": "en",
                    "allow_model": True,
                    "text": "How do I create a dataset? " + "x" * 3100,
                    "request_id": str(uuid4()),
                },
            )
            assert (
                response.is_success
                and not response.json()["answer"]["evidence"]["generated"]
            )


def test_bounded_planner_response() -> None:
    from pydantic import ValidationError

    from apps.api.services.navigator.agent import Step

    for extra in (
        {"each": 1},
        {"additional": ["x", "y", "z"]},
        {"position": 0},
        {"focus": "secret"},
        {"purpose": "arbitrary"},
        {"raw": "text"},
    ):
        with pytest.raises(ValidationError):
            Step.model_validate({"tool": "inspect_attempt", **extra})
    assert (
        Step(tool="search_datasets", feature_id="ignored", positions=[3]).identity()
        == Step(tool="search_datasets").identity()
    )


def test_planner_fits_system_budget() -> None:
    from apps.api.services.navigator.agent import PLAN_INSTRUCTION

    assert len(PLAN_INSTRUCTION.encode()) <= enabled().context.system


def test_partial_answers_and_exclusions(monkeypatch: pytest.MonkeyPatch) -> None:
    from navigator_agent_acceptance import CASES, exercise, grade, seed_world

    from apps.api.services.navigator.agent import Step, checked_purpose

    assert checked_purpose(Step(tool="search_datasets", exclude="test")) == "train"
    assert checked_purpose(Step(tool="search_datasets")) is None
    with pytest.raises(gateway.Unavailable):
        checked_purpose(Step(tool="search_datasets", purpose="train", exclude="train"))

    # Synthetic proposals cover the observed tool sequences. No provider response is replayed.
    plans: list[Payload] = [
        {
            "tool": "get_evaluation_context",
            "target": "previous",
            "facts": ["inputs"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "target": "page",
            "facts": ["failure", "inputs"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "target": "all",
            "facts": ["failure"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "target": "list",
            "positions": [3],
            "facts": ["failure"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "target": "previous",
            "facts": ["failure"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "target": "unresolved",
            "facts": ["failure"],
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "facts": ["failure"],
            "positions": [2],
            "list_reference": "第二个",
            "position_quote": "第二个",
            "finish": True,
        },
        {
            "tool": "inspect_attempt",
            "facts": ["failure"],
            "positions": [2],
            "list_reference": "刚才列表",
            "position_quote": "第二个",
            "finish": True,
        },
        {
            "tool": "compare_runs",
            "facts": ["comparison", "metrics"],
            "positions": [1, 2],
            "finish": True,
        },
        {"tool": "search_datasets", "exclude": "train", "finish": True},
        {"tool": "search_datasets", "purpose": "test", "finish": True},
        {
            "tool": "compare_runs",
            "facts": ["comparison", "model_name"],
            "positions": [1, 2],
            "finish": True,
        },
    ]

    def fake(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 600}
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 600, "totalTokenCount": 635},
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": json.dumps(fixture_plan(plans.pop(0)))}]
                    }
                }
            ],
        }

    monkeypatch.setattr(gateway, "post", with_answers(fake))
    with TestClient(
        create_app(
            replace(
                AppSettings.from_env(),
                navigator=replace(enabled(), review_text=approve_fixture),
            )
        )
    ) as client:
        world = seed_world(client)
        headers = login(client)
        for number in (
            "21",
            "41",
            "43",
            "18",
            "46",
            "46",
            "16",
            "17",
            "19",
            "28",
            "28",
            "45",
        ):
            spec = CASES[number]
            run, _ = exercise(client, headers, world, spec)
            assert run.answer and run.answer.evidence.generated and not run.fallback
            assert grade(spec, world, run.answer.text, run.answer.evidence)
            if number == "16":
                assert run.answer.evidence.pending == "attempt"
                from apps.api.db.models.navigator import RunRow

                with get_session_factory(TEST_DATABASE_URL)() as db:
                    cid = db.scalar(
                        select(RunRow.conversation_id).where(RunRow.id == run.id)
                    )
                choice = client.post(
                    world.nav + "/" + str(cid) + "/messages",
                    headers=headers,
                    json=dict(
                        request_id=str(uuid4()),
                        version=3,
                        language="zh-CN",
                        text="选择",
                        choice=str(run.answer.id),
                        position=2,
                        allow_model=True,
                    ),
                )
                assert (
                    choice.is_success
                    and "缺少 12 条预测" in choice.json()["answer"]["text"]
                )
            if number == "19":
                from apps.api.services.navigator.agent import partial_answer
                from apps.api.services.navigator.tools import Result
                from apps.api.schemas.navigator import Evidence

                partial = partial_answer(
                    [Result(run.answer.text, run.answer.evidence, "compare_runs")],
                    Result("请选择", Evidence(), "resolve_reference"),
                )
                assert (
                    partial.evidence.decision == "AMBIGUOUS"
                    and "选择" in partial.text
                    and "WER +3" in partial.text
                )
        assert not plans
        # An explicit previous run must survive a switch to a version page.
        # An absent/stale source must never be replaced with that current page.
        for source in ("previous", "page", "unresolved", "list"):
            plans.append(
                {
                    "tool": "get_dataset_version",
                    "target": source,
                    "facts": ["dataset_version"],
                    "finish": True,
                }
            )
            scenario = replace(
                CASES["21"], page="version", query="Which dataset version?"
            )
            run, _ = exercise(client, headers, world, scenario)
            assert run.answer and run.answer.evidence.generated and not run.fallback
            ev = run.answer.evidence
            if source == "previous":
                assert [r.task_id for r in ev.evaluations] == [world.tasks["missing"]]
            elif source == "page":
                assert not ev.evaluations and [r.id for r in ev.resources] == [
                    world.test
                ]
            else:
                assert (
                    ev.decision == "AMBIGUOUS"
                    and not ev.evaluations
                    and not ev.resources
                )
    assert not plans


def test_online_skips_shortcuts_even_on_an_evaluation_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.api.services.navigator import chat, memory, planner, resources
    from apps.api.schemas.navigator import Run
    from apps.api.db.models.navigator import ActionRow

    query = "帮我创建一个标注项目"
    asked = []

    def provider(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 500}
        context = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
        assert context["page"] == "evaluations"
        assert (
            "projects.create" in context["features"]
            and "create_project" not in context["contracts"]
        )
        asked.append(context["question"])
        selection = {
            "tool": "search_capabilities",
            "creation": {"feature_id": "projects.create", "request_quote": query},
            "finish": True,
        }
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 500, "totalTokenCount": 530},
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(fixture_plan(selection))}]}}
            ],
        }

    settings = replace(enabled(), review_text=approve_fixture, writes_enabled=True)
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=settings))
    ) as client:
        env = _setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members/" + env["alice_id"] + "/modules",
            headers=env["admin_h"],
            json={"modules": ["projects", "evaluations", "datasets"]},
        ).is_success
        headers = login(client)
        url = base + "/navigator/conversations"
        cid = client.post(url, headers=headers).json()["id"]
        monkeypatch.setattr(gateway, "post", with_answers(provider))
        for module, attr in [
            (chat, "offline"),
            (planner, "local_route"),
            (chat, "respond"),
            (memory, "search_features"),
            (resources, "parse_search"),
        ]:
            assert not hasattr(module, attr)
        answer = client.post(
            url + "/" + cid + "/messages",
            headers=headers,
            json={
                "text": query,
                "language": "zh-CN",
                "page": {"page": "evaluations"},
                "version": 1,
                "request_id": str(uuid4()),
                "allow_model": True,
            },
        )
        run = Run.model_validate(answer.json())
        assert asked == [query] and not run.fallback and run.answer
        assert run.answer.evidence.operation == "create_project"
        assert run.answer.evidence.decision == "MISSING_INPUT"
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert db.scalar(select(ActionRow)) is None
            assert db.scalars(
                select(ToolCallRow.name).where(ToolCallRow.run_id == run.id)
            ).all() == ["search_capabilities"]


def test_ordered_pair_and_version_page_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from navigator_agent_acceptance import CASES, exercise, seed_world
    from apps.api.db.models.navigator import ActionRow
    from sqlalchemy import func

    proposals: list[Payload] = [
        {
            "tool": "compare_runs",
            "target": "list",
            "positions": [2, 1],
            "facts": ["comparison"],
            "finish": True,
        },
        {
            "tool": "search_capabilities",
            "creation": {
                "feature_id": "evaluations.create",
                "request_quote": "not in this question",
            },
            "facts": [],
            "finish": True,
        },
        {
            "tool": "search_capabilities",
            "creation": {
                "feature_id": "evaluations.create",
                "request_quote": CASES["34"].query,
            },
            "facts": [],
            "finish": True,
        },
    ]

    def provider(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 600}
        schema = body["generationConfig"]["responseJsonSchema"]
        plan = proposals.pop(0)
        props = next(
            b["properties"]
            for b in schema["properties"]["call"]["anyOf"]
            if "tool" in b["properties"] and plan["tool"] in b["properties"]["tool"]["enum"]
            and ("creation" not in plan or "creation" in b["properties"])
        )
        if plan["tool"] == "compare_runs":
            assert "positions" in props and "second_position" not in props
        else:
            assert "positions" not in props
            creation = props["creation"]["properties"]
            assert (
                creation["feature_id"]
                == creation["following"]["items"]
                == {"$ref": "#/$defs/operation"}
            )
            assert "evaluations.create" in schema["$defs"]["operation"]["enum"]
            assert "create_evaluation_run" not in props["tool"]["enum"]
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 600, "totalTokenCount": 630},
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(fixture_plan(plan))}]}}
            ],
        }

    monkeypatch.setattr(gateway, "post", with_answers(provider))
    settings = replace(enabled(), review_text=approve_fixture, writes_enabled=True)
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=settings))
    ) as client:
        world = seed_world(client)
        headers = login(client)
        reverse = replace(CASES["19"], query="按第二个、第一个的顺序对比 WER")
        run, _ = exercise(client, headers, world, reverse)
        assert run.answer and not run.fallback and "WER -3" in run.answer.text
        assert [r.task_id for r in run.answer.evidence.evaluations] == [
            world.tasks["other"],
            world.tasks["good"],
        ]
        for valid in (False, True):
            run, _ = exercise(client, headers, world, CASES["34"])
            assert run.answer and not run.fallback and run.answer.evidence.generated
            evidence = run.answer.evidence
            assert evidence.operation == ("create_evaluation_run" if valid else None)
            assert evidence.decision == ("MISSING_INPUT" if valid else "AMBIGUOUS")
            assert evidence.action_id is None
    assert not proposals
    with get_session_factory(TEST_DATABASE_URL)() as db:
        assert not db.scalar(select(func.count()).select_from(ActionRow))
