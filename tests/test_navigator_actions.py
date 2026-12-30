"""Local-only integration tests for Navigator drafts and business receipts."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from navigator_script import scripted
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_evaluations import (
    TEST_DATABASE_URL,
    _publish_eval_inputs,
    _setup_asr_eval_fixture,
)
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import clear_settings_cache
from apps.api.db.models.datasets import Dataset, DatasetVersion
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.navigator import ActionRow
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.db.models.templates import Project
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Evidence
from apps.api.services.navigator.planner import projection
from apps.api.services.navigator.registry import SHARED, TOOLS, definitions, register
from apps.api.services.navigator.tools import Result
from apps.mcp.tools import ADMIN_TOOLS, ENABLED_TOOLS, READ_ONLY_TOOLS, WRITE_TOOLS


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_WRITES_ENABLED", "true")
    monkeypatch.setenv("CEDAR_NAVIGATOR_ALLOW_MODEL", "false")
    clear_settings_cache()
    with TestClient(create_app()) as c:
        yield c
    clear_settings_cache()


def test_registration() -> None:
    assert set(SHARED) == {t.definition.name for t in READ_ONLY_TOOLS} - {
        "list_workspaces"
    }
    assert len(TOOLS) == 102
    assert (
        not WRITE_TOOLS
        and not ADMIN_TOOLS
        and [t.definition.name for t in ENABLED_TOOLS] == ["inspect_attempt"]
    )
    for name, tool in TOOLS.items():
        assert (tool.origin == "mcp_shared") == (name in SHARED)
        assert (
            projection(Result("内部文本", Evidence(), name)).model_dump_json().isascii()
        )
        with pytest.raises(ValueError):
            register([(name, replace(tool, implementation=""))])
    with pytest.raises(ValueError):
        register(definitions() * 2)


def test_confirm_once(client: TestClient) -> None:
    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    nav = base + "/navigator"
    headers = login(client)
    url = nav + "/conversations"
    path = url + "/" + client.post(url, headers=headers).json()["id"]
    assert (
        "create_project" not in client.get(nav + "/capabilities").json()["operations"]
    )

    def ask(version: int, **values: object) -> dict[str, object]:
        return dict(
            text="创建标注项目",
            version=version,
            request_id=str(uuid4()),
            language="zh-CN",
            **values,
        )

    command = {"tool": "create_project", "name": "验收项目"}
    assert (
        client.post(
            path + "/messages", headers=headers, json=ask(1, draft=command)
        ).status_code
        == 404
    )
    assert client.put(
        base + "/members/" + env["alice_id"] + "/modules",
        headers=env["admin_h"],
        json={"modules": ["projects", "datasets", "evaluations"]},
    ).is_success
    for bad in ({"name": " "}, {"name": "A" * 129}, {"commit": True}):
        assert (
            client.post(
                path + "/messages",
                headers=headers,
                json=ask(1, draft={**command, **bad}),
            ).status_code
            == 422
        )

    def preview(version: int) -> str:
        body = ask(version, draft=command)
        res = client.post(path + "/messages", headers=headers, json=body)
        assert res.status_code == 200, res.text
        data = res.json()["answer"]["evidence"]
        assert data["operation"] == command["tool"]
        assert (
            client.post(path + "/messages", headers=headers, json=body).json()
            == res.json()
        )
        return path + "/actions/" + data["action_id"]

    first = preview(1)
    assert (
        client.post(first + "/cancel", headers=headers).json()["state"] == "cancelled"
    )
    second = preview(2)
    current = preview(3)
    assert client.get(second).json()["state"] == "stale"
    assert client.get(current).json()["state"] == "pending_confirmation"
    token = client.get(current).json()["confirmation"]
    assert client.post(current + "/confirm", json=token).status_code == 403
    for change in (
        {"fingerprint": "a" * 64},
        {"execution_key": str(uuid4())},
        {"version": 20},
    ):
        assert (
            client.post(
                current + "/confirm", json={**token, **change}, headers=headers
            ).status_code
            == 409
        )
    sessions = get_session_factory(TEST_DATABASE_URL)
    with sessions() as db:
        assert not db.scalar(select(Project).where(Project.name == command["name"]))

    def confirm(_: int) -> str:
        response = client.post(current + "/confirm", headers=headers, json=token)
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "succeeded"
        return response.json()["resource_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(set(pool.map(confirm, range(3)))) == 1
    assert (
        client.post(current + "/cancel", headers=headers).json()["state"] == "succeeded"
    )
    assert client.delete(path, headers=headers).is_success
    assert client.get(current).status_code == 404
    with sessions() as db:
        assert (
            len(
                db.scalars(select(Project).where(Project.name == command["name"])).all()
            )
            == 1
        )
        row = db.get(ActionRow, UUID(current.rsplit("/", 1)[1]))
        assert row and not row.payload and row.resource_id and not row.conversation_id


def exit_after_upload(
    path: str,
    cookies: dict[str, str],
    headers: dict[str, str],
    token: dict[str, object],
) -> None:
    """Run in an isolated child process and exit before the SQL commit."""
    import os

    from apps.api.services.evaluation import runs

    def interrupt(*args: object, **kwargs: object) -> None:
        os._exit(73)

    with pytest.MonkeyPatch.context() as patch, TestClient(create_app()) as peer:
        patch.setattr(runs, "enqueue_job", interrupt)
        peer.cookies.update(cookies)
        peer.post(path + "/confirm", headers=headers, json=token)


def test_dataset_evaluation_and_rollback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    runner, model = _publish_eval_inputs(
        client, base, env["admin_h"], env["asr_tpl_id"]
    )
    headers = login(client)
    nav = base + "/navigator"
    url = nav + "/conversations"
    path = url + "/" + client.post(url, headers=headers).json()["id"]
    dataset = {
        "tool": "create_dataset",
        "folder_id": env["folder_id"],
        "template_id": env["asr_tpl_id"],
        "name": "测试集二",
    }
    evaluation = {
        "tool": "create_evaluation_run",
        "runner_version_id": runner,
        "model_version_id": model,
        "dataset_version_id": env["test_ver_id"],
        "inputs": {},
    }
    assert client.get(nav + "/options?tool=create_dataset").json()["folders"]
    options = client.get(
        nav + "/options?tool=create_evaluation_run&dataset=" + env["test_ver_id"]
    ).json()
    assert options["models"] and options["runners"] and options["datasets"]

    def prepare(version: int, command: dict[str, object], expected: int = 200) -> str:
        result = client.post(
            path + "/messages",
            headers=headers,
            json=dict(
                version=version,
                text="preview",
                request_id=str(uuid4()),
                language="en",
                draft=command,
            ),
        )
        assert result.status_code == expected, result.text
        if expected != 200:
            return ""
        return path + "/actions/" + result.json()["answer"]["evidence"]["action_id"]

    def confirm(endpoint: str) -> str:
        token = client.get(endpoint).json()["confirmation"]
        reply = client.post(endpoint + "/confirm", headers=headers, json=token)
        assert reply.status_code == 200, reply.text
        return reply.json()["state"]

    from apps.api.db.models.datasets import DatasetFolder

    with get_session_factory(TEST_DATABASE_URL)() as db:
        folder = db.get(DatasetFolder, UUID(env["folder_id"]))
        assert folder
        folder.template_id = None
        db.commit()
    prepare(1, {**dataset, "template_id": None}, 400)
    hidden = client.post(
        base + "/dataset-folders", headers=env["admin_h"], json={"name": "Hidden"}
    ).json()
    assert all(
        f["id"] != hidden["id"]
        for f in client.get(nav + "/options?tool=create_dataset").json()["folders"]
    )
    prepare(1, {**dataset, "folder_id": hidden["id"]}, 404)
    item = prepare(1, dataset)
    assert confirm(item) == "succeeded"
    ds = UUID(client.get(item).json()["resource_id"])
    prepare(2, {**evaluation, "dataset_version_id": env["train_ver_id"]}, 422)
    prepare(2, {**evaluation, "runner_version_id": str(uuid4())}, 404)
    prepare(2, {**evaluation, "dataset_version_id": str(ds)}, 404)
    prepare(2, {**evaluation, "model_version_id": None}, 422)
    from apps.api.db.models.runner import RunnerVersion

    sessions = get_session_factory(TEST_DATABASE_URL)
    for field, value, expected in (
        ("status", "draft", 409),
        ("template_id", UUID(env["other_tpl_id"]), 422),
        ("compatible_template_versions", [999], 422),
        ("resource_preset", {"bound_model_id": str(uuid4())}, 422),
        (
            "input_schema",
            {
                "type": "object",
                "required": ["batch_size"],
                "properties": {"batch_size": {"type": "integer"}},
            },
            422,
        ),
    ):
        with sessions() as db:
            rv = db.get(RunnerVersion, UUID(runner))
            assert rv
            original = getattr(rv, field)
            setattr(rv, field, value)
            db.commit()
            prepare(2, evaluation, expected)
            if field in ("status", "template_id", "compatible_template_versions"):
                assert not client.get(
                    nav
                    + "/options?tool=create_evaluation_run&dataset="
                    + env["test_ver_id"]
                ).json()["runners"]
            setattr(rv, field, original)
            db.commit()
    ev = prepare(2, evaluation)
    with sessions() as db:
        created = db.get(Dataset, ds)
        assert created and created.name == "测试集二"
        assert created.created_by == UUID(env["alice_id"])
        assert created.folder_id == UUID(env["folder_id"])
        assert created.template_id == UUID(env["asr_tpl_id"])
        assert not db.scalar(
            select(DatasetVersion).where(DatasetVersion.dataset_id == ds)
        )
        jobs = db.scalar(select(func.count()).select_from(BackgroundJob))
        assert not db.scalar(select(WorkflowAttempt))
    assert confirm(ev) == confirm(ev) == "succeeded"
    receipt = client.get(ev).json()
    assert receipt["attempt_id"] and receipt["resource_id"]
    from apps.api.services.evaluation import runs

    def failure(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Simulated failure after uploading manifest")

    from multiprocessing import get_context

    from apps.api.core.storage import get_object_storage

    interrupted = prepare(3, evaluation)
    token = client.get(interrupted).json()["confirmation"]
    worker = get_context("spawn").Process(
        target=exit_after_upload,
        args=(interrupted, dict(client.cookies), headers, token),
    )
    worker.start()
    worker.join(15)
    if worker.is_alive():
        worker.terminate()
        worker.join(5)
        pytest.fail("Isolated confirmation did not reach the injected failure")
    assert worker.exitcode == 73
    key = (
        f"workspaces/{env['ws_id']}/evaluations/{interrupted.split('/')[-1]}/input.json"
    )
    uploaded = get_object_storage().get_object(key)[0]
    assert uploaded
    assert client.get(interrupted).json()["state"] == "outcome_unknown"
    assert confirm(interrupted) == "outcome_unknown"
    assert get_object_storage().get_object(key)[0] == uploaded

    monkeypatch.setattr(runs, "enqueue_job", failure)
    failed = prepare(4, evaluation)
    assert confirm(failed) == confirm(failed) == "outcome_unknown"
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(BackgroundJob)) == jobs + 1
        assert len(db.scalars(select(WorkflowAttempt)).all()) == 1


def creation_call(text: str, feature: str, *following: str) -> dict[str, object]:
    return dict(
        tool="search_capabilities",
        creation=dict(
            feature_id=feature, request_quote=text, following=list(following)
        ),
    )


def test_recheck_and_memory(client: TestClient) -> None:
    from datetime import timedelta

    from apps.api.db.base import utcnow
    from apps.api.db.models.datasets import DatasetFolder

    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    nav = base + "/navigator"
    headers = login(client)
    threads = nav + "/conversations"
    path = threads + "/" + client.post(threads, headers=headers).json()["id"]
    module_url = base + "/members/" + env["alice_id"] + "/modules"
    assert client.put(
        module_url,
        headers=env["admin_h"],
        json={"modules": ["projects", "datasets", "evaluations"]},
    ).is_success
    sessions = get_session_factory(TEST_DATABASE_URL)
    with sessions() as db:
        folder = db.get(DatasetFolder, UUID(env["folder_id"]))
        assert folder
        folder.template_id = UUID(env["asr_tpl_id"])
        db.commit()

    def ask(v: int, text: str, **payload: object) -> dict[str, object]:
        calls = {
            1: creation_call(text, "projects.create", "datasets.create"),
            2: dict(tool="navigate_to", feature_id="datasets.create"),
        }
        with scripted(client, *([calls[v]] if v in calls else [])):
            resp = client.post(
                path + "/messages",
                headers=headers,
                json=dict(
                    text=text,
                    allow_model=v in calls,
                    version=v,
                    language="zh-CN",
                    request_id=str(uuid4()),
                    **payload,
                ),
            )
        assert resp.status_code == 200, resp.text
        return resp.json()["answer"]["evidence"]

    def prepare(v: int) -> str:
        result = ask(
            v,
            "创建数据集",
            draft=dict(
                tool="create_dataset", folder_id=env["folder_id"], name="待确认"
            ),
        )
        return path + "/actions/" + str(result["action_id"])

    def change(url: str) -> str:
        response = client.get(url)
        assert response.status_code == 200, response.text
        token = response.json()["confirmation"]
        return client.post(url + "/confirm", headers=headers, json=token).json()[
            "state"
        ]

    assert ask(1, "先创建标注项目，然后创建数据集")["remaining"] == ["create_dataset"]
    guide = ask(2, "如何创建数据集")
    assert not guide["action_id"] and not guide["operation"]
    first = prepare(3)
    assert client.get(first).json()["labels"]["template_id"] == env["asr_tpl_id"]
    with sessions() as db:
        folder = db.get(DatasetFolder, UUID(env["folder_id"]))
        assert folder
        folder.template_id = UUID(env["other_tpl_id"])
        db.commit()
    assert change(first) == "stale"
    expired = prepare(4)
    with sessions() as db:
        row = db.get(ActionRow, UUID(expired.split("/")[-1]))
        assert row
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert change(expired) == "expired"
    revoked = prepare(5)
    token = client.get(revoked).json()["confirmation"]
    assert client.put(
        module_url, headers=env["admin_h"], json={"modules": ["evaluations"]}
    ).is_success
    assert (
        client.post(revoked + "/confirm", headers=headers, json=token).status_code
        == 404
    )
    with sessions() as db:
        assert not db.scalar(select(Dataset).where(Dataset.name == "待确认"))
    notes = nav + "/memories"
    body = {
        "key": "note",
        "value": "我习惯看 WER",
        "confirmed": True,
        "importance": 90,
        "topic": "evaluations.report",
    }
    for invalid in (
        dict(body, confirmed=False),
        dict(body, value="本次优先看 WER"),
        dict(body, value="优先保存密码"),
        dict(body, importance=101),
    ):
        assert client.post(notes, headers=headers, json=invalid).status_code == 422
    saved = client.post(notes, headers=headers, json=body).json()
    assert saved["category"] == "preference" and saved["importance"] == 90
    assert client.post(notes, headers=headers, json=body).status_code == 409
    assert client.delete(
        notes + "/" + saved["id"] + "?version=1", headers=headers
    ).is_success


def test_kill_switch_and_localization(client: TestClient) -> None:
    from dataclasses import replace

    from apps.api.core.settings import AppSettings
    from apps.api.services.navigator.planner import Decision, ToolData, envelope

    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    headers = login(client)
    threads = base + "/navigator/conversations"
    url = threads + "/" + client.post(threads, headers=headers).json()["id"]

    def ask(v: int, lang: str, q: str, **kwargs: object) -> dict[str, object]:
        calls = {
            1: dict(tool="navigate_to", feature_id="projects.create"),
            2: dict(tool="search_capabilities", reason="outside_product"),
            3: creation_call(q, "datasets.create"),
            4: creation_call(q, "datasets.create"),
        }
        with scripted(client, *([calls[v]] if v in calls else [])):
            reply = client.post(
                url + "/messages",
                headers=headers,
                json=dict(
                    text=q,
                    request_id=str(uuid4()),
                    version=v,
                    language=lang,
                    allow_model=v in calls,
                    **kwargs,
                ),
            )
        assert reply.is_success
        return reply.json()["answer"]

    for decision in Decision:
        assert envelope(
            decision, ToolData(tool="search_capabilities")
        ).message.isascii()
    assert ask(1, "en", "创建标注项目")["evidence"]["decision"] == "UNAVAILABLE"
    assert ask(2, "zh-CN", "Send an email")["evidence"]["decision"] == "UNSUPPORTED"
    assert "参数" in ask(3, "en", "创建数据集")["text"]
    assert ask(4, "zh-CN", "create dataset")["text"].isascii()
    data = ask(
        5,
        "en",
        "review",
        draft={
            "tool": "create_dataset",
            "name": "Blocked",
            "folder_id": env["folder_id"],
            "template_id": env["asr_tpl_id"],
        },
    )
    action = url + "/actions/" + data["evidence"]["action_id"]
    token = client.get(action).json()["confirmation"]
    settings = AppSettings.from_env()
    config = replace(
        settings, navigator=replace(settings.navigator, writes_enabled=False)
    )
    with TestClient(create_app(config)) as disabled:
        disabled.cookies.update(client.cookies)
        assert (
            disabled.post(action + "/confirm", headers=headers, json=token).json()[
                "state"
            ]
            == "stale"
        )
        assert not disabled.get(base + "/navigator/capabilities").json()["operations"]
    assert (
        client.post(action + "/confirm", headers=headers, json=token).json()["state"]
        == "stale"
    )
    assert client.get(base + "/evaluations", headers=env["alice_h"]).is_success


def test_compound_retry_and_two_instances(client: TestClient) -> None:
    from apps.api.schemas.navigator import ActionView

    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    assert client.put(
        base + "/members/" + env["alice_id"] + "/modules",
        headers=env["admin_h"],
        json={"modules": ["projects", "datasets", "evaluations"]},
    ).is_success
    headers = login(client)
    threads = base + "/navigator/conversations"
    path = threads + "/" + client.post(threads, headers=headers).json()["id"]
    sessions = get_session_factory(TEST_DATABASE_URL)

    def send(
        version: int,
        text: str,
        draft: dict[str, object] | None = None,
        expected: int = 200,
    ) -> Evidence | None:
        body = dict(
            text=text,
            draft=draft,
            language="zh-CN",
            request_id=str(uuid4()),
            version=version,
        )
        calls = {
            1: creation_call(text, "projects.create", "datasets.create"),
            3: creation_call(text, "datasets.create"),
        }
        body["allow_model"] = version in calls
        with scripted(client, *([calls[version]] if version in calls else [])):
            response = client.post(path + "/messages", headers=headers, json=body)
        assert response.status_code == expected
        if expected != 200:
            return None
        if draft:
            changed = dict(body, draft={**draft, "name": "changed"})
            assert (
                client.post(
                    path + "/messages", headers=headers, json=changed
                ).status_code
                == 409
            )
        return Evidence.model_validate(response.json()["answer"]["evidence"])

    project = dict(tool="create_project", name="Only once")
    dataset = dict(
        tool="create_dataset",
        name="Second only",
        folder_id=env["folder_id"],
        template_id=env["asr_tpl_id"],
    )
    first = send(1, "先创建标注项目，然后创建数据集")
    assert (
        first
        and first.operation == "create_project"
        and first.remaining == ["create_dataset"]
    )
    draft = send(2, "创建标注项目", project)
    assert draft and draft.action_id and draft.remaining == first.remaining

    def race(aid: UUID, cancel: bool = False) -> ActionView:
        url = path + "/actions/" + str(aid)
        token = client.get(url).json()["confirmation"]
        with (
            TestClient(create_app()) as peer,
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            peer.cookies.update(client.cookies)
            one = pool.submit(
                client.post, url + "/confirm", headers=headers, json=token
            )
            two = pool.submit(
                peer.post,
                url + ("/cancel" if cancel else "/confirm"),
                headers=headers,
                json=None if cancel else token,
            )
            views = [ActionView.model_validate(r.result().json()) for r in (one, two)]
            assert (
                views[0] == views[1] == ActionView.model_validate(peer.get(url).json())
            )
            return views[0]

    receipt = race(draft.action_id)
    assert receipt.state == "succeeded"
    second = send(3, "创建数据集")
    assert second and second.operation == "create_dataset" and not second.remaining
    send(4, "创建数据集", {**dataset, "name": " "}, 422)
    with sessions() as db:
        created = db.get(Project, receipt.resource_id)
        assert created and created.name == project["name"]
        assert created.created_by == UUID(env["alice_id"])
        assert created.workspace_id == UUID(env["ws_id"])
        assert not db.scalar(select(Dataset).where(Dataset.name == dataset["name"]))
    retry = send(4, "创建数据集", dataset)
    assert retry and retry.action_id and race(retry.action_id).state == "succeeded"
    rejected = send(5, "创建标注项目", {**project, "name": "Text confirmation"})
    assert rejected and rejected.action_id
    send(6, "确认，执行吧")
    assert (
        client.get(path + "/actions/" + str(rejected.action_id)).json()["state"]
        == "stale"
    )
    pending = send(7, "创建标注项目", {**project, "name": "Race"})
    assert pending and pending.action_id
    final = race(pending.action_id, cancel=True)
    assert final.state in ("cancelled", "succeeded")
    with sessions() as db:
        assert (
            len(
                db.scalars(select(Project).where(Project.name == project["name"])).all()
            )
            == 1
        )
        assert (
            len(
                db.scalars(select(Dataset).where(Dataset.name == dataset["name"])).all()
            )
            == 1
        )
        assert not db.scalar(select(Project).where(Project.name == "Text confirmation"))
        assert len(
            db.scalars(select(Project).where(Project.name == "Race")).all()
        ) == int(final.state == "succeeded")


def test_tool_decision_contract() -> None:
    from pydantic import ValidationError

    from apps.api.schemas.navigator_tools import Decision, ToolData, ToolResult
    from apps.api.services.navigator.planner import envelope

    for name in TOOLS:
        for decision in Decision:
            expected = envelope(decision, ToolData(tool=name))
            for label in ("敏感原文", "private error"):
                result = projection(
                    Result(label, Evidence(decision=decision.value), name)
                )
                assert result == expected
                assert (
                    label not in result.model_dump_json() and result.message.isascii()
                )
    with pytest.raises(ValidationError):
        ToolResult(
            code=Decision.READY,
            message="Ready",
            data=ToolData(tool="search_projects", refs=["原始名称"]),
        )


def test_disabled_model_never_guesses_an_operation(client: TestClient) -> None:
    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    assert client.put(
        base + "/members/" + env["alice_id"] + "/modules",
        headers=env["admin_h"],
        json={"modules": ["projects", "datasets", "evaluations"]},
    ).is_success
    headers = login(client)
    threads = base + "/navigator/conversations"
    path = threads + "/" + client.post(threads, headers=headers).json()["id"]
    cases = (
        "帮我建个标注项目",
        "make a project",
        "新建一个数据集",
        "set up a dataset",
        "跑一次评测",
        "launch an evaluation",
        "怎么创建标注项目",
        "how do I create a dataset",
        "帮我创建批次",
        "freeze the dataset",
        "重跑评估",
        "retry failed node",
        "添加成员",
        "send an email",
        "删除全部任务",
    )
    for version, text in enumerate(cases, 1):
        language = "zh-CN" if text.isascii() else "en"
        body = dict(
            text=text, request_id=str(uuid4()), language=language, version=version
        )
        if version == 1:
            assert (
                client.post(
                    path + "/messages", headers=headers, json={**body, "language": "xx"}
                ).status_code
                == 422
            )
        res = client.post(path + "/messages", headers=headers, json=body)
        assert res.is_success
        answer = res.json()["answer"]
        assert answer["text"].isascii() == text.isascii()
        assert answer["language"] != language
        ev = Evidence.model_validate(answer["evidence"])
        assert not ev.action_id and not ev.operation and not ev.features
        assert not ev.generated and ev.decision == "UNAVAILABLE"
        assert res.json()["fallback"] == "model_disabled"
    with get_session_factory(TEST_DATABASE_URL)() as db:
        assert not db.scalar(select(ActionRow))


def test_web_and_chat_create_same_business_data(client: TestClient) -> None:
    """Compare independent creations against the original Web routes with the same authenticated actor."""
    import json

    from apps.api.core.storage import get_object_storage
    from apps.api.db.models.datasets import DatasetFolder
    from apps.api.db.models.evaluation import EvaluationTask
    from apps.api.schemas.navigator import ActionView

    env = _setup_asr_eval_fixture(client)
    base = f"/api/workspaces/{env['ws_id']}"
    assert client.put(
        base + "/members/" + env["alice_id"] + "/modules",
        headers=env["admin_h"],
        json={"modules": ["projects", "datasets", "evaluations"]},
    ).is_success
    runner, model = _publish_eval_inputs(
        client, base, env["admin_h"], env["asr_tpl_id"]
    )
    headers = login(client)
    conversations = base + "/navigator/conversations"
    sessions = get_session_factory(TEST_DATABASE_URL)
    with sessions() as db:
        folder = db.get(DatasetFolder, UUID(env["folder_id"]))
        assert folder
        folder.template_id = UUID(env["asr_tpl_id"])
        db.commit()
    cases: list[tuple[str, str, dict[str, object]]] = [
        (
            "projects",
            "create_project",
            {"name": "同名 Project", "description": "项目 A"},
        ),
        (
            "datasets",
            "create_dataset",
            {
                "folder_id": env["folder_id"],
                "name": "Speech Benchmark",
                "language": "zh-CN",
                "description": "样例 B",
            },
        ),
        (
            "evaluations",
            "create_evaluation_run",
            {
                "dataset_version_id": env["test_ver_id"],
                "model_version_id": model,
                "runner_version_id": runner,
                "inputs": {},
            },
        ),
    ]
    for endpoint, tool, body in cases:
        direct = client.post(base + "/" + endpoint, headers=headers, json=body)
        assert direct.is_success
        direct_id = UUID(direct.json()["id"])
        path = (
            conversations
            + "/"
            + client.post(conversations, headers=headers).json()["id"]
        )
        preview = client.post(
            path + "/messages",
            headers=headers,
            json={
                "version": 1,
                "language": "en",
                "text": "Review",
                "request_id": str(uuid4()),
                "draft": {"tool": tool, **body},
            },
        )
        assert preview.is_success
        action = path + "/actions/" + preview.json()["answer"]["evidence"]["action_id"]
        token = client.get(action).json()["confirmation"]
        receipt = ActionView.model_validate(
            client.post(action + "/confirm", headers=headers, json=token).json()
        )
        assert (
            receipt.state == "succeeded"
            and receipt.resource_id
            and receipt.resource_id != direct_id
        )
        ids = (direct_id, receipt.resource_id)
        with sessions() as db:
            if endpoint == "projects":
                rows = db.execute(
                    select(
                        Project.workspace_id,
                        Project.name,
                        Project.description,
                        Project.created_by,
                    ).where(Project.id.in_(ids))
                ).all()
                assert len(rows) == 2 and rows[0] == rows[1]
            elif endpoint == "datasets":
                rows = db.execute(
                    select(
                        Dataset.workspace_id,
                        Dataset.folder_id,
                        Dataset.template_id,
                        Dataset.name,
                        Dataset.language,
                        Dataset.description,
                        Dataset.created_by,
                    ).where(Dataset.id.in_(ids))
                ).all()
                assert len(rows) == 2 and rows[0] == rows[1]
                assert (
                    rows[0].template_id == UUID(env["asr_tpl_id"])
                    and rows[0].language == "zh-CN"
                )
                assert not db.scalar(
                    select(DatasetVersion).where(DatasetVersion.dataset_id.in_(ids))
                )
            else:
                snapshots = []
                manifests = []
                for key in ids:
                    task = db.get(EvaluationTask, key)
                    assert (
                        task
                        and task.status == "queued"
                        and task.requested_by == UUID(env["alice_id"])
                    )
                    snapshots.append(
                        {
                            k: v
                            for k, v in task.request_snapshot.items()
                            if k != "requested_at"
                        }
                    )
                    data = json.loads(
                        get_object_storage().get_object(
                            f"workspaces/{env['ws_id']}/evaluations/{key}/input.json"
                        )[0]
                    )
                    assert data.pop("run_id") == str(key) and len(data["samples"]) == 2
                    manifests.append(data)
                assert snapshots[0] == snapshots[1] and manifests[0] == manifests[1]
                assert (
                    len(
                        db.scalars(
                            select(WorkflowAttempt).where(
                                WorkflowAttempt.task_id.in_(ids)
                            )
                        ).all()
                    )
                    == 2
                )
