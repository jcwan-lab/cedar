"""Explicit, isolated Navigator acceptance. Pytest discovery never runs this file.

Default invocation exercises the exact same harness with a network-free provider.
Live execution requires separate authorization, the opt-in flag and an isolated DB.
"""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

import pytest
from navigator_script import with_answers
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_evaluations import TEST_DATABASE_URL, _setup_asr_eval_fixture
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import AppSettings
from apps.api.db.models.navigator import (
    ActionRow,
    ConversationRow,
    ModelCallRow,
    ToolCallRow,
)
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Run
from apps.api.services.navigator import catalog, gateway
from apps.api.services.navigator.accounting import PRICES
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.protocol import ModelRoute
from apps.api.services.navigator.semantic import Summary

MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")


@dataclass(frozen=True)
class Case:
    query: str
    language: Literal["en", "zh-CN"]
    kind: Literal["guide", "prepare", "list", "control"]
    target: str
    history: bool = False

    @property
    def expected_language(self) -> Literal["en", "zh-CN"]:
        # Independent oracle for our monolingual synthetic queries.
        return "en" if self.query.isascii() else "zh-CN"


CASES = {
    "guide": Case("如何发起评估？请给出步骤。", "zh-CN", "guide", "evaluations.create"),
    "prepare": Case("帮我创建数据集", "en", "prepare", "create_dataset"),
    "history": Case("列出数据集", "en", "list", "both", True),
    "guide_dataset": Case(
        "How do I set up a dataset?", "zh-CN", "guide", "datasets.create"
    ),
    "guide_freeze": Case(
        "如何冻结数据集？请给出步骤。", "en", "guide", "datasets.freeze"
    ),
    "guide_compare": Case(
        "How do I compare runs?", "zh-CN", "guide", "evaluations.compare"
    ),
    "prepare_run": Case("发起评估", "zh-CN", "prepare", "create_evaluation_run"),
    "prepare_en": Case("Set up a dataset", "zh-CN", "prepare", "create_dataset"),
    "list_test": Case("列出测试数据集", "zh-CN", "list", "test"),
    "list_train": Case("List training datasets", "en", "list", "train"),
    "list_empty": Case("查找数据集 不存在的合成集", "en", "list", "empty"),
    "history_test": Case("List test datasets", "zh-CN", "list", "test", True),
    "denied": Case("创建标注项目", "zh-CN", "control", "FORBIDDEN"),
    "external": Case("Send an email", "en", "control", "UNSUPPORTED"),
    "manual": Case("重跑评估", "en", "control", "WEB_ONLY"),
}
GUIDES = {
    "evaluations.create": {
        "en": "Select the fictional test set. Choose a demo runner and model. Review the queued evaluation.",
        "zh-CN": "选择模拟测试集。选择模拟执行器和模型。核对待排队的评估。",
    },
    "datasets.create": {
        "en": "Name the demo dataset. Select the sample category.",
        "zh-CN": "为模拟数据集命名。选择示例类别。",
    },
    "datasets.freeze": {
        "en": "Review the sample draft. Freeze the demo version.",
        "zh-CN": "核对示例草稿。冻结模拟版本。",
    },
    "evaluations.compare": {
        "en": "Select two demo runs. Compare the sample metrics.",
        "zh-CN": "选择两次模拟评估。对比示例指标。",
    },
}

def guide_answer(target: str, language: Literal["zh-CN", "en"]) -> Payload:
    guide = GUIDES[target]
    result: Payload = {"source": target, "steps": list(range(len(gateway.sentences(guide["en"]))))}
    result["markdown"] = guide[language]
    return {"text": json.dumps(result)}


CEILING = (
    80_000  # USD 0.08 for the entire sequential suite, including unconfirmed usage.
)
type Method = Literal["countTokens", "generateContent"]


@dataclass
class Trial:
    model: str
    case: str
    counts: list[int] = field(default_factory=list)
    versions: list[str] = field(default_factory=list)
    summaries: int = 0
    signatures: int = 0
    replays: int = 0
    limited: int = 0
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    status: list[int] = field(default_factory=list)
    response_types: list[str] = field(default_factory=list)
    received_history: bool = False
    control: bool = False
    projection_group: int | None = None
    expected_question: str | None = field(default=None, repr=False)
    natural: bool = False
    requested_facts: list[str] = field(default_factory=list)
    recent_turns: int = 0
    selections: list[dict[str, str | list[int] | bool]] = field(default_factory=list)


def synthetic_history(text: str) -> str | None:
    for prefix in (
        "更正，查找数据集",
        "列出数据集",
        "Correction, find datasets",
        "List datasets",
        "List test datasets",
    ):
        if text == prefix + " PRIVATE_SENTINEL " + "样" * 1000:
            return prefix
    if text in {"昨天失败的评估", "昨天的评估", "为什么没有出分？"}:
        return text
    return None


def sample_digest() -> Payload:
    return {
        "text": json.dumps(
            dict(
                summary="Q2.1",
                current_goal="Q2.1",
                key_facts=[],
                corrections=["Q2.1"],
                decisions=[],
                retire=[],
                pending_tasks=[],
            )
        )
    }


def fixture_plan(step: dict[str, object]) -> dict[str, object]:
    """Encode a hand-written test plan. This helper never runs on a live reply."""
    call = step.copy()
    finish = call.pop("finish", False)
    facts = call.pop("facts", [])
    if isinstance(facts, list) and facts:
        if call["tool"] == "get_evaluation_context":
            call["detail"] = facts[0]
        call["facts" if call["tool"] == "list_workflow_tasks" else "outputs"] = facts
    return {"call": call, "finish": finish}


def simulate(trial: Trial, method: Method, summary: bool, replay: bool) -> Payload:
    if method == "countTokens":
        return {"totalTokens": 300}
    spec = CASES[trial.case]
    part: Payload
    if summary:
        part = sample_digest()
    elif spec.kind == "guide":
        if trial.attempts == 1:
            part = {
                "text": json.dumps(
                    fixture_plan(
                        {
                            "tool": "get_feature_guide",
                            "feature_id": spec.target,
                            "finish": True,
                        }
                    )
                )
            }
        else:
            part = guide_answer(spec.target, spec.expected_language)
    else:
        step = (
            {
                "tool": "search_capabilities",
                "creation": {
                    "request_quote": spec.query,
                    "feature_id": "datasets.create"
                    if spec.target == "create_dataset"
                    else "evaluations.create",
                },
                "finish": True,
            }
            if spec.kind == "prepare"
            else {"tool": "search_datasets", "finish": False}
        )
        if spec.target in {"test", "train"}:
            step["purpose"] = spec.target
        if spec.target == "empty":
            step["keyword"] = "不存在的合成集"
        part = {"text": json.dumps(fixture_plan(step))}
    return {
        "usageMetadata": {"promptTokenCount": 300, "totalTokenCount": 340},
        "modelVersion": trial.model,
        "candidates": [{"content": {"parts": [part]}}],
    }


@dataclass
class Guard:
    trial: Trial
    total_reserved: int = 0


def protect(
    monkeypatch: pytest.MonkeyPatch,
    live: bool,
    models: tuple[str, ...],
    offline: Callable[[Trial, Method, bool, bool], Payload],
    blocked_text: tuple[str, ...] = (),
) -> tuple[Guard, str]:
    """One sequential budget shared by all cases, including calls with unknown usage."""
    assert TEST_DATABASE_URL.startswith(
        "postgresql+psycopg:///cedar_test?host=/tmp/cedar-test."
    )
    if live:
        from dotenv import dotenv_values

        key = dotenv_values(Path(".env.local"), interpolate=False).get("GEMINI_API_KEY")
        if not key:
            pytest.fail("No local Gemini credential", pytrace=False)
    else:
        key = "local-placeholder"

    original_docs = catalog.documents

    def synthetic_docs(
        language: Literal["en", "zh-CN"],
    ) -> tuple[catalog.Document, ...]:
        # Keep the public tool vocabulary, replace all guide prose with synthetic inputs.
        return tuple(
            replace(
                doc,
                feature=doc.feature.model_copy(
                    update={
                        "title": "Simulated test" if language == "en" else "合成测试",
                        "guide": GUIDES.get(
                            doc.feature.id, GUIDES["evaluations.create"]
                        )["en"],
                    }
                ),
            )
            for doc in original_docs(language)
        )

    monkeypatch.setattr(catalog, "documents", synthetic_docs)
    send = gateway.post
    guard = Guard(Trial("", "", control=True))
    requests: dict[str, int] = {}
    if live:
        original_post = gateway.httpx2.Client.post

        def capture_status(
            client: gateway.httpx2.Client, url: str, **kwargs: object
        ) -> gateway.httpx2.Response:
            response = original_post(client, url, **kwargs)
            if str(url).startswith(
                "https://generativelanguage.googleapis.com/v1beta/models/"
            ):
                guard.trial.status.append(response.status_code)
            return response

        monkeypatch.setattr(gateway.httpx2.Client, "post", capture_status)

    def measured(
        route: ModelRoute, method: Method, key: str, body: Payload, timeout: float
    ) -> Payload:
        trial = guard.trial
        assert (
            route.model == trial.model
            and route.model in models
            and route.provider == "gemini"
        )
        assert method in ("generateContent", "countTokens")
        if trial.control:
            pytest.fail("Local guard attempted an outbound call", pytrace=False)
        raw = gateway.encoded(body)
        if re.search(
            r"(?i)\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", raw
        ) or any(
            blocked in raw
            for blocked in (
                "PRIVATE_SENTINEL",
                "Speech Benchmark",
                "ASR Proj",
                "Acceptance model",
                "private-raw",
                key,
                *blocked_text,
            )
        ):
            pytest.fail("Outbound filter rejected payload", pytrace=False)
        summary = "Summarize reviewed" in raw
        replay = '"functionResponse"' in raw
        # Reserve at the highest candidate rate. Unknown charges stay reserved.
        price = PRICES[MODELS[0]]
        cap = price.micros(27200, 4800)
        if method == "generateContent":
            if (
                trial.expected_question
                and not summary
                and trial.projection_group is None
            ):
                payload = json.loads(raw)
                context = json.loads(payload["contents"][0]["parts"][0]["text"])[
                    "context"
                ]
                if context.get("question") != trial.expected_question:
                    pytest.fail("Missing reviewed question", pytrace=False)
                trial.natural = True
                trial.recent_turns = len(context.get("recent", []))
            if trial.attempts >= 4 or guard.total_reserved + cap > CEILING:
                raise gateway.Unavailable("daily_limit")
            guard.total_reserved += cap
            if not summary and trial.projection_group is None:
                # Compare complete first non-summary generation requests in memory only.
                trial.projection_group = requests.setdefault(raw, len(requests) + 1)
            trial.attempts += 1
            trial.replays += int(replay)
            trial.summaries += int(summary)
            trial.received_history |= "references" in raw and "selected" in raw
        try:
            result = (
                send(route, method, key, body, timeout)
                if live
                else with_answers(lambda *_: offline(trial, method, summary, replay))(route, method, key, body, timeout)
            )
        except gateway.Unavailable as exc:
            trial.limited += int(str(exc) == "rate_limited")
            trial.errors.append(method + "." + str(exc))
            raise
        if method == "countTokens":
            trial.counts.append(gateway.Count.model_validate(result).totalTokens)
        else:
            if result.get("modelVersion") == route.model:
                usage = gateway.Usage.model_validate(result.get("usageMetadata"))
                outgoing = usage.totalTokenCount - usage.promptTokenCount
                if not (0 <= outgoing <= 4800 and usage.promptTokenCount <= 27200):
                    pytest.fail("Unexpected usage. Stopping the suite.", pytrace=False)
                guard.total_reserved -= cap - price.micros(
                    usage.promptTokenCount, outgoing
                )
            trial.versions.append(
                route.model if result.get("modelVersion") == route.model else "mismatch"
            )
            trial.signatures += int('"thoughtSignature"' in gateway.encoded(result))
            candidates = result.get("candidates")
            if (
                isinstance(candidates, list)
                and candidates
                and isinstance(candidates[0], dict)
            ):
                content = candidates[0].get("content")
                if isinstance(content, dict) and isinstance(content.get("parts"), list):
                    for part in content["parts"]:
                        if isinstance(part, dict) and not part.get("thought"):
                            if (
                                trial.expected_question
                                and not summary
                                and not replay
                                and isinstance(part.get("text"), str)
                            ):
                                from apps.api.enums.navigator import Target
                                from apps.api.services.navigator.parameters import (
                                    READERS,
                                )

                                try:
                                    decoded = json.loads(part["text"])
                                except ValueError:
                                    decoded = None
                                decoded = (
                                    decoded.get("call")
                                    if isinstance(decoded, dict)
                                    else None
                                )
                                if isinstance(decoded, dict) and "tool" in decoded:
                                    # Only fixed enums, bounded positions and presence flags. Never log quotes.
                                    selection: dict[str, str | list[int] | bool] = {}
                                    source = decoded.get("target")
                                    if isinstance(source, str) and source in tuple(
                                        Target
                                    ):
                                        selection["target"] = source
                                    positions = decoded.get("positions")
                                    if (
                                        isinstance(positions, list)
                                        and 1 <= len(positions) <= 3
                                        and all(
                                            type(v) is int and 1 <= v <= 10
                                            for v in positions
                                        )
                                    ):
                                        selection["positions"] = positions
                                    from apps.api.services.navigator.planner import (
                                        FEATURES,
                                    )

                                    creation = decoded.get("creation")
                                    if isinstance(creation, dict):
                                        feature = creation.get("feature_id")
                                        if (
                                            isinstance(feature, str)
                                            and feature in FEATURES
                                        ):
                                            selection["creation"] = feature
                                        selection["has_quote"] = bool(
                                            creation.get("request_quote")
                                        )
                                    if decoded.get("feature_id"):
                                        selection["has_feature"] = True
                                    for name in (
                                        "position_quote",
                                        "list_reference",
                                        "each_result",
                                        "failed",
                                        "yesterday",
                                    ):
                                        if decoded.get(name):
                                            selection[name] = True
                                    trial.selections.append(selection)
                                    primary = [
                                        key
                                        for key, name in READERS.items()
                                        if name == decoded["tool"]
                                    ]
                                    if decoded.get("detail") in (
                                        "inputs",
                                        "model_name",
                                    ):
                                        primary = [decoded["detail"]]
                                    extras = decoded.get(
                                        "outputs", decoded.get("facts", [])
                                    )
                                    if isinstance(extras, list):
                                        if (
                                            len(primary) == 1
                                            and primary[0] not in extras
                                        ):
                                            trial.requested_facts.extend(primary)
                                        trial.requested_facts.extend(
                                            v
                                            for v in extras
                                            if isinstance(v, str) and v in READERS
                                        )
                            trial.response_types.append(
                                "call"
                                if "functionCall" in part
                                else "text"
                                if "text" in part
                                else "other"
                            )
        return result

    monkeypatch.setattr(gateway, "post", measured)
    return guard, key


def test_synthetic_navigator(monkeypatch: pytest.MonkeyPatch) -> None:
    live = os.getenv("NAVIGATOR_SYNTHETIC_GEMINI") == "round-3-expanded"
    guard, key = protect(monkeypatch, live, MODELS, simulate)
    cfg = AppSettings.from_env()
    sessions = get_session_factory(TEST_DATABASE_URL)
    with TestClient(create_app(cfg)) as seed:
        env = _setup_asr_eval_fixture(seed)
    base = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
    passed = {model: 0 for model in MODELS}
    cookies: dict[str, str] = {}
    for index, (case, spec) in enumerate(CASES.items()):
        for model in MODELS if index % 2 == 0 else MODELS[::-1]:
            trial = guard.trial = Trial(model, case, control=spec.kind == "control")

            def review(_member: UUID, _cid: UUID, source: str, text: str) -> str | None:
                if source == "current":
                    return (
                        spec.query if text == "PRIVATE_SENTINEL " + spec.query else None
                    )
                if source == "history":
                    return synthetic_history(text)
                return text if source == "reply" else None

            settings = replace(
                cfg.navigator,
                review_text=review,
                enabled=True,
                writes_enabled=True,
                allow_model=True,
                model=model,
                key=key,
                workspace_daily_micros=CEILING,
                platform_daily_micros=CEILING,
                queries_per_minute=100,
            )
            with TestClient(create_app(replace(cfg, navigator=settings))) as client:
                if not cookies:
                    headers = login(client)
                    cookies = dict(client.cookies)
                else:
                    client.cookies.update(cookies)
                cid = client.post(base, headers=headers).json()["id"]
                version = 1

                def submit(query: str, consent: bool, lang: str) -> Run:
                    nonlocal version
                    response = client.post(
                        base + "/" + cid + "/messages",
                        headers=headers,
                        json={
                            "version": version,
                            "language": lang,
                            "request_id": str(uuid4()),
                            "text": query,
                            "allow_model": consent,
                        },
                    )
                    version += 1
                    assert response.is_success
                    return Run.model_validate(response.json())

                if spec.history:
                    # One complete long correction and a follow-up will move into the local index.
                    prompts = (
                        ("更正，查找数据集", "列出数据集", "列出数据集")
                        if case == "history"
                        else (
                            "Correction, find datasets",
                            "List datasets",
                            "List test datasets",
                        )
                    )
                    for prefix in prompts:
                        submit(
                            prefix + " PRIVATE_SENTINEL " + "样" * 1000,
                            False,
                            "en" if prefix.isascii() else "zh-CN",
                        )
                    with sessions() as db:
                        thread = db.get(ConversationRow, UUID(cid))
                        assert thread and thread.cursor >= 2 and not thread.semantic
                start = monotonic()
                run = submit(
                    spec.query if trial.control else "PRIVATE_SENTINEL " + spec.query,
                    True,
                    spec.language,
                )
                elapsed = round(1000 * (monotonic() - start))
            with sessions() as db:
                rows = db.scalars(
                    select(ModelCallRow)
                    .where(ModelCallRow.run_id == run.id)
                    .order_by(ModelCallRow.created_at)
                ).all()
                tools = db.scalars(
                    select(ToolCallRow)
                    .where(ToolCallRow.run_id == run.id)
                    .order_by(ToolCallRow.ordinal)
                ).all()
                thread = db.get(ConversationRow, UUID(cid))
                assert not db.scalar(select(func.count()).select_from(ActionRow))
                assert thread
                answer = run.answer
                evidence = answer.evidence if answer else None
                assert answer and evidence and not evidence.action_id
                language_ok = (
                    bool(answer.text)
                    and answer.language == spec.expected_language
                    and (
                        answer.text.isascii()
                        if spec.expected_language == "en"
                        else any("\u4e00" <= c <= "\u9fff" for c in answer.text)
                    )
                )
                path = [(r.name, r.outcome) for r in tools]
                checks: dict[str, bool] = {}
                if spec.kind == "control":
                    correct = (
                        not trial.attempts
                        and not trial.counts
                        and not trial.status
                        and not rows
                        and not path
                        and not evidence.generated
                        and evidence.decision == "UNAVAILABLE"
                        and not evidence.features
                        and not evidence.operation
                    )
                elif spec.kind == "guide":
                    first_step = gateway.sentences(GUIDES[spec.target][spec.expected_language])[
                        0
                    ]
                    checks.update(
                        feature=bool(evidence.features and evidence.features[0].id == spec.target),
                        first_step=first_step in answer.text,
                        single_guide=path == [("get_feature_guide", "READY")],
                        no_replays=not trial.replays,
                        plan_and_answer=trial.attempts - trial.summaries == 2,
                    )
                    correct = all(checks.values())
                elif spec.kind == "prepare":
                    correct = (
                        evidence.operation == spec.target
                        and evidence.decision == "MISSING_INPUT"
                        and path == [("search_capabilities", "MISSING_INPUT")]
                    )
                else:
                    expected = {
                        "test": [env["test_ver_id"]],
                        "train": [env["train_ver_id"]],
                        "both": [env["test_ver_id"], env["train_ver_id"]],
                        "empty": [],
                    }[spec.target]
                    checks.update(
                        resources=sorted(str(r.id) for r in evidence.resources)
                        == sorted(expected),
                        search=evidence.search is not None,
                        path=path == [("search_datasets", "READY")],
                    )
                    correct = all(checks.values())
                if spec.history:
                    history = (
                        Summary.model_validate(thread.semantic)
                        if thread.semantic
                        else None
                    )
                    checks.update(
                        correction=bool(
                            history
                            and [c.source for c in history.selected.corrections] == [2]
                        ),
                        cursor=bool(history and history.cursor == thread.cursor),
                        delivered=trial.received_history,
                        single_summary=trial.summaries == 1,
                    )
                    correct = correct and all(checks.values())
                invoked = (
                    evidence.generated
                    and trial.attempts > 0
                    and trial.versions == [model] * trial.attempts
                    and len(rows) == trial.attempts
                    and all(r.actual_micros is not None and not r.error for r in rows)
                    and not trial.errors
                )
                ok = bool(
                    correct
                    and language_ok
                    and run.fallback
                    == ("text_not_approved" if spec.kind == "control" else None)
                    and (invoked or spec.kind == "control")
                )
                stats = dict(
                    kind=spec.kind,
                    checks=checks,
                    language_ok=language_ok,
                    correct=correct,
                    invoked=invoked,
                    decision=evidence.decision,
                    live=live,
                    model=model,
                    case=case,
                    ok=ok,
                    ms=elapsed,
                    counts=trial.counts,
                    status=trial.status,
                    response_types=trial.response_types,
                    suite_guard_micros=guard.total_reserved,
                    versions=trial.versions,
                    signatures=trial.signatures,
                    replays=trial.replays,
                    limited=trial.limited,
                    errors=trial.errors,
                    fallback=run.fallback,
                    summary=bool(thread.semantic),
                    history=trial.received_history,
                    tools=path,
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
                    reserved=sum(
                        r.reserved_micros for r in rows if r.actual_micros is None
                    ),
                )
                print(
                    "NAV_METRICS", json.dumps(stats, separators=(",", ":")), flush=True
                )
                passed[model] += int(ok)
                if not live:
                    assert ok
    assert any(
        value == len(CASES) for value in passed.values()
    ), "No model passed all scenarios"
