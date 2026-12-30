"""Confirm-only actions in a disposable database, with an in-process runner and local storage."""

from collections.abc import Iterator
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from pydantic import ValidationError
from test_evaluations import (
    TEST_DATABASE_URL,
    _setup_asr_eval_fixture,
    _publish_eval_inputs,
    ASR_WORKFLOW_TEMPLATE_SPEC,
    clean_eval_db as clean_eval_db,
)
from test_navigator import login
from apps.api.core.settings import get_settings
from apps.api.db.session import get_session_factory
from apps.api.db.models.datasets import DatasetVersion, DatasetMember
from apps.api.db.models.evaluation import EvaluationTask
from apps.api.db.models.runner import WorkflowAttempt, RunnerVersion
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import BatchStep, StepAttempt
from apps.api.main import create_app
from apps.api.services.navigator.actions import DRAFT
from apps.api.services.navigator.registry import ISOLATED
from apps.api.services.navigator.gateway import Payload


class Local:
    def __init__(self, c: TestClient) -> None:
        self.client = c
        self.env = _setup_asr_eval_fixture(c)
        self.base = f"/api/workspaces/{self.env['ws_id']}"
        self.admin = self.env["admin_h"]
        assert c.put(
            self.base + "/members/" + self.env["alice_id"] + "/modules",
            headers=self.admin,
            json={"modules": ["datasets", "templates", "runners", "evaluations"]},
        ).is_success
        self.h = login(c)
        self.nav = self.base + "/navigator"
        self.sessions = get_session_factory(TEST_DATABASE_URL)

    def options(self, tool: str) -> list[Payload]:
        result = self.client.get(self.nav + "/options?tool=" + tool)
        assert result.is_success, result.text
        return result.json()["targets"]

    def preview(
        self, tool: str, target: str, expected: int = 200, **fields: object
    ) -> str:
        threads = self.nav + "/conversations"
        path = threads + "/" + self.client.post(threads, headers=self.h).json()["id"]
        r = self.client.post(
            path + "/messages",
            headers=self.h,
            json=dict(
                request_id=str(uuid4()),
                version=1,
                language="en",
                text="Preview only",
                draft=dict(tool=tool, target_id=target, **fields),
            ),
        )
        assert r.status_code == expected, r.text
        if expected != 200:
            return ""
        assert r.json()["state"] == "completed", r.text
        return path + "/actions/" + r.json()["answer"]["evidence"]["action_id"]

    def confirm(
        self, path: str, expected: str = "succeeded", token: Payload | None = None
    ) -> Payload:
        before = self.client.get(path).json()
        data = token or before["confirmation"]
        result = self.client.post(path + "/confirm", headers=self.h, json=data)
        assert result.is_success and result.json()["state"] == expected, result.text
        assert (
            result.json()
            == self.client.post(path + "/confirm", headers=self.h, json=data).json()
        )
        return result.json()


@pytest.fixture
def local() -> Iterator[Local]:
    settings = get_settings()
    with TestClient(
        create_app(
            replace(
                settings,
                navigator=replace(
                    settings.navigator,
                    enabled=True,
                    writes_enabled=True,
                    isolated_actions=True,
                    allow_model=False,
                ),
            )
        )
    ) as c:
        yield Local(c)


def test_disabled_and_invalid(local: Local) -> None:
    s = get_settings()
    with TestClient(
        create_app(
            replace(
                s, navigator=replace(s.navigator, enabled=True, writes_enabled=True)
            )
        )
    ) as other:
        other.cookies.update(local.client.cookies)
        assert set(
            other.get(local.nav + "/capabilities").json()["operations"]
        ).isdisjoint(ISOLATED)
        assert other.get(local.nav + "/options?tool=freeze_dataset").status_code == 404
    for tool in ISOLATED:
        with pytest.raises(ValidationError):
            DRAFT.validate_python(
                {"tool": tool, "target_id": uuid4(), "confirmed": True}
            )
    for reason in (None, " "):
        with pytest.raises(ValidationError):
            DRAFT.validate_python(
                dict(
                    tool="submit_review",
                    target_id=uuid4(),
                    decision="return",
                    reason=reason,
                )
            )


def test_fail_closed_outside_isolated_db(
    local: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CEDAR_TEST_DATABASE_URL")
    assert set(
        local.client.get(local.nav + "/capabilities").json()["operations"]
    ).isdisjoint(ISOLATED)
    assert (
        local.client.get(local.nav + "/options?tool=freeze_dataset").status_code == 404
    )


def test_freeze(local: Local) -> None:
    ds = local.env["dataset_id"]
    assert local.options("freeze_dataset")[0]["id"] == ds
    path = local.preview("freeze_dataset", ds, purpose="test")
    token = local.client.get(path).json()["confirmation"]
    with local.sessions() as db:
        stmt = select(func.count(DatasetVersion.id)).where(
            DatasetVersion.dataset_id == UUID(ds)
        )
        assert db.scalar(stmt) == 2
    bad = {**token, "execution_key": str(uuid4())}
    assert (
        local.client.post(path + "/confirm", headers=local.h, json=bad).status_code
        == 409
    )
    out = local.confirm(path)
    with local.sessions() as db:
        assert db.scalar(stmt) == 3
        assert db.get(DatasetVersion, UUID(out["resource_id"])).purpose == "test"
    path = local.preview("freeze_dataset", ds, purpose="train")
    with local.sessions() as db:
        member = db.scalar(
            select(DatasetMember).where(DatasetMember.dataset_id == UUID(ds))
        )
        assert member
        db.delete(member)
        db.commit()
    local.confirm(path, "stale")
    with local.sessions() as db:
        assert db.scalar(stmt) == 3


def test_competing_freeze(local: Local) -> None:
    from concurrent.futures import ThreadPoolExecutor

    ds = local.env["dataset_id"]
    path = local.preview("freeze_dataset", ds, purpose="test")
    token = local.client.get(path).json()["confirmation"]

    def confirm(_: int) -> Payload:
        r = local.client.post(path + "/confirm", headers=local.h, json=token)
        assert r.is_success, r.text
        return r.json()

    with ThreadPoolExecutor(2) as workers:
        first, second = workers.map(confirm, (1, 2))
    assert first == second and first["state"] == "succeeded"
    with local.sessions() as db:
        assert (
            db.scalar(
                select(func.count(DatasetVersion.id)).where(
                    DatasetVersion.dataset_id == UUID(ds)
                )
            )
            == 3
        )


def test_rollback_after_freeze(local: Local, monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.api.services.navigator import controlled

    ds = local.env["dataset_id"]
    path = local.preview("freeze_dataset", ds, purpose="test")
    publish = controlled.publish_dataset_version
    published: list[UUID] = []
    from sqlalchemy.orm import Session
    from apps.api.services.navigator.controlled import DatasetPurpose

    def fail_after_save(
        db: Session,
        *,
        workspace_id: UUID,
        user_id: UUID,
        dataset_id: UUID,
        purpose: DatasetPurpose,
    ) -> None:
        published.append(
            publish(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                dataset_id=dataset_id,
                purpose=purpose,
            ).id
        )
        raise RuntimeError("injected receipt failure")

    monkeypatch.setattr(controlled, "publish_dataset_version", fail_after_save)
    local.confirm(path, "failed")
    assert len(published) == 1
    with local.sessions() as db:
        assert db.get(DatasetVersion, published[0]) is None
        assert (
            db.scalar(
                select(func.count(DatasetVersion.id)).where(
                    DatasetVersion.dataset_id == UUID(ds)
                )
            )
            == 2
        )


def test_publish(local: Local) -> None:
    c, b, h = local.client, local.base, local.admin
    runner = c.post(b + "/runners", headers=h, json={"name": "Sim"}).json()
    version = c.post(
        b + "/runners/" + runner["id"] + "/versions",
        headers=h,
        json={
            "template_id": local.env["asr_tpl_id"],
            "compatible_template_versions": [1],
            "workflow_template_name": "synthetic-runner",
            "workflow_template_spec": ASR_WORKFLOW_TEMPLATE_SPEC,
        },
    ).json()
    assert local.options("publish_runner")[0]["id"] == version["id"]
    path = local.preview("publish_runner", version["id"])
    with local.sessions() as db:
        draft = db.get(RunnerVersion, UUID(version["id"]))
        assert draft and draft.status == "draft"
        draft.resource_preset = {"cpu": "1"}
        db.commit()
    local.confirm(path, "stale")
    path = local.preview("publish_runner", version["id"])
    with local.sessions() as db:
        assert db.get(RunnerVersion, UUID(version["id"])).status == "draft"
    local.confirm(path)
    assert not local.options("publish_runner")
    with local.sessions() as db:
        original = db.scalar(
            select(TemplateVersion).where(
                TemplateVersion.template_id == UUID(local.env["asr_tpl_id"])
            )
        )
        assert original
        fields = {
            k: getattr(original, k)
            for k in ("input_schema", "annotation_schema", "ui_schema")
        }
    template = c.post(
        b + "/templates", headers=h, json=dict(name="New draft", **fields)
    ).json()
    target = template["versions"][0]["id"]
    assert local.options("publish_template")[0]["id"] == target
    local.confirm(local.preview("publish_template", target))
    local.preview("publish_template", target, 404)


def test_run_transitions(local: Local) -> None:
    c, b, h = local.client, local.base, local.admin
    rv, mv = _publish_eval_inputs(c, b, h, local.env["asr_tpl_id"])
    result = c.post(
        b + "/evaluations",
        headers=h,
        json=dict(
            runner_version_id=rv,
            model_version_id=mv,
            dataset_version_id=local.env["test_ver_id"],
            inputs={},
        ),
    )
    assert result.is_success, result.text
    task = result.json()["id"]
    first = local.options("trigger_evaluation")[0]["id"]
    trigger = local.preview("trigger_evaluation", first)
    cancel = local.preview("cancel_evaluation", first)
    assert local.confirm(trigger)["attempt_id"] == first
    local.confirm(cancel, "stale")
    with local.sessions() as db:
        assert (
            db.get(EvaluationTask, UUID(task)).status,
            db.get(WorkflowAttempt, UUID(first)).status,
        ) == ("succeeded", "succeeded")
    local.preview("cancel_evaluation", first, 409)
    second = local.confirm(local.preview("rerun_evaluation", first))["attempt_id"]
    assert second != first
    local.confirm(local.preview("cancel_evaluation", second))
    with local.sessions() as db:
        assert db.get(WorkflowAttempt, UUID(second)).status == "cancelled"
    second = local.confirm(local.preview("rerun_evaluation", second))["attempt_id"]
    local.preview("trigger_evaluation", first, 409)
    with local.sessions() as db:
        run = db.get(EvaluationTask, UUID(task))
        attempt = db.get(WorkflowAttempt, UUID(second))
        assert run and attempt
        run.status = attempt.status = "failed"
        attempt.node_diagnostics = [
            {"node": "score", "phase": "Failed", "logs": ["private-log"]},
            {"node": "prepare", "phase": "Succeeded"},
        ]
        db.commit()
    threads = local.nav + "/conversations"
    path = threads + "/" + c.post(threads, headers=local.h).json()["id"]
    page = dict(
        page="evaluations",
        schema_version=2,
        revision=str(uuid4()),
        task_id=task,
        attempt_id=second,
        focus={"view": "pipeline"},
    )

    def summary(version: int, tool: str, expected: str) -> None:
        from navigator_script import scripted

        with scripted(c, dict(tool=tool)):
            response = c.post(
                path + "/messages",
                headers=local.h,
                json=dict(
                    text="Check the selected node",
                    allow_model=True,
                    page=page,
                    request_id=str(uuid4()),
                    version=version,
                    language="en",
                ),
            )
        assert response.is_success and "private-log" not in response.text, response.text
        answer = response.json()["answer"]
        assert expected in answer["text"], answer
        assert answer["evidence"]["evaluations"][0]["attempt_id"] == second

    def shortcuts() -> list[str]:
        res = c.post(
            local.nav + "/capabilities/resolve",
            headers=local.h,
            json={"page": page, "language": "en"},
        )
        assert res.is_success, res.text
        return [b["key"] for b in res.json()["quick_actions"]]

    assert shortcuts() == ["run.pipeline", "evaluations.retry", "evaluations.rerun"]
    summary(1, "get_node_log_summary", "1 recorded log lines")
    summary(2, "get_pipeline_manifest_summary", "DAG nodes")
    assert local.options("retry_node")[0]["inputs"] == ["score"]
    local.preview("retry_node", second, 409, node="prepare")
    retry = local.confirm(local.preview("retry_node", second, node="score"))
    assert retry["attempt_id"] not in (first, second)
    assert shortcuts() == ["run.pipeline", "run.logs", "run.manifest"]
    summary(3, "get_node_log_summary", "1 recorded log lines")
    assert "private-log" not in c.get(path + "/messages").text
    with local.sessions() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(WorkflowAttempt)
                .where(WorkflowAttempt.task_id == UUID(task))
            )
            == 4
        )
        assert db.get(WorkflowAttempt, UUID(second)).status == "failed"


def test_leases_and_review(local: Local) -> None:
    c, h, b = local.client, local.admin, local.base
    with local.sessions() as db:
        batch = db.scalar(
            select(Batch).where(Batch.workspace_id == UUID(local.env["ws_id"]))
        )
        assert batch
        steps = list(
            db.scalars(
                select(BatchStep)
                .where(BatchStep.batch_id == batch.id)
                .order_by(BatchStep.step_order)
            )
        )
        annotation, review = [str(s.id) for s in steps]
        url = b + "/batches/" + str(batch.id)
    for step_id in (annotation, review):
        assert c.patch(
            url + "/steps/" + step_id,
            headers=h,
            json={"assignment": {"assigned_user_ids": [local.env["alice_id"]]}},
        ).is_success
    assert c.post(
        url + "/samples",
        headers=h,
        json={
            "samples": [
                {"stable_sample_key": "new", "input_payload": {"audio_name": "new.wav"}}
            ]
        },
    ).is_success

    def claim(step: str) -> Payload:
        result = c.post(
            url + "/claims/next",
            headers=local.h,
            json={"step_id": step, "idempotency_key": str(uuid4())},
        )
        assert result.is_success, result.text
        return result.json()["attempts"][0]

    def save(task: Payload, v: int) -> None:
        result = c.put(
            b + "/attempts/" + task["id"] + "/draft",
            headers=local.h,
            json=dict(
                payload={"transcript": "private draft"},
                expected_version=v,
                lease_generation=task["lease_generation"],
                request_id=str(uuid4()),
            ),
        )
        assert result.is_success, result.text

    task = claim(annotation)
    assert local.options("submit_annotation")[0]["id"] == task["id"]
    local.preview("submit_annotation", task["id"], 409)
    save(task, 0)
    path = local.preview("submit_annotation", task["id"])
    assert "private draft" not in c.get(path).text
    save(task, 1)
    local.confirm(path, "stale")
    local.confirm(local.preview("submit_annotation", task["id"]))
    rev = claim(review)
    assert local.options("submit_review")[0]["id"] == rev["id"]
    with local.sessions() as db:
        db.get(BatchStep, UUID(review)).allow_self_review = False
        db.commit()
    local.preview("submit_review", rev["id"], 404, decision="approve")
    with local.sessions() as db:
        db.get(BatchStep, UUID(review)).allow_self_review = True
        db.commit()
    local.confirm(
        local.preview(
            "submit_review", rev["id"], decision="return", reason="Please revise"
        )
    )
    revised = claim(annotation)
    assert revised["id"] != task["id"]
    save(revised, 0)
    path = local.preview("submit_annotation", revised["id"])
    with local.sessions() as db:
        db.get(StepAttempt, UUID(revised["id"])).lease_generation += 1
        db.commit()
    local.confirm(path, "stale")
    local.confirm(local.preview("submit_annotation", revised["id"]))
    next_review = claim(review)
    receipt = local.preview("submit_review", next_review["id"], decision="approve")
    local.confirm(receipt)
    with local.sessions() as db:
        assert db.get(StepAttempt, UUID(rev["id"])).status == "returned"
        assert db.get(StepAttempt, UUID(next_review["id"])).status == "completed"
    assert c.patch(
        url + "/steps/" + review,
        headers=h,
        json={"assignment": {"assigned_user_ids": [str(local.env["admin_id"])]}},
    ).is_success
    assert c.get(receipt).status_code == 404
