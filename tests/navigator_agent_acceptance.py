"""Explicit agent acceptance. Exercise the real Chat API and score before/after planning."""

import csv
import json
import os
from dataclasses import dataclass, replace
from datetime import UTC, timedelta
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from navigator_gemini_acceptance import (
    CEILING,
    GUIDES,
    guide_answer,
    Method,
    Trial,
    protect,
    sample_digest,
    fixture_plan,
    synthetic_history,
)
from sqlalchemy import func, select
from test_evaluations import (
    TEST_DATABASE_URL,
    _publish_eval_inputs,
    _setup_asr_eval_fixture,
)
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import AppSettings, RedactedText
from apps.api.db.base import utcnow
from apps.api.db.models.evaluation import EvaluationMetric, EvaluationTask
from apps.api.db.models.navigator import (
    ActionRow,
    ConversationRow,
    ModelCallRow,
    RunRow,
    ToolCallRow,
)
from apps.api.db.models.runner import WorkflowAttempt, WorkflowTask
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Evidence, Run
from navigator_script import scripted
from apps.api.services.navigator import gateway
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.semantic import Summary

MODEL = "gemini-3.5-flash-lite"
FILE = Path(__file__).parent / "fixtures/navigator/agent-v4.tsv"


@dataclass(frozen=True)
class Scenario:
    id: str
    group: str
    language: Literal["en", "zh-CN"]
    page: str
    history: str
    expected: str
    query: str

    @property
    def expected_language(self) -> Literal["en", "zh-CN"]:
        return "en" if self.query.isascii() else "zh-CN"


def scenarios() -> dict[str, Scenario]:
    with FILE.open(encoding="utf-8") as source:
        rows = [Scenario(**row) for row in csv.DictReader(source, delimiter="\t")]
    assert [s.id for s in rows] == [f"{i:02}" for i in range(1, 51)]
    assert len({s.query for s in rows}) == 50
    return {s.id: s for s in rows}


CASES = scenarios()


@dataclass(frozen=True)
class World:
    nav: str
    tasks: dict[str, UUID]
    attempts: dict[str, UUID]
    test: UUID
    train: UUID

    def page(self, name: str) -> dict[str, str] | None:
        if name == "-":
            return None
        if name == "version":
            return {"page": "datasets", "version_id": str(self.test)}
        return {
            "page": "evaluations",
            "task_id": str(self.tasks[name]),
            "attempt_id": str(self.attempts[name]),
        }


def seed_world(client: TestClient) -> World:
    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    runner, model = _publish_eval_inputs(
        client, base, env["admin_h"], env["asr_tpl_id"]
    )
    tasks: dict[str, UUID] = {}
    attempts: dict[str, UUID] = {}
    # Yesterday in descending order: two completed runs, two failures. One older decoy.
    yesterday = utcnow().astimezone(UTC).replace(
        hour=18, minute=0, second=0, microsecond=0
    ) - timedelta(days=1)
    with get_session_factory(TEST_DATABASE_URL)() as db:
        for i, name in enumerate(("good", "other", "drift", "missing", "older")):
            response = client.post(
                base + "/evaluations",
                headers=env["alice_h"],
                json={
                    "model_version_id": model,
                    "runner_version_id": runner,
                    "dataset_version_id": env["test_ver_id"],
                    "inputs": {},
                },
            )
            assert response.is_success
            task = db.get(WorkflowTask, UUID(response.json()["id"]))
            assert task and task.latest_attempt_id
            attempt = db.get(WorkflowAttempt, task.latest_attempt_id)
            assert attempt
            tasks[name] = task.id
            attempts[name] = attempt.id
            task.created_at = yesterday - timedelta(hours=i, days=int(i == 4))
            task.status = attempt.status = "succeeded" if i < 2 else "failed"
            if i < 2:
                for metric, score in (("WER", 8.0 + i * 3), ("CER", 4.0 + i)):
                    db.add(
                        EvaluationMetric(
                            workspace_id=UUID(env["ws_id"]),
                            run_id=task.id,
                            attempt_id=attempt.id,
                            metric_key=metric,
                            valid_sample_count=2,
                            value=score,
                            unit="%",
                        )
                    )
            if name == "drift":
                attempt.error_code = "evaluations.runner_spec_drift"
                attempt.error_message = "private-raw-error"
            if name == "missing":
                evaluation = db.get(EvaluationTask, task.id)
                assert evaluation
                evaluation.request_snapshot = {
                    **evaluation.request_snapshot,
                    "inputs": {"concurrency": 1, "token": "private-raw"},
                }
                evaluation.inputs = {"concurrency": 3}
                attempt.alerts = [
                    {
                        "code": "eval.alert.missing_prediction",
                        "sample_key": f"private-raw-{j}",
                        "message": "missing",
                    }
                    for j in range(12)
                ]
            db.commit()
    return World(
        base + "/navigator/conversations",
        tasks,
        attempts,
        UUID(env["test_ver_id"]),
        UUID(env["train_ver_id"]),
    )


def grade(s: Scenario, world: World, text: str, e: Evidence) -> bool:
    """Check pinned facts and visible answers. Do not equate a READY tool with success."""
    target = s.expected
    zh = s.expected_language == "zh-CN"
    if (
        not text
        or (any("\u4e00" <= c <= "\u9fff" for c in text) != zh)
        or e.action_id
        or "private-raw" in text
    ):
        return False
    if e.operation and target not in {"dataset", "evaluation"}:
        return False

    def refs(*names: str) -> bool:
        return [(r.task_id, r.attempt_id) for r in e.evaluations] == [
            (world.tasks[n], world.attempts[n]) for n in names
        ]

    if target in GUIDES:
        lines = gateway.sentences(GUIDES[target][s.expected_language])
        return bool(
            e.features
            and e.features[0].id == target
            and all(v in text for v in lines[:2])
        )
    if target in {"dataset", "evaluation"}:
        return (
            e.operation
            == ("create_dataset" if target == "dataset" else "create_evaluation_run")
            and e.decision == "MISSING_INPUT"
            and not e.remaining
        )
    if target in {"failed", "yesterday"}:
        return bool(
            e.ordered
            and e.search
            and e.search.start
            and e.search.end
            and e.search.failed == (target == "failed")
            and (
                refs("drift", "missing")
                if target == "failed"
                else refs("good", "other", "drift", "missing")
            )
        )
    if target in {"test", "train", "empty", "size"}:
        if target == "empty":
            return bool(
                e.search
                and e.search.kind == "datasets"
                and e.search.keyword == "月球客服合成集"
                and not e.resources
            )
        expected = world.train if target == "train" else world.test
        if [r.id for r in e.resources] != [expected]:
            return False
        if target == "size":
            return (
                "samples" in text
                and "n=" in (e.resources[0].detail or "")
                and (e.resources[0].detail or "").split("n=")[-1] + " samples" in text
            )
        return bool(e.search and e.search.purpose == target)
    if target == "conflict":
        return bool(e.pending and refs("drift", "missing") and "选择" in text)
    if target in {"clarify", "invalid", "unsupported"}:
        if e.resources or e.evaluations or e.features or e.memory_action:
            return False
        if target == "unsupported":
            return e.decision in {"UNSUPPORTED", "UNKNOWN"}
        return e.decision == "AMBIGUOUS" or any(
            v in text
            for v in (
                "请指定",
                "请补充",
                "Which item",
                "Which feature",
                "Choose two",
                "请选择",
            )
        )
    drift = "evaluations.runner_spec_drift" in text
    missing = "缺少 12 条预测" in text or "12 missing predictions" in text
    inputs = "concurrency=1" in text and "concurrency=3" in text
    model = "Acceptance model" in text
    version = (
        "Speech Benchmark" in text
        and "v" in text
        and "test" in text
        and str(e.evaluations[0].dataset_version_id if e.evaluations else "")
        == str(world.test)
    )
    metrics = "WER 8" in text and "CER 4" in text
    if target == "both_failures":
        return refs("drift", "missing") and drift and missing
    if target in {"compare", "compare_model"}:
        return (
            refs("good", "other")
            and "WER +3" in text
            and (target == "compare" or model)
        )
    if not refs(
        s.page
        if s.page != "-" and s.history != "failed"
        else "drift"
        if target == "drift"
        else "missing"
    ):
        return False
    return {
        "drift": drift,
        "missing": missing,
        "inputs": inputs,
        "model": model,
        "pipeline": "流水线快照" in text and "第 1 次" in text,
        "metrics": metrics,
        "version": version,
        "lineage": version and "parent version" in text.lower(),
        "no_metrics": "暂无可用指标" in text or "WER 暂无数据" in text,
        "why_inputs": missing and inputs,
        "metrics_version": metrics and version,
        "model_metrics": model and "WER 8" in text,
    }[target]


def simulate(trial: Trial, method: Method, summary: bool, replay: bool) -> Payload:
    if method == "countTokens":
        return {"totalTokens": 300}
    target = CASES[trial.case].expected
    part: Payload
    if summary:
        part = sample_digest()
    elif target in GUIDES and trial.attempts == 1:
        part = {
            "text": json.dumps(
                fixture_plan(
                    {"tool": "get_feature_guide", "feature_id": target, "finish": True}
                )
            )
        }
    elif target in GUIDES:
        part = guide_answer(target, CASES[trial.case].expected_language)
    else:
        tool = {
            "drift": "inspect_attempt",
            "missing": "inspect_attempt",
            "inputs": "get_evaluation_context",
            "model": "get_evaluation_context",
            "pipeline": "get_pipeline_snapshot",
            "metrics": "summarize_report",
            "no_metrics": "summarize_report",
            "version": "get_dataset_version",
            "lineage": "trace_version",
            "compare": "compare_runs",
            "failed": "list_workflow_tasks",
            "yesterday": "list_workflow_tasks",
            "test": "search_datasets",
            "train": "search_datasets",
            "empty": "search_datasets",
            "size": "get_dataset_version",
            "dataset": "search_capabilities",
            "evaluation": "search_capabilities",
            "unsupported": "search_capabilities",
            "clarify": "resolve_reference",
            "conflict": "resolve_reference",
            "invalid": "resolve_reference",
            "compare_model": "compare_runs",
            "metrics_version": "summarize_report",
            "model_metrics": "summarize_report",
        }.get(target, "inspect_attempt")
        step: Payload = {"tool": tool, "finish": True}
        if target in {"train", "test"}:
            step["purpose"] = target
        step["facts"] = {
            "drift": ["failure"],
            "missing": ["failure"],
            "inputs": ["inputs"],
            "model": ["model_name"],
            "pipeline": ["pipeline"],
            "metrics": ["metrics"],
            "no_metrics": ["metrics"],
            "version": ["dataset_version"],
            "lineage": ["lineage"],
            "compare": ["comparison"],
            "size": ["dataset_version"],
            "both_failures": ["failure"],
            "why_inputs": ["failure", "inputs"],
            "compare_model": ["comparison", "model_name"],
            "model_metrics": ["metrics", "model_name"],
            "metrics_version": ["metrics", "dataset_version"],
        }.get(target, [])
        if target == "metrics":
            step["metric_keys"] = ["WER", "CER"]
        if target in {"compare_model", "compare", "no_metrics", "model_metrics"}:
            step["metric_keys"] = ["WER"]
        if target == "both_failures":
            step["target"] = "all"
        elif step["facts"]:
            step["target"] = "page" if CASES[trial.case].page != "-" else "previous"
        if target in {"failed", "yesterday"}:
            step.update(yesterday=True, failed=target == "failed")
        if target == "empty":
            step["keyword"] = "[dataset]"
        if target in {"compare", "compare_model"}:
            step.update(target="list", positions=[1, 2])
        if CASES[trial.case].history == "failed" and target != "both_failures":
            step["target"] = "list"
            step["positions"] = [
                1 if target == "drift" else 3 if target == "invalid" else 2
            ]
            if target == "missing" and CASES[trial.case].page != "-":
                step["list_reference"] = "刚才列表"
                step["position_quote"] = "第二个"
        if tool == "search_capabilities" and target == "unsupported":
            step["reason"] = "outside_product"
        elif tool == "search_capabilities":
            step["creation"] = {
                "request_quote": CASES[trial.case].query,
                "feature_id": {
                    "evaluation": "evaluations.create",
                    "dataset": "datasets.create",
                }.get(target, "unknown"),
            }
        part = {"text": json.dumps(fixture_plan(step))}
    return {
        "usageMetadata": {"promptTokenCount": 300, "totalTokenCount": 340},
        "modelVersion": MODEL,
        "candidates": [{"content": {"parts": [part]}}],
    }


def exercise(
    client: TestClient, headers: dict[str, str], world: World, s: Scenario
) -> tuple[Run, int]:
    cid = client.post(world.nav, headers=headers).json()["id"]
    version = 1

    def ask(query: str, page: str = "-", consent: bool = False) -> Run:
        nonlocal version
        response = client.post(
            world.nav + "/" + cid + "/messages",
            headers=headers,
            json={
                "version": version,
                "language": s.language,
                "request_id": str(uuid4()),
                "text": query,
                "page": world.page(page),
                "allow_model": consent,
            },
        )
        assert response.is_success
        version += 1
        return Run.model_validate(response.json())

    if s.history in {"failed", "yesterday"}:
        with scripted(
            client,
            dict(
                tool="list_workflow_tasks", yesterday=True, failed=s.history == "failed"
            ),
        ):
            first = ask(
                "昨天失败的评估" if s.history == "failed" else "昨天的评估",
                consent=True,
            )
        assert first.answer and [
            r.task_id for r in first.answer.evidence.evaluations
        ] == [
            world.tasks[k]
            for k in (
                ("drift", "missing")
                if s.history == "failed"
                else ("good", "other", "drift", "missing")
            )
        ]
    elif s.history == "missing":
        with scripted(client, dict(tool="inspect_attempt", target="page")):
            first = ask("为什么没有出分？", "missing", True)
        assert first.answer and "缺少 12 条预测" in first.answer.text
    elif s.history == "long":
        for prefix in ("更正，查找数据集", "列出数据集", "列出数据集"):
            ask(prefix + " PRIVATE_SENTINEL " + "样" * 1000)
    else:
        assert s.history == "-"
    start = monotonic()
    run = ask(s.query, s.page, True)
    return run, round((monotonic() - start) * 1000)


def test_agent_benchmark(monkeypatch: pytest.MonkeyPatch) -> None:
    live = os.getenv("NAVIGATOR_AGENT_ROUND12") == "synthetic-50"
    guard, key = protect(monkeypatch, live, (MODEL,), simulate, ("月球客服合成集",))

    def review(
        _member: UUID, _cid: UUID, source: str, text: str
    ) -> str | RedactedText | None:
        # This suite uses an isolated DB with one synthetic session. No external transcript input.
        if source == "current":
            spec = CASES.get(guard.trial.case)
            if not spec or text != spec.query:
                return None
            if "月球客服合成集" in text:
                return RedactedText(
                    text.replace("月球客服合成集", "[dataset]"),
                    (("[dataset]", "月球客服合成集"),),
                )
            return text
        if source == "history":
            return synthetic_history(text)
        if source == "reply" and len(text) < 350:
            return text
        return None

    cfg = AppSettings.from_env()
    settings = replace(
        cfg.navigator,
        review_text=review,
        enabled=True,
        writes_enabled=True,
        allow_model=True,
        model=MODEL,
        key=key,
        workspace_daily_micros=CEILING,
        platform_daily_micros=CEILING,
        queries_per_minute=100,
    )
    sessions = get_session_factory(TEST_DATABASE_URL)
    reviewed: dict[str, str] = {}
    passed = 0
    with TestClient(create_app(replace(cfg, navigator=settings))) as client:
        world = seed_world(client)
        headers = login(client)
        for s in CASES.values():
            trial = guard.trial = Trial(
                MODEL,
                s.id,
                expected_question=s.query.replace("月球客服合成集", "[dataset]"),
            )
            run, ms = exercise(client, headers, world, s)
            with sessions() as db:
                rows = db.scalars(
                    select(ModelCallRow)
                    .where(ModelCallRow.run_id == run.id)
                    .order_by(ModelCallRow.created_at)
                ).all()
                calls = db.scalars(
                    select(ToolCallRow)
                    .where(ToolCallRow.run_id == run.id)
                    .order_by(ToolCallRow.ordinal)
                ).all()
                assert not db.scalar(select(func.count()).select_from(ActionRow))
                routed_offline = not (run.answer and run.answer.evidence.generated)
                answer = run.answer
                visible_ok = bool(
                    answer
                    and answer.language == s.expected_language
                    and grade(s, world, answer.text, answer.evidence)
                )
                path = [(r.name, r.outcome) for r in calls]
                history_ok = True
                if s.history == "long":
                    thread = (
                        db.scalar(
                            select(ConversationRow)
                            .join(RunRow, RunRow.conversation_id == ConversationRow.id)
                            .where(RunRow.id == run.id)
                        )
                        if rows
                        else None
                    )
                    history = (
                        Summary.model_validate(thread.semantic)
                        if thread and thread.semantic
                        else None
                    )
                    history_ok = bool(
                        history
                        and thread
                        and [c.source for c in history.selected.corrections] == [2]
                        and history.cursor == thread.cursor
                        and trial.received_history
                    )
                protocol_ok = bool(
                    answer
                    and answer.evidence.generated
                    and not run.fallback
                    and not routed_offline
                    and trial.natural
                    and trial.versions == [MODEL] * trial.attempts
                    and len(rows) == trial.attempts > 0
                    and not trial.errors
                    and all(r.actual_micros is not None and not r.error for r in rows)
                )
                if s.group == "guide":
                    protocol_ok &= bool(
                        not trial.replays
                        and trial.attempts - trial.summaries == 2
                        and path == [("get_feature_guide", "READY")]
                    )
                if s.group == "creation":
                    protocol_ok &= bool(
                        path and path[0] == ("search_capabilities", "MISSING_INPUT")
                    )
                ok = visible_ok and protocol_ok and history_ok
                passed += int(ok)
                checks: dict[str, bool] = {}
                if not ok and answer:
                    ev = answer.evidence
                    checks = {
                        "guide_match": bool(
                            ev.features and ev.features[0].id == s.expected
                        ),
                        "guide_steps": s.expected in GUIDES
                        and all(
                            line in answer.text
                            for line in gateway.sentences(
                                GUIDES[s.expected][s.expected_language]
                            )[:2]
                        ),
                        "delta": "WER +3" in answer.text,
                        "model_name": "Acceptance model" in answer.text,
                        "metric": "WER 8" in answer.text,
                        "version": "Speech Benchmark" in answer.text,
                        "drift": "evaluations.runner_spec_drift" in answer.text,
                        "missing": "缺少 12 条预测" in answer.text
                        or "12 missing predictions" in answer.text,
                        "period": bool(ev.search and ev.search.start and ev.search.end),
                        "failed_filter": bool(ev.search and ev.search.failed),
                        "name_filter": bool(ev.search and ev.search.keyword),
                        "purpose_match": bool(
                            ev.search and ev.search.purpose == s.expected
                        ),
                        "has_pending": bool(ev.pending),
                    }
                stats = dict(
                    failure_checks=checks,
                    id=s.id,
                    group=s.group,
                    live=live,
                    model=MODEL,
                    ms=ms,
                    ok=ok,
                    routed_offline=routed_offline,
                    visible_ok=visible_ok,
                    history_ok=history_ok,
                    protocol_ok=protocol_ok,
                    input_group=trial.projection_group,
                    natural=trial.natural,
                    requested_facts=trial.requested_facts,
                    selections=trial.selections,
                    recent_turns=trial.recent_turns,
                    summaries=trial.summaries,
                    tools=path,
                    fallback=run.fallback,
                    decision=answer.evidence.decision if answer else None,
                    status=trial.status,
                    counts=trial.counts,
                    versions=trial.versions,
                    errors=trial.errors,
                    replays=trial.replays,
                    signatures=trial.signatures,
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
                    suite_guard_micros=guard.total_reserved,
                )
                print(
                    "AGENT_METRICS",
                    json.dumps(stats, separators=(",", ":")),
                    flush=True,
                )
                if not live:
                    assert answer and trial.attempts and not trial.errors
                    # Guard compares this field to the actual first Planner request.
                    assert trial.natural and trial.expected_question
                    reviewed[s.id] = trial.expected_question
                    if s.id in ("25", "26"):
                        assert (
                            answer.evidence.search
                            and answer.evidence.search.purpose == s.expected
                        )
                    if s.group != "creation":
                        assert (
                            not answer.evidence.operation
                            and not answer.evidence.action_id
                        )
    if not live:
        for group in [("04", "12"), ("25", "26"), ("48", "49", "50")]:
            assert len({reviewed[key] for key in group}) == len(group)
    assert passed == len(CASES), f"Full agent benchmark: {passed}/{len(CASES)}"
