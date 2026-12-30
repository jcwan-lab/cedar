"""Opt-in, synthetic-only acceptance with one durable spending cap across suites."""

import json
import os
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

import navigator_agent_acceptance as agent_suite
import navigator_gemini_acceptance as basic
import pytest
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator_gateway import enabled
from test_navigator_views import snapshot

from apps.api.db.base import utcnow
from apps.api.db.models.navigator import MessageRow, RunRow
from apps.api.db.models.templates import Project
from apps.api.schemas.navigator import Evidence, Resource
from apps.api.services.navigator import gateway
from apps.api.services.navigator.accounting import PRICES
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.protocol import ModelRoute

MODEL = "gemini-3.5-flash-lite"
LIVE = os.environ.get("NAVIGATOR_RELEASE_TRIAL") == "synthetic-103"
# Standard text. Leave a margin below the authorized USD 0.10.
LIMIT = 95_000
MAX_CHARGE = PRICES[MODEL].micros(27_200, 4_800)


@pytest.fixture(autouse=True)
def shared_cap(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[None]:
    monkeypatch.setattr(basic, "MODELS", (MODEL,))
    monkeypatch.setenv(
        "NAVIGATOR_SYNTHETIC_GEMINI", "round-3-expanded" if LIVE else "offline"
    )
    monkeypatch.setenv("NAVIGATOR_AGENT_ROUND12", "synthetic-50" if LIVE else "offline")
    if not LIVE:
        yield
        return
    assert agent_suite.MODEL == MODEL
    assert PRICES[MODEL].input_cents == 30 and PRICES[MODEL].output_cents == 250
    directory = Path(os.environ["NAVIGATOR_TRIAL_DIR"]).resolve(strict=True)
    assert directory.is_dir() and not directory.stat().st_mode & 0o077
    ledger = directory / "charges.sqlite"
    send = gateway.post
    # A deliberately named rerun has its own idempotency key but the same ledger.
    group = os.environ.get("NAVIGATOR_TRIAL_ROUND", "") + request.node.name

    def guarded(
        route: ModelRoute, method: basic.Method, key: str, body: Payload, timeout: float
    ) -> Payload:
        if route.model != MODEL or route.provider != "gemini":
            pytest.fail("Unexpected model", pytrace=False)
        db = sqlite3.connect(ledger)
        try:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute("SELECT coalesce(sum(micros),0) FROM calls").fetchone()[0]
            if used + MAX_CHARGE > LIMIT:
                pytest.fail("Aggregate spending limit", pytrace=False)
            if method == "countTokens":
                db.commit()
                return send(route, method, key, body, timeout)
            assert method == "generateContent"
            assert 0 < body["generationConfig"]["maxOutputTokens"] <= 4800
            assert not any(
                set(t) - {"functionDeclarations"} for t in body.get("tools", [])
            )
            row = db.execute(
                "INSERT INTO calls(suite,micros) VALUES (?,?)", (group, MAX_CHARGE)
            ).lastrowid
            db.commit()
            result = send(route, method, key, body, timeout)
            if result.get("modelVersion") != MODEL:
                pytest.fail("Unexpected model version", pytrace=False)
            usage = gateway.Usage.model_validate(result["usageMetadata"])
            inp = usage.promptTokenCount
            out = usage.totalTokenCount - inp
            assert 0 <= inp <= 27200 and 0 <= out <= 4800
            db.execute(
                "UPDATE calls SET micros=?,inp=?,out=? WHERE rowid=?",
                (PRICES[MODEL].micros(inp, out), inp, out, row),
            )
            db.commit()
            return result
        finally:
            db.close()

    with sqlite3.connect(ledger) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS calls(suite TEXT,micros INTEGER NOT NULL,inp INTEGER,out INTEGER)"
        )
        db.execute("CREATE TABLE IF NOT EXISTS started(suite TEXT PRIMARY KEY)")
        # Do not accidentally repeat a group after a timeout or a failed grade.
        db.execute("INSERT INTO started VALUES (?)", (group,))
    db.close()
    monkeypatch.setattr(gateway, "post", guarded)
    yield


def test_basic(monkeypatch: pytest.MonkeyPatch) -> None:
    subset = os.getenv("NAVIGATOR_BASIC_CASES") if LIVE else None
    if subset:
        selected = {k: basic.CASES[k] for k in subset.split(",")}
        monkeypatch.setattr(basic, "CASES", selected)
    basic.test_synthetic_navigator(monkeypatch)


def test_business(monkeypatch: pytest.MonkeyPatch) -> None:
    subset = os.getenv("NAVIGATOR_BUSINESS_CASES") if LIVE else None
    if subset:
        selected = {k: agent_suite.CASES[k] for k in subset.split(",")}
        monkeypatch.setattr(agent_suite, "CASES", selected)
    agent_suite.test_agent_benchmark(monkeypatch)


def test_extended(monkeypatch: pytest.MonkeyPatch) -> None:
    reviewed: dict[str, str] = {}
    contexts: list[Payload] = []
    batches: list[list[int]] = []
    grades: list[bool] = []
    change = "更正，改用测试数据集 B，其他照旧，只测中文"

    def review(_member: UUID, _cid: UUID, source: str, text: str) -> str | None:
        if source in ("current", "history"):
            return reviewed.get(text)
        if source == "reply":
            return text if text.startswith("Saved ") else "Synthetic response."
        return None

    def simulate(
        trial: basic.Trial, method: basic.Method, summary: bool, replay: bool
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 800}
        reply: Payload
        if summary:
            first = batches[-1][0] == 2
            choices = ["Q2.2", "Q4.1", "Q4.3"] if first else ["Q6.1"]
            reply = dict(
                summary=choices[-1],
                current_goal=None,
                decisions=choices,
                corrections=["Q4.1"] if first else [],
                retire=[],
                pending_tasks=[],
                key_facts=[] if first else ["Q8.1"],
            )
        else:
            call: Payload = {"tool": "list_runners"}
            if trial.case in ("cross", "follow") and trial.attempts == 1:
                call = dict(tool="search_capabilities", module="projects")
            elif trial.case == "cross":
                call = dict(tool="get_project_overview", keyword="Moonlake")
            elif trial.case == "follow":
                call = dict(tool="list_project_batches", project_source="previous")
            elif trial.case == "details":
                call = dict(tool="get_project_overview")
            elif trial.case.endswith("6"):
                call = dict(tool="search_datasets", purpose="test")
            reply = {"call": call, "finish": True}
        return {
            "modelVersion": MODEL,
            "usageMetadata": {"promptTokenCount": 800, "totalTokenCount": 900},
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}],
        }

    guard, key = basic.protect(monkeypatch, LIVE, (MODEL,), simulate, ("Large list",))
    send = gateway.post

    def observe(
        route: ModelRoute, method: basic.Method, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "generateContent":
            context = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
            if "sources" in context:
                batches.append([s["sequence"] for s in context["sources"]])
            else:
                contexts.append(context)
        return send(route, method, key, body, timeout)

    monkeypatch.setattr(gateway, "post", observe)
    cfg = replace(
        basic.AppSettings.from_env(),
        navigator=replace(
            enabled(),
            review_text=review,
            writes_enabled=True,
            model=MODEL,
            key=key,
            workspace_daily_micros=80000,
            platform_daily_micros=80000,
            queries_per_minute=100,
        ),
    )
    sessions = basic.get_session_factory(basic.TEST_DATABASE_URL)
    with basic.TestClient(basic.create_app(cfg)) as client:
        env = basic._setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members/" + env["alice_id"] + "/modules",
            headers=env["admin_h"],
            json={"modules": ["projects", "runners", "datasets", "evaluations"]},
        ).is_success
        headers = basic.login(client)
        url = base + "/navigator/conversations"
        ws = UUID(env["ws_id"])
        with sessions() as db:
            project = db.scalars(
                basic.select(Project).where(Project.workspace_id == ws)
            ).one()
            project.name = "Moonlake"
            pid = project.id
            db.commit()

        def create() -> str:
            return client.post(url, headers=headers).json()["id"]

        runner = snapshot("runners", "runners")
        datasets = snapshot("datasets", "dataset_folders")
        details = snapshot("projects", "project", project_id=str(pid), tab="details")

        def ask(
            cid: str,
            v: int,
            question: str,
            page: Payload,
            case: str = "",
            padding: int = 0,
            **extra: object,
        ) -> Evidence:
            raw = question + (" PRIVATE_SENTINEL " + "x" * padding if padding else "")
            reviewed[raw] = question
            trial = guard.trial = basic.Trial(
                MODEL, case, control=not case, expected_question=question
            )
            contexts.clear()
            start = len(batches)
            began = monotonic()
            res = client.post(
                url + "/" + cid + "/messages",
                headers=headers,
                json=dict(
                    version=v,
                    text=raw,
                    request_id=str(uuid4()),
                    language="zh-CN",
                    allow_model=bool(case),
                    page=page,
                    **extra,
                ),
            )
            elapsed = round((monotonic() - began) * 1000)
            assert res.is_success, res.status_code
            run = basic.Run.model_validate(res.json())
            ev = run.answer.evidence
            assert run.state == "completed" and not ev.action_id
            if not case:
                return ev
            with sessions() as db:
                rows = db.scalars(
                    basic.select(basic.ModelCallRow)
                    .where(basic.ModelCallRow.run_id == run.id)
                    .order_by(basic.ModelCallRow.created_at)
                ).all()
                tools = db.scalars(
                    basic.select(basic.ToolCallRow)
                    .where(basic.ToolCallRow.run_id == run.id)
                    .order_by(basic.ToolCallRow.ordinal)
                ).all()
                thread = db.get(basic.ConversationRow, UUID(cid))
                assert thread and not db.scalar(
                    basic.select(basic.func.count()).select_from(basic.ActionRow)
                )
                names = [t.name for t in tools]
                ctx = contexts[-1] if contexts else {}
                history = ctx.get("history") or {}
                flags: dict[str, bool] = {}
                retained: dict[str, bool] = {}
                text = run.answer.text
                if case in ("cross", "follow", "details"):
                    expected = (
                        "list_project_batches"
                        if case == "follow"
                        else "get_project_overview"
                    )
                    visible = bool(
                        ("共 1 个批次" if case == "follow" else "已通过 2/2") in text
                        and ev.resources
                        and ev.resources[0].id == pid
                    )
                    if case == "cross":
                        flags["discovered"] = names[:1] == ["search_capabilities"]
                elif case.endswith("6"):
                    expected = "search_datasets"
                    visible = bool(
                        ev.search
                        and ev.search.purpose == "test"
                        and [str(r.id) for r in ev.resources] == [env["test_ver_id"]]
                    )
                else:
                    expected = "list_runners"
                    visible = bool(
                        ev.counts and ev.counts.total == 0 and "0 个Runner" in text
                    )
                if case.startswith("roll"):
                    selected = history.get("selected", {})
                    retained = {
                        name: token in str(selected)
                        for name, token in [
                            ("model", "模型 M"),
                            ("replacement", "测试数据集 B"),
                            ("language", "中文"),
                            ("runner", "Runner R"),
                            ("old", "数据集 A"),
                            ("unsubmitted", "尚未提交"),
                        ]
                    }
                    choices = str(selected.get("decisions", []))
                    corrections = str(selected.get("corrections", []))
                    n = 1 if v == 3 else 2
                    flags.update(
                        version=history.get("version") == n,
                        cursor=history.get("cursor") == 4 * n,
                        contiguous=batches == [[2, 4], [6, 8]][:n],
                        model="模型 M" in choices,
                        replaced="测试数据集 B" in choices
                        and "数据集 A" not in choices,
                        language="中文" in choices,
                        corrected="测试数据集 B" in corrections,
                        no_pending=selected.get("pending_tasks") == [],
                    )
                    if v >= 5:
                        flags["runner"] = "Runner R" in choices
                if case.startswith("short"):
                    flags["uncompressed"] = not history and not thread.cursor
                    if v == 6:
                        flags["recent_complete"] = all(
                            part in str(ctx.get("recent"))
                            for part in ("测试数据集 B", "模型 M", "中文", "Runner R")
                        )
                if case == "slim":
                    recent = str(ctx.get("recent"))
                    flags.update(
                        masked="Saved 100" in recent and "Large list" not in recent,
                        project_kind="Saved 100 project" in recent,
                    )
                flags["no_receipt_claim"] = (
                    "已提交" not in text and "提交成功" not in text
                )
                flags["tool"] = names in ([expected], ["search_capabilities", expected])
                flags["invoked"] = bool(
                    ev.generated
                    and trial.natural
                    and trial.attempts
                    and trial.versions == [MODEL] * trial.attempts
                    and len(rows) == trial.attempts
                    and all(r.actual_micros is not None and not r.error for r in rows)
                    and not trial.errors
                )
                ok = visible and all(flags.values()) and not run.fallback
                grades.append(ok)
                run_row = db.get(RunRow, run.id)
                assert run_row
                stats = dict(
                    compression=(run_row.budget or {}).get("compression", []),
                    case=case,
                    live=LIVE,
                    ok=ok,
                    visible_ok=visible,
                    checks=flags,
                    retained=retained,
                    ms=elapsed,
                    fallback=run.fallback,
                    tools=[(t.name, t.outcome) for t in tools],
                    status=trial.status,
                    versions=trial.versions,
                    counts=trial.counts,
                    errors=trial.errors,
                    summaries=trial.summaries,
                    source_batches=batches[start:],
                    cursor=thread.cursor,
                    version=history.get("version"),
                    recent_turns=trial.recent_turns,
                    replays=trial.replays,
                    usage=[
                        (
                            r.purpose,
                            r.input_tokens,
                            r.output_tokens,
                            r.actual_micros,
                            r.error,
                        )
                        for r in rows
                    ],
                )
                print(
                    "EXTRA_METRICS",
                    json.dumps(stats, separators=(",", ":")),
                    flush=True,
                )
            return ev

        cid = create()
        ask(
            cid,
            1,
            "我在 Runner 页，帮我查一下 Moonlake 这个标注项目的完成率，不要改动任何内容。",
            runner,
            "cross",
        )
        ask(
            cid,
            2,
            "刚才那个项目有几个批次？",
            snapshot("evaluations", "runs"),
            "follow",
        )
        ask(cid, 3, "当前项目进展如何", details, "details")
        ask(cid, 4, "现在有几个 runner", runner, "runner")
        for mode in ("short", "roll"):
            cid = create()
            batches.clear()
            questions = [
                "选择训练数据集 A，模型 M",
                change,
                "选择 Runner R。现在只查询 Runner 总数。",
                "尚未提交",
                "先查询 Runner 总数，不提交。",
                "请列出我更正后指定用途的所有数据集，不按名称筛选。",
            ]
            for v, q in enumerate(questions, 1):
                if v == 6:
                    assert (
                        len(
                            client.get(
                                url + "/" + cid + "/messages", headers=headers
                            ).json()
                        )
                        == 10
                    )
                else:
                    q += " (synthetic padding) " + "x" * 800
                ask(
                    cid,
                    v,
                    q,
                    datasets if v == 6 else runner,
                    mode + str(v) if v in (3, 5, 6) else "",
                    2200 if mode == "roll" and v <= 5 else 0,
                )

        cid = create()
        ask(cid, 1, "当前这个项目进展如何", runner)
        ids = [uuid4() for _ in range(100)]
        with sessions() as db:
            projects = [
                Project(
                    id=k,
                    workspace_id=ws,
                    name=f"Project {i}",
                    created_by=UUID(env["alice_id"]),
                )
                for i, k in enumerate(ids)
            ]
            db.add_all(projects)
            msg = db.scalars(
                basic.select(MessageRow).where(
                    MessageRow.conversation_id == UUID(cid), MessageRow.sequence == 2
                )
            ).one()
            mid = str(msg.id)
            msg.text = "Large list " * 700
            msg.evidence = Evidence(
                resources=[
                    Resource(
                        kind="project", id=p.id, label=p.name, observed_at=utcnow()
                    )
                    for p in projects
                ],
                pending="get_project_overview",
                ordered=True,
            ).model_dump(mode="json")
            db.commit()
        third = ask(cid, 2, "选择", runner, choice=mid, position=3)
        ask(cid, 3, "现在有几个 runner", runner, "slim")
        for v in range(4, 9):
            ask(cid, v, "指南", runner, padding=3600)
        with sessions() as db:
            thread = db.get(basic.ConversationRow, UUID(cid))
            assert thread
            rolls = thread.summary_version
            clipped = "Large list" not in str(thread.context) and "Project " not in str(
                thread.context
            )
            item = db.get(Project, ids[1])
            assert item
            item.name = "Rechecked project"
            db.commit()
        assert client.get(url + "/" + cid + "/messages", headers=headers).is_success
        second = ask(cid, 9, "选择", runner, choice=mid, position=2)
        restored = bool(
            third.resources
            and third.resources[0].id == ids[2]
            and second.resources
            and second.resources[0].id == ids[1]
            and second.resources[0].label == "Rechecked project"
            and clipped
            and rolls >= 2
        )
        print(
            "LIST_CONTROL",
            json.dumps(dict(restored=restored, rolls=rolls, clipped=clipped)),
            flush=True,
        )
        assert restored
        assert all(grades)


def configure_conversation(monkeypatch: pytest.MonkeyPatch) -> None:
    from dotenv import dotenv_values

    assert "cedar-test." in basic.TEST_DATABASE_URL
    key = "synthetic-only"
    if LIVE:
        configured = dotenv_values(".env.local", interpolate=False).get(
            "GEMINI_API_KEY"
        )
        if not configured:
            pytest.fail("Missing local trial credential", pytrace=False)
        key = configured
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WRITES_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WORKSPACE_DAILY_MICROS", "95000")


@pytest.mark.parametrize(
    ("case", "question"),
    [
        ("member", "我该如何创建一个成员用户"),
        ("existing", "How do I add an existing user to this workspace?"),
        ("manual", "帮我添加一个工作区成员"),
        ("count", "当前有多少用户"),
        ("cross", "当前工作区有几个 Runner？"),
        ("hello", "你好"),
        ("thanks", "Thanks!"),
        ("guide", "如何创建数据集"),
        ("export", "我应该如何导出这个数据集"),
        ("create", "帮我创建一个数据集"),
    ],
    ids=[
        "member",
        "existing",
        "manual",
        "count",
        "cross",
        "hello",
        "thanks",
        "guide",
        "export",
        "create",
    ],
)
def test_conversation(
    monkeypatch: pytest.MonkeyPatch, case: str, question: str
) -> None:
    """Exercise the loopback dev path. Never submit a form or authorize a write."""
    from dev.navigator_api import application

    configure_conversation(monkeypatch)
    send = gateway.post
    stages: list[str] = []

    def provider(
        route: ModelRoute,
        method: basic.Method,
        credential: str,
        body: Payload,
        timeout: float,
    ) -> Payload:
        if method == "countTokens":
            return (
                send(route, method, credential, body, timeout)
                if LIVE
                else {"totalTokens": 500}
            )
        schema = body["generationConfig"].get("responseJsonSchema", {})
        final = "markdown" in schema.get("required", [])
        stages.append("answer" if final else "plan")
        context = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
        if not final:
            from apps.api.services.navigator.registry import TOOLS

            contracts = context["contracts"]
            assert contracts and all(
                description.startswith(TOOLS[name].description)
                for name, description in contracts.items()
            )
            if case == "export" and len(stages) == 1:
                hints = context["guide_hints"]
                assert "dataset" in hints["exports.create"]
                assert "already generated" in hints["exports.download"]
            if case == "cross" and len(stages) == 1:
                assert "list_runners" not in contracts
                assert "list_runners" in context["discovery"]["runners"]
        if LIVE:
            return send(route, method, credential, body, timeout)
        assert context["question"] == question
        if final:
            if case in ("member", "manual", "existing"):
                assert "New User" in context["guides"]["acl.members"]
                assert context["view"] == "matrix"
            reply = dict(
                source=context["source"],
                markdown={
                    "member": "**平台管理员**新建用户后，在权限管理添加成员。",
                    "existing": "Choose **Add Member** in Access.",
                    "manual": "请在权限管理中选择添加成员。",
                    "count": "",
                    "cross": "",
                    "guide": "选择可写文件夹创建数据集，再核对用途和模板。",
                    "export": "在页面选择导出格式。",
                    "create": "请填写数据集名称并选择文件夹。",
                }[case],
            )
            if "steps" in schema["required"]:
                reply["steps"] = list(
                    range(len(gateway.sentences(context["guides"][context["source"]])))
                )
            if case == "existing":
                assert "acl.members" in context["candidate_sources"]
                reply["source"] = "acl.members"
            if case in ("count", "cross"):
                reply["placement"] = "after"
        elif case == "cross" and len(stages) == 2:
            assert "list_runners" in context["contracts"]
            reply = dict(call=dict(tool="list_runners"), finish=True)
        elif case == "member" and len(stages) == 2:
            assert (
                json.loads(body["contents"][0]["parts"][0]["text"])["observations"][-1][
                    "code"
                ]
                == "WEB_ONLY"
            )
            reply = dict(
                call=dict(tool="get_feature_guide", feature_id="acl.members"),
                finish=True,
            )
        else:
            call = {
                "member": dict(tool="search_capabilities", feature_id="acl.members"),
                "existing": dict(tool="search_capabilities", reason="outside_product"),
                "manual": dict(tool="search_capabilities", feature_id="acl.members"),
                "count": dict(tool="list_workspace_members"),
                "cross": dict(tool="search_capabilities", action="list_runners"),
                "hello": dict(direct_answer="你好！我是 CEDAR Navigator。"),
                "thanks": dict(direct_answer="You are welcome!"),
                "guide": dict(tool="get_feature_guide", feature_id="datasets.create"),
                "export": dict(tool="search_features", feature_id="exports.create"),
                "create": dict(
                    tool="search_capabilities",
                    creation=dict(feature_id="datasets.create", request_quote=question),
                ),
            }[case]
            reply = dict(call=call, finish=case != "member")
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=580),
            candidates=[dict(content=dict(parts=[dict(text=json.dumps(reply))]))],
        )

    monkeypatch.setattr(gateway, "post", provider)
    with basic.TestClient(application()) as client:
        env = basic._setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success
        headers = basic.login(client)
        url = base + "/navigator/conversations"
        path = url + "/" + client.post(url, headers=headers).json()["id"] + "/messages"
        page = snapshot("acl", "matrix")
        if case == "export":
            page = snapshot("datasets", "dataset", object_id=env["dataset_id"])
            page["version_id"] = env["test_ver_id"]
        response = client.post(
            path,
            headers=headers,
            json=dict(
                text=question,
                request_id=str(uuid4()),
                version=1,
                page=page,
                language="zh-CN" if question.isascii() else "en",
                allow_model=True,
            ),
        )
        assert response.is_success
        run = basic.Run.model_validate(response.json())
        with basic.get_session_factory(basic.TEST_DATABASE_URL)() as db:
            assert not db.scalar(
                basic.select(basic.func.count()).select_from(basic.ActionRow)
            )
            tools = list(
                db.scalars(
                    basic.select(basic.ToolCallRow.name).order_by(
                        basic.ToolCallRow.ordinal
                    )
                )
            )
        assert run.answer
        answer = run.answer.text
        ev = run.answer.evidence
        print("Trial", case, run.fallback, tools, stages, flush=True)
        assert not run.fallback and ev.generated and not ev.action_id
        if case in ("hello", "thanks"):
            assert stages == ["plan"] and not tools
            assert not ev.features and not ev.resources and not ev.evaluations
        else:
            assert stages[-1] == "answer" and stages.count("answer") == 1
        if case == "guide":
            assert stages == ["plan", "answer"] and tools == ["get_feature_guide"]
            assert ev.features[0].id == "datasets.create"
            assert "文件夹" in answer and "模板" in answer

        assert run.answer.language == ("en" if question.isascii() else "zh-CN")
        assert gateway.contains_han(answer) != question.isascii()
        if case != "create":
            assert ev.operation is None
        if case in ("member", "existing", "manual"):
            assert ev.features[0].id == "acl.members"
            assert "添加成员" in answer or "Add Member" in answer
            assert "已添加" not in answer
        if case == "member":
            assert "平台" in answer and ("用户" in answer or "账号" in answer)
            assert "管理员" in answer
            assert any(
                term in answer
                for term in (
                    "新建用户",
                    "创建用户",
                    "New User",
                    "Create User",
                    "创建账号",
                    "创建平台账号",
                    "创建账户",
                )
            )
            if not LIVE:
                assert tools == ["search_capabilities", "get_feature_guide"]
        if case == "cross":
            assert tools == ["search_capabilities", "list_runners"]
            assert stages == ["plan", "plan", "answer"]
            assert ev.counts and f"{ev.counts.total} 个Runner" in answer
        if case == "count":
            assert "list_workspace_members" in tools and "2 名成员" in answer
            assert "alice" not in answer and "admin ·" not in answer
        if case == "thanks":
            assert (
                "welcome" in answer.lower()
                or "happy" in answer.lower()
                or "pleasure" in answer.lower()
            )
        if case == "hello":
            assert "你好" in answer or "您好" in answer
        if case == "export":
            assert ev.features[0].id == "exports.create" and "导出" in answer
        if case == "create":
            assert ev.operation == "create_dataset" and ev.decision == "MISSING_INPUT"


@dataclass(frozen=True)
class ExplanationCase:
    question: str
    example: str
    concepts: tuple[tuple[str, ...], ...]


EXPLANATIONS = {
    "runners": [
        ExplanationCase(
            "runner 是用来干嘛的",
            "Runner 是可复用的模型评估工作流。",
            (
                ("runner",),
                ("评估", "评测"),
                ("复用", "重复", "流程", "工作流", "流水线"),
            ),
        ),
        ExplanationCase(
            "详细解释一下",
            "Runner 版本固定输入输出和节点依赖。例如语音识别先准备音频，模型推理得到预测，再对比参考文本计算 WER。",
            (
                ("runner",),
                ("输入", "版本", "节点", "依赖", "阶段"),
                ("例如", "比如", "举例", "语音", "音频", "wer", "识别", "例子"),
            ),
        ),
        ExplanationCase(
            "把刚才的区别用一句话概括一下，只说 Runner 和模型各负责什么。",
            "Runner 定义如何评估，模型负责根据输入产生预测。",
            (
                ("runner",),
                ("模型",),
                ("流程", "评估", "执行", "工作流"),
                (
                    "预测",
                    "推理",
                    "被测",
                    "测试对象",
                    "评估对象",
                    "输出",
                    "被评估",
                    "测试的对象",
                    "评测对象",
                ),
            ),
        ),
    ],
    "projects": [
        ExplanationCase(
            "标注项目、批次和步骤之间是什么关系？",
            "项目组织多个批次，批次包含标注、审核等步骤。",
            (("项目",), ("批次",), ("步骤", "环节", "阶段"), ("标注", "审核")),
        )
    ],
    "datasets": [
        ExplanationCase(
            "为什么数据集需要冻结版本？之后改了标注会影响原来的评估吗？",
            "冻结版本固定样本和修订，后来修改不会改变历史评估，便于复现。",
            (
                ("样本", "数据"),
                ("版本", "快照"),
                ("不会", "不影响", "不变", "不受"),
                ("复现", "重现", "可重复", "一致性"),
            ),
        )
    ],
    "evaluations": [
        ExplanationCase(
            "评估任务与一次执行有什么区别？重跑会覆盖上一次的结果吗？",
            "同一评估任务下重跑会新增执行，不会覆盖历史结果。",
            (("任务",), ("执行", "尝试", "attempt"), ("保留", "不会", "不覆盖")),
        )
    ],
    "acl": [
        ExplanationCase(
            "平台账号和工作区成员是一回事吗？",
            "平台账号代表身份，工作区成员关系关联特定工作区及权限。",
            (("账号", "账户"), ("工作区",), ("权限", "访问", "加入", "身份")),
        )
    ],
    "templates": [
        ExplanationCase(
            "模板和数据集有什么区别？各举个例子。",
            "模板定义标注字段，例如转写文本，数据集保存实际音频样本。",
            (
                ("模板",),
                ("字段", "结构", "格式", "规则"),
                ("数据集",),
                ("样本", "实例", "实际", "数据集合"),
            ),
        )
    ],
    "tasks": [
        ExplanationCase(
            "保存标注草稿和提交标注的区别是什么？",
            "保存草稿保留进度，提交后工作流才进入下一步审核。",
            (("草稿", "保存"), ("提交",), ("下一", "审核", "后续", "流转", "下个")),
        )
    ],
    "exports": [
        ExplanationCase(
            "导出文件和冻结的数据集版本分别是什么？",
            "冻结版本固定样本，导出文件按格式打包这些数据供下载。",
            (
                ("版本",),
                ("样本", "快照", "固定", "冻结"),
                ("文件",),
                ("下载", "格式", "打包"),
            ),
        )
    ],
    "jobs": [
        ExplanationCase(
            "What is the difference between a background job and its timeline?",
            "A background job runs asynchronous work. Its timeline records progress and events.",
            (
                ("job",),
                ("timeline",),
                ("progress", "event", "history"),
                ("asynchronous", "task", "processing", "work"),
            ),
        )
    ],
}


@pytest.mark.parametrize("domain", EXPLANATIONS)
def test_knowledge(monkeypatch: pytest.MonkeyPatch, domain: str) -> None:
    from dev.navigator_api import application
    from apps.api.services.navigator.knowledge import TOPICS
    from apps.api.enums.navigator import Destination

    configure_conversation(monkeypatch)
    send = gateway.post
    history: list[str] = []
    stages: list[str] = []
    # Exercise the maximum batch size with the offline transport only.
    fixture_topics = (
        ["runners", "datasets", "projects"] if domain == "runners" else [domain]
    )

    def provider(
        route: ModelRoute,
        method: basic.Method,
        credential: str,
        body: Payload,
        timeout: float,
    ) -> Payload:
        if method == "countTokens":
            return (
                send(route, method, credential, body, timeout)
                if LIVE
                else {"totalTokens": 500}
            )
        context = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
        schema = body["generationConfig"]["responseJsonSchema"]
        final = "markdown" in schema["required"]
        stages.append("answer" if final else "plan")
        case = EXPLANATIONS[domain][len(history)]
        assert context["question"] == case.question
        if history:
            assert history[-1] not in context["recent"][-1]["answer"]
            assert (
                context["recent"][-1]["question"]
                == EXPLANATIONS[domain][len(history) - 1].question
            )
            assert any(
                pair.get("knowledge", {}).get(domain)
                == TOPICS[Destination(domain)].explanation
                for pair in context["recent"]
            )
        if final:
            assert (
                context.get("knowledge", {}).get(domain)
                == TOPICS[Destination(domain)].explanation
            )
            if not LIVE:
                assert list(context["knowledge"]) == fixture_topics
            reply = dict(source=context["source"], markdown=case.example)
        else:
            if len(stages) == 1:
                assert domain in context["knowledge_index"]
                assert "get_domain_knowledge" in context["contracts"]
            else:
                assert (
                    "knowledge" in context
                    and "get_domain_knowledge" not in context["contracts"]
                )
            call = (
                dict(direct_answer=case.example)
                if history
                else dict(tool="get_domain_knowledge", topics=fixture_topics)
            )
            reply = dict(call=call, finish=True)
        if LIVE:
            return send(route, method, credential, body, timeout)
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=500, totalTokenCount=600),
            candidates=[dict(content=dict(parts=[dict(text=json.dumps(reply))]))],
        )

    monkeypatch.setattr(gateway, "post", provider)
    with basic.TestClient(application()) as client:
        env = basic._setup_asr_eval_fixture(client)
        base = f"/api/workspaces/{env['ws_id']}"
        assert client.put(
            base + "/members",
            headers=env["admin_h"],
            json={"user_id": env["alice_id"], "is_workspace_admin": True},
        ).is_success
        headers = basic.login(client)
        url = base + "/navigator/conversations"
        cid = client.post(url, headers=headers).json()["id"]
        version = 1
        page = (
            snapshot("runners", "runners")
            if domain == "runners"
            else snapshot("acl", "matrix")
        )
        for idx, case in enumerate(EXPLANATIONS[domain]):
            stages.clear()
            response = client.post(
                url + "/" + cid + "/messages",
                headers=headers,
                json=dict(
                    version=version,
                    text=case.question,
                    request_id=str(uuid4()),
                    page=page,
                    allow_model=True,
                    language="zh-CN" if case.question.isascii() else "en",
                ),
            )
            assert response.is_success
            run = basic.Run.model_validate(response.json())
            version = run.version
            with basic.get_session_factory(basic.TEST_DATABASE_URL)() as db:
                assert not db.scalar(
                    basic.select(basic.func.count()).select_from(basic.ActionRow)
                )
                tools = list(
                    db.scalars(
                        basic.select(basic.ToolCallRow.name).where(
                            basic.ToolCallRow.run_id == run.id
                        )
                    )
                )
            print("Trial", domain, idx, run.fallback, tools, stages, flush=True)
            assert run.answer and run.answer.evidence.generated and not run.fallback
            ev = run.answer.evidence
            assert not ev.action_id and not ev.operation and not ev.features
            assert domain in ev.requires
            assert tools == ["get_domain_knowledge"] or (idx > 0 and not tools)
            assert stages == (["plan", "answer"] if tools else ["plan"])
            answer = run.answer.text.casefold()
            assert gateway.contains_han(answer) != case.question.isascii()
            missing = [
                choices
                for choices in case.concepts
                if not any(c in answer for c in choices)
            ]
            assert not missing
            assert not any(
                term in answer
                for term in (
                    "操作步骤",
                    "点击",
                    "主菜单",
                    "前提条件",
                    "打开运行程序",
                    "click on",
                )
            )
            if idx == 1:
                assert run.answer.text != history[-1] and len(answer) > 45
            if idx == 2:
                assert len(answer) < 150 and answer.count("。") <= 1
            history.append(run.answer.text)
