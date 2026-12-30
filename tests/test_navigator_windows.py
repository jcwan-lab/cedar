"""Synthetic page/list acceptance. No network requests or workers."""

from dataclasses import replace
import json
from uuid import UUID, uuid4

import pytest
from navigator_script import with_answers
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from pydantic import ValidationError

from test_evaluations import (
    TEST_DATABASE_URL,
    _setup_asr_eval_fixture,
    _publish_eval_inputs,
    clean_eval_db as clean_eval_db,
)
from test_navigator import login
from test_navigator_gateway import enabled
from test_navigator_agent import approve_fixture
from test_navigator_views import snapshot
from apps.api.core.settings import AppSettings
from apps.api.main import create_app
from apps.api.db.session import get_session_factory
from apps.api.db.models.templates import Project
from apps.api.db.models.datasets import VersionMember
from apps.api.db.models.navigator import ActionRow, ToolCallRow
from apps.api.db.models.evaluation import (
    EvaluationPrediction,
    EvaluationTask,
    EvaluationMetric,
)
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.schemas.navigator_views import PageContext
from apps.api.services.navigator import gateway
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.parameters import Step
from apps.api.services.navigator.protocol import ModelRoute


def test_boundaries() -> None:
    a, b = str(uuid4()), str(uuid4())
    ptr = dict(task_id=a, attempt_id=b)
    for focus in [
        snapshot("projects", "runs"),
        snapshot("evaluations", "runs", window={"rows": [a]}),
        snapshot("projects", "projects", window={"rows": [a]}, attempts=[b]),
        snapshot("evaluations", "compare", pair=[ptr]),
        snapshot("evaluations", "compare", pair=[ptr, ptr]),
        snapshot("evaluations", "compare", sample_id=a),
        snapshot("evaluations", "outputs", samples={"rows": [a]}),
        snapshot("evaluations", "pipeline", node="test"),
        snapshot("templates", "template_designer", version_id=a),
        snapshot("templates", "template_designer", input_schema={}),
    ]:
        with pytest.raises(ValidationError):
            PageContext.model_validate(focus)
    for bad in [[], [True], [2, 2], [0], [101], ["2"]]:
        with pytest.raises(ValidationError):
            Step.model_validate({"tool": "inspect_page_rows", "page_positions": bad})


def test_current_windows_and_holdout(monkeypatch: pytest.MonkeyPatch) -> None:
    plans: list[Payload] = []
    remote_inputs: list[Payload] = []

    def reply(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 950}
        context = json.loads(body["contents"][0]["parts"][0]["text"])["context"]
        remote_inputs.append(context)
        assert plans
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=950, totalTokenCount=1000),
            candidates=[{"content": {"parts": [{"text": json.dumps(plans.pop(0))}]}}],
        )

    monkeypatch.setattr(gateway, "post", with_answers(reply))
    settings = replace(
        enabled(),
        review_text=approve_fixture,
        writes_enabled=True,
        queries_per_minute=80,
        workspace_daily_micros=2000000,
        platform_daily_micros=3000000,
    )
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=settings))
    ) as c:
        env = _setup_asr_eval_fixture(c)
        ws = UUID(env["ws_id"])
        base = f"/api/workspaces/{ws}"
        permissions = base + "/members/" + env["alice_id"] + "/modules"
        assert c.put(
            permissions,
            headers=env["admin_h"],
            json={
                "modules": [
                    "projects",
                    "runners",
                    "templates",
                    "datasets",
                    "evaluations",
                ]
            },
        ).is_success
        runner, model = _publish_eval_inputs(c, base, env["admin_h"], env["asr_tpl_id"])
        h = login(c)
        sessions = get_session_factory(TEST_DATABASE_URL)
        with sessions() as db:
            db.add(Project(workspace_id=ws, name="ASR Second"))
            db.commit()
        url = base + "/navigator/conversations"
        thread = c.post(url, headers=h).json()["id"]
        path = url + "/" + thread + "/messages"
        version = 1

        def ask(
            page: Payload,
            question: str,
            *,
            plan: tuple[str, ...] = (),
            quick: str | None = None,
            status: int = 200,
            positions: list[int] | None = None,
            prior_project: int | None = None,
        ) -> Payload:
            nonlocal version
            rid = uuid4()
            body: Payload = dict(
                page=page,
                text=question,
                version=version,
                language="zh-CN",
                request_id=str(rid),
                allow_model=bool(plan),
            )
            if quick:
                body["quick"] = dict(key=quick, revision=page["revision"])
            for index, tool in enumerate(plan):
                call: Payload = dict(tool=tool)
                if positions:
                    call["page_positions"] = positions
                if tool == "search_capabilities":
                    call["module"] = "projects"
                if prior_project and tool != "search_capabilities":
                    call.update(project_source="list", positions=[prior_project])
                plans.append(dict(call=call, finish=index == len(plan) - 1))
            res = c.post(path, headers=h, json=body)
            assert res.status_code == status, res.text
            if status != 200:
                return {}
            version += 1
            data = res.json()
            assert data["state"] == "completed"
            assert not plans
            if plan:
                assert not data.get("fallback"), data
                with sessions() as db:
                    executed = db.scalars(
                        select(ToolCallRow.name)
                        .where(ToolCallRow.run_id == UUID(data["id"]))
                        .order_by(ToolCallRow.ordinal)
                    ).all()
                    assert list(executed) == list(plan)
            return data["answer"]

        projects = c.get(base + "/projects").json()
        ids = [p["id"] for p in projects]
        assert len(ids) == 2
        rows = snapshot(
            "projects", "projects", window=dict(bound=True, rows=ids, query="aSr")
        )
        ordered = ask(
            rows,
            "Read rows two then one on the screen",
            plan=("inspect_page_rows",),
            positions=[2, 1],
        )
        assert [r["id"] for r in ordered["evidence"]["resources"]] == ids[::-1]
        assert all(k not in json.dumps(remote_inputs) for k in ids)
        assert remote_inputs[-1]["references"]["visible_page_size"] == 2
        followup = ask(
            snapshot("projects", "project", tab="overview", project_id=ids[0]),
            "How far along is the first one in your previous answer?",
            plan=("get_project_overview",),
            prior_project=1,
        )
        assert followup["evidence"]["resources"][0]["id"] == ids[1]
        cross = ask(
            snapshot("runners", "runners"),
            "Go back to the previous project's batch totals from here.",
            plan=("search_capabilities", "list_project_batches"),
            prior_project=1,
        )
        assert cross["evidence"]["resources"][0]["id"] == ids[1]
        assert "0 batches" in cross["text"] and cross["language"] == "en"
        assert (
            "ASR Second"
            in ask(rows, "本页第2行", plan=("inspect_page_rows",), positions=[2])[
                "text"
            ]
        )
        assert "ASR Second" in ask(rows, "本页列表", quick="page.rows")["text"]
        assert (
            ask(rows, "本页第8行", plan=("inspect_page_rows",), positions=[8])[
                "evidence"
            ]["decision"]
            == "AMBIGUOUS"
        )
        ask(
            snapshot("projects", "projects", window=dict(bound=True, rows=ids[::-1])),
            "本页列表",
            status=404,
        )
        ask(
            snapshot(
                "projects",
                "projects",
                window=dict(bound=True, rows=ids, query="absent"),
            ),
            "本页列表",
            status=404,
        )
        project = snapshot("projects", "project", tab="overview", project_id=ids[0])
        for mode in ("quick", "plan"):
            question = "当前项目进度" if mode == "quick" else "当前项目进展如何"
            answer = ask(
                project,
                question,
                plan=("get_project_overview",) if mode == "plan" else (),
                quick="project.overview" if mode == "quick" else None,
            )
            assert "已通过 2/2" in answer["text"], answer
            assert answer["evidence"]["resources"][0]["id"] == ids[0]
            question = "Runner 数量" if mode == "quick" else "现在有几个 runner"
            answer = ask(
                snapshot("runners", "runners"),
                question,
                plan=("list_runners",) if mode == "plan" else (),
                quick="runner.count" if mode == "quick" else None,
            )
            assert answer["evidence"]["counts"]["total"] == 1
        result = ask(
            project,
            "Please check completion and batch progress, don't create a batch.",
            plan=("get_project_overview", "list_project_batches"),
        )
        assert "samples accepted" in result["text"] and "batches" in result["text"]
        templates = c.get(base + "/templates").json()
        row = next(t for t in templates if t["id"] == env["asr_tpl_id"])
        template = snapshot(
            "templates",
            "template_designer",
            template_id=row["id"],
            version_id=row["versions"][0]["id"],
        )
        assert (
            "已保存输入" in ask(template, "已保存字段", quick="template.saved")["text"]
        )
        ask(
            dict(template, focus={**template["focus"], "version_id": str(uuid4())}),
            "字段",
            status=404,
        )
        assert (
            row["name"]
            in ask(
                snapshot(
                    "templates",
                    "templates",
                    window=dict(bound=True, rows=[t["id"] for t in templates]),
                ),
                "本页列表",
                plan=("inspect_page_rows",),
            )["text"]
        )
        for _ in range(2):
            assert c.post(
                base + "/evaluations",
                headers=h,
                json=dict(
                    runner_version_id=runner,
                    model_version_id=model,
                    dataset_version_id=env["test_ver_id"],
                    inputs={},
                ),
            ).is_success
        runs = c.get(base + "/evaluations").json()
        pair = [
            dict(task_id=r["id"], attempt_id=r["latest_attempt"]["id"]) for r in runs
        ]
        tasks = [x["task_id"] for x in pair]
        attempts = [x["attempt_id"] for x in pair]
        window = dict(bound=True, rows=tasks, query="acceptance model")
        page = snapshot("evaluations", "runs", window=window, attempts=attempts)
        shown = ask(page, "本页列表", plan=("inspect_page_rows",))
        assert [r["attempt_id"] for r in shown["evidence"]["evaluations"]] == attempts
        ask(
            snapshot("evaluations", "runs", window=window, attempts=attempts[::-1]),
            "本页列表",
            status=404,
        )
        wrong = [pair[0], dict(pair[1], attempt_id=str(uuid4()))]
        ask(snapshot("evaluations", "compare", pair=wrong), "对比", status=404)
        with sessions() as db:
            assert not db.scalar(select(func.count(ActionRow.id)))
            member = db.scalars(
                select(VersionMember).where(
                    VersionMember.version_id == UUID(env["test_ver_id"])
                )
            ).first()
            assert member
            source = str(member.source_item_id)
            for index, item in enumerate(pair):
                task = db.get(EvaluationTask, UUID(item["task_id"]))
                attempt = db.get(WorkflowAttempt, UUID(item["attempt_id"]))
                assert task and attempt
                attempt.status = task.status = "succeeded"
                attempt.node_diagnostics = [
                    dict(node="score", phase="Failed", logs=["sentinel-private"]),
                    dict(node="prepare", phase="Succeeded", logs=[]),
                ]
                db.add(
                    EvaluationPrediction(
                        workspace_id=ws,
                        run_id=task.id,
                        attempt_id=attempt.id,
                        source_item_id=member.source_item_id,
                        accepted_revision_id=member.accepted_revision_id,
                        stable_sample_key="sample-a",
                        sample_metrics={"WER": 1.5},
                        prediction_payload={"text": "sentinel-private"},
                        is_empty_prediction=bool(index),
                    )
                )
            db.commit()
        compared = ask(
            snapshot("evaluations", "compare", pair=pair, sample_id=source),
            "对比所选执行",
            quick="compare.pair",
        )
        assert "有预测 / 缺失" in compared["text"]
        assert "缺少指标或有效样本" in compared["text"]
        assert "sentinel-private" not in str(compared)
        report = dict(
            snapshot("evaluations", "outputs", samples=dict(bound=True, rows=[source])),
            **pair[0],
        )
        scores = ask(report, "本页预测", quick="report.samples")["text"]
        assert "1 个指标" in scores and "WER 1.5" in scores
        with sessions() as db:
            for index, ref in enumerate(pair):
                for n in range(7):
                    db.add(
                        EvaluationMetric(
                            workspace_id=ws,
                            run_id=UUID(ref["task_id"]),
                            attempt_id=UUID(ref["attempt_id"]),
                            metric_key=f"metric{n}",
                            value=n + index,
                            valid_sample_count=1,
                        )
                    )
            db.commit()
        metrics = ask(report, "指标摘要", quick="run.metrics")["text"]
        assert "metric0 0" in metrics and "metric6 6" in metrics
        delta = ask(
            snapshot("evaluations", "compare", pair=pair),
            "对比所选执行",
            quick="compare.pair",
        )
        assert "metric6 +1" in delta["text"]
        node = dict(
            snapshot(
                "evaluations", "pipeline", node="score", node_attempt_id=attempts[0]
            ),
            **pair[0],
        )
        assert "1 个节点" in ask(node, "节点日志摘要", quick="run.logs")["text"]
        from apps.api.db.models.access import WorkspaceMember
        from apps.api.db.models.datasets import ExportRecord, ProjectExportTask
        from apps.api.services.navigator.web_actions import ENTRIES

        with sessions() as db:
            user = db.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws,
                    WorkspaceMember.user_id == UUID(env["alice_id"]),
                )
            )
            assert user
            user.is_workspace_admin = True
            db.add(
                ProjectExportTask(
                    workspace_id=ws,
                    project_id=UUID(ids[0]),
                    row_count=17,
                    attachment_count=4,
                    artifact_storage_key="sentinel-private",
                )
            )
            db.add(
                ExportRecord(
                    workspace_id=ws,
                    dataset_version_id=UUID(env["train_ver_id"]),
                    manifest_digest="b" * 64,
                    recipe_name="Synthetic Bundle",
                    artifact_storage_key="sentinel-private",
                )
            )
            db.commit()

        dataset = snapshot("datasets", "dataset", object_id=env["dataset_id"])
        item = dict(
            snapshot(
                "datasets",
                "dataset",
                object_id=env["dataset_id"],
                source_item_id=source,
            ),
            version_id=env["test_ver_id"],
        )
        # These cases exercise the real scoped reads and local rendering. Only
        # the selection of the reader is scripted. Report metrics are checked above.
        cases: dict[str, tuple[Payload, str, str]] = {
            "list_step_assignments": (project, "项目上有几名审核员", "审核员"),
            "list_project_batches": (project, "批次总数是多少", "共 1 个批次"),
            "list_batch_steps": (project, "列出步骤和领取方式", "1."),
            "get_project_details": (project, "统计任务与样本", "样本 2 条"),
            "get_project_metrics": (project, "汇总工时", "秒"),
            "get_project_export": (project, "最近的导出有多少行", "17 行，附件 4 个"),
            "list_project_exports": (project, "项目导出列表", "pending · 17"),
            "list_templates": (
                snapshot("templates", "templates"),
                "模板总数",
                f"可见模板 {len(templates)} 个",
            ),
            "get_template": (template, "模板已保存的版本", "v1"),
            "get_dataset": (dataset, "数据集概况", "工作区样本"),
            "list_dataset_folders": (
                snapshot("datasets", "dataset_folders"),
                "哪些目录可见",
                "可见目录",
            ),
            "list_dataset_versions": (dataset, "查看冻结版本", "v1"),
            "get_dataset_item": (item, "样本状态", "published"),
            "get_item_lineage": (item, "样本所在的版本", "次采纳修订"),
            "list_dataset_items": (item, "样本列表", "2 条样本"),
            "get_version_diff": (item, "版本的变化", "新增"),
            "list_exports": (
                snapshot("exports", "exports"),
                "训练导出情况",
                "Synthetic Bundle",
            ),
            "list_workspace_members": (
                snapshot("acl", "matrix"),
                "成员含管理员有多少",
                "工作区共有",
            ),
            "list_workspace_groups": (snapshot("acl", "groups"), "当前人员组", "个组"),
            "list_background_jobs": (
                snapshot("jobs", "timeline"),
                "后台作业状态",
                "作业统计",
            ),
            "get_node_log_summary": (node, "当前节点的日志状态", "留存日志 1 行"),
            "get_pipeline_manifest_summary": (node, "执行清单留存情况", "尚未记录"),
        }
        assert set(cases) | {"summarize_report"} == {
            e.tool for e in ENTRIES.values() if e.support == "partial"
        }
        for name, (context, question, expected) in cases.items():
            value = ask(context, question, plan=(name,))
            assert expected in value["text"], (name, value["text"])
            assert "sentinel-private" not in str(value)
        with sessions() as db:
            user = db.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws,
                    WorkspaceMember.user_id == UUID(env["alice_id"]),
                )
            )
            assert user
            user.is_workspace_admin = False
            db.commit()
        ask(snapshot("acl", "matrix"), "成员统计", status=404)
        assert "sentinel-private" not in c.get(path).text
        assert c.put(
            permissions, headers=env["admin_h"], json={"modules": ["runners"]}
        ).is_success
        before = len(remote_inputs)
        ask(page, "本页列表", status=404)
        ask(
            rows,
            "Read the previous list after access was removed",
            status=404,
            plan=("inspect_page_rows",),
        )
        assert len(remote_inputs) == before
        history = c.get(path)
        assert (
            history.is_success
            and "ASR Second" not in history.text
            and source not in history.text
        )


def test_graph_and_sample_projection() -> None:
    from pathlib import Path
    from apps.api.services.navigator.business import graph_summary, sample_scores

    path = (
        Path(__file__).parents[1]
        / "harness/plan/release_1.0.0/fixtures/dialogue-branches.json"
    )
    graph = json.loads(path.read_text())
    assert len(graph["nodes"]) > 0
    assert (
        graph_summary(graph, True)
        == f"对话图节点 {len(graph['nodes'])} 个，结构问题 0 项"
    )
    assert (
        graph_summary({"schema_version": "private-marker"}, False)
        == "Dialogue nodes: 0, structural issues: 1"
    )
    assert (
        sample_scores(
            {"WER": 1.75, "CER": "private", "accuracy": True, "raw": "sensitive"}
        )
        == "WER 1.75"
    )
    assert not sample_scores({"CER": float("nan"), "WER": float("inf")})
    assert not sample_scores(["raw"])


def test_each_workspace_handoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force every manual action through real discovery, checks and the bilingual presenter."""
    from apps.api.db.models.access import WorkspaceMember
    from apps.api.services.navigator.web_actions import ENTRIES
    from apps.api.services.navigator.catalog import get_feature_guide
    from apps.api.enums.navigator import Destination

    plan: list[Payload] = []

    def offline(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        if method == "countTokens":
            return {"totalTokens": 850}
        assert plan
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=850, totalTokenCount=900),
            candidates=[
                {
                    "content": {
                        "parts": [
                            {"text": json.dumps({"call": plan.pop(0), "finish": True})}
                        ]
                    }
                }
            ],
        )

    monkeypatch.setattr(gateway, "post", with_answers(offline))
    cfg = replace(
        enabled(),
        review_text=approve_fixture,
        queries_per_minute=250,
        writes_enabled=True,
        isolated_actions=False,
        workspace_daily_micros=7000000,
        platform_daily_micros=9000000,
    )
    sessions = get_session_factory(TEST_DATABASE_URL)
    with TestClient(create_app(replace(AppSettings.from_env(), navigator=cfg))) as c:
        env = _setup_asr_eval_fixture(c)
        ws = UUID(env["ws_id"])
        with sessions() as db:
            member = db.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws,
                    WorkspaceMember.user_id == UUID(env["alice_id"]),
                )
            )
            assert member
            member.is_workspace_admin = True
            db.commit()
        headers = login(c)
        root = f"/api/workspaces/{ws}/navigator/conversations"
        cases = [
            e
            for e in ENTRIES.values()
            if e.support in {"personal", "web", "isolated"} and e.module != "platform"
        ]
        assert len(cases) == 56
        for entry in cases:
            for language in ("zh-CN", "en"):
                guide = get_feature_guide(set(Destination), language, entry.feature)
                assert guide
                cid = c.post(root, headers=headers).json()["id"]
                plan.extend(
                    [
                        dict(tool="search_capabilities", module=entry.module),
                        dict(tool="search_capabilities", action=entry.key),
                    ]
                )
                response = c.post(
                    f"{root}/{cid}/messages",
                    headers=headers,
                    json=dict(
                        version=1,
                        request_id=str(uuid4()),
                        text=guide.title,
                        allow_model=True,
                        language=language,
                        page=snapshot("runners", "runners"),
                    ),
                )
                assert response.is_success, entry.key
                run = response.json()
                assert (
                    not run.get("fallback") and not plan and run["state"] == "completed"
                ), (entry.key, run.get("fallback"), plan)
                evidence = run["answer"]["evidence"]
                assert (
                    evidence["decision"] == "WEB_ONLY"
                    and not evidence.get("action_id")
                    and not evidence.get("operation")
                ), entry.key
                assert [f["id"] for f in evidence["features"]] == [entry.feature]
                assert evidence["features"][0]["destination"] == entry.module
                if entry.key in ("source_download_url", "workflow.export.download", "createProjectExportTaskApi"):
                    assert evidence["export_panel"] == "project"
                if entry.key in ("datasets.export.download", "createExportApi"):
                    assert evidence["export_panel"] == "dataset"
                assert run["answer"]["language"] == language
        with sessions() as db:
            assert not db.scalar(select(func.count(ActionRow.id)))
