from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from navigator_script import scripted
from test_evaluations import TEST_DATABASE_URL, _setup_asr_eval_fixture
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import enable_navigator as enable_navigator
from test_navigator import login

from apps.api.db.models.datasets import Dataset
from apps.api.db.models.jobs import BackgroundJob
from apps.api.db.models.templates import Project
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.schemas.navigator import Message
from apps.api.services.jobs.enqueue import workspace_scope_key


def test_readonly_resource_search() -> None:
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        ws = UUID(env["ws_id"])
        base = f"/api/workspaces/{ws}"
        headers = login(client)
        url = base + "/navigator/conversations"
        path = url + "/" + client.post(url, headers=headers).json()["id"]
        with get_session_factory(TEST_DATABASE_URL)() as db:
            for i in range(13):
                db.add(
                    Dataset(
                        name=f"zznavfixture-{i//2}",
                        workspace_id=ws,
                        folder_id=UUID(env["folder_id"]),
                        template_id=UUID(env["asr_tpl_id"]),
                    )
                )
            hidden = Project(name="hidden", workspace_id=ws)
            db.add(hidden)
            job = BackgroundJob(
                scope_key=workspace_scope_key(ws),
                task_name="fixture",
                idempotency_key="job",
                subject_type="test",
                subject_id="internal",
                status="failed",
                last_error_summary="sensitive",
            )
            db.add(job)
            db.commit()
            job_id = job.id
            dataset = db.get(Dataset, UUID(env["dataset_id"]))
            assert dataset
            dataset_number = f"#{dataset.display_id}"
            job_number = f"#{job.display_id}"
            hidden_number = f"#{hidden.display_id}"
        version = 1

        absent_job = uuid4()
        calls = {
            1: dict(tool="search_datasets", keyword="zznavfixture"),
            3: dict(tool="search_datasets", keyword="zznavfixture-6"),
            4: dict(tool="search_datasets", purpose="test"),
            5: dict(tool="search_projects", keyword="hidden"),
            6: dict(tool="inspect_background_job", failed=True),
            7: dict(tool="list_my_tasks", task_status="reserved"),
            8: dict(tool="get_dataset_version"),
            9: dict(tool="inspect_background_job", keyword=str(job_id)),
            10: dict(tool="inspect_background_job", keyword=str(absent_job)),
            11: dict(tool="inspect_background_job", keyword="not-an-id"),
            12: dict(tool="inspect_background_job", keyword=job_number),
            13: dict(tool="search_projects", keyword=hidden_number),
            14: dict(tool="search_datasets", keyword=dataset_number),
        }

        def ask(text: str, **extra: object) -> Message:
            nonlocal version
            with scripted(client, *([calls[version]] if version in calls else [])):
                res = client.post(
                    path + "/messages",
                    headers=headers,
                    json={
                        "text": text,
                        "allow_model": version in calls,
                        "version": version,
                        "language": "zh-CN",
                        "request_id": str(uuid4()),
                        **extra,
                    },
                )
            assert res.status_code == 200, res.text
            version += 1
            assert "sensitive" not in res.text
            return Message.model_validate(res.json()["answer"])

        first = ask("查找数据集 zznavfixture")
        assert len(first.evidence.resources) == 10 and first.evidence.more
        second = ask("下一页", choice=str(first.id), next_page=True)
        assert len(second.evidence.resources) == 3 and not second.evidence.more
        assert len({r.id for r in first.evidence.resources + second.evidence.resources}) == 13
        assert len(ask("查找数据集 zznavfixture-6").evidence.resources) == 1
        assert ask("列出测试数据集").evidence.resources[0].id == UUID(env["test_ver_id"])
        assert not ask("查找项目 hidden").evidence.resources
        assert ask("失败的后台任务").evidence.resources[0].id == job_id
        assert not ask("我的预留任务").evidence.resources
        attached = ask("当前版本有多少条样本", page={"page": "datasets", "version_id": env["test_ver_id"]})
        assert attached.evidence.resources[0].id == UUID(env["test_ver_id"])
        selected = ask(f"查询作业 {job_id}").evidence
        assert [r.id for r in selected.resources] == [job_id]
        assert selected.search and selected.search.job_id == job_id
        assert not ask(f"查询作业 {absent_job}").evidence.resources
        assert not ask("查询作业 not-an-id").evidence.resources
        numbered = ask(f"查询作业 {job_number}").evidence.resources
        assert [(r.id, r.label) for r in numbered] == [(job_id, job_number)]
        assert not ask(f"查找项目 {hidden_number}").evidence.resources
        versions = ask(f"查找数据集 {dataset_number}").evidence.resources
        assert versions and all(v.dataset_display_id == dataset.display_id for v in versions)
        assert all(v.display_id for v in versions)
        for page, error in [("datasets", 404), ("tasks", 422)]:
            invalid = client.post(
                path + "/messages",
                headers=headers,
                json={
                    "text": "当前版本",
                    "version": version,
                    "language": "zh-CN",
                    "request_id": str(uuid4()),
                    "page": {"page": page, "version_id": str(uuid4())},
                },
            )
            assert invalid.status_code == error
        assert (
            client.post(
                path + "/messages",
                headers=headers,
                json={
                    "text": "下一页",
                    "version": version,
                    "language": "zh-CN",
                    "request_id": str(uuid4()),
                    "choice": str(uuid4()),
                    "next_page": True,
                },
            ).status_code
            == 404
        )
        assert (
            client.delete(
                base + f"/dataset-folders/{env['folder_id']}/members/{env['alice_id']}",
                headers=env["admin_h"],
            ).status_code
            == 200
        )
        assert "zznavfixture" not in client.get(path + "/messages").text
        with get_session_factory(TEST_DATABASE_URL)() as db:
            assert db.get(BackgroundJob, job_id).status == "failed"


def test_final_actions(monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    from sqlalchemy import select

    from apps.api.core.settings import clear_settings_cache
    from apps.api.db.models.access import WorkspaceMember

    monkeypatch.setenv("CEDAR_NAVIGATOR_QUERIES_PER_MINUTE", "150")
    clear_settings_cache()
    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        ws = UUID(env["ws_id"])
        with get_session_factory(TEST_DATABASE_URL)() as db:
            member = db.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws, WorkspaceMember.user_id == UUID(env["alice_id"])
                )
            )
            assert member
            member.is_workspace_admin = True
            db.commit()
        headers = login(client)
        url = f"/api/workspaces/{ws}/navigator/conversations"
        corpus = Path(__file__).parent / "fixtures/navigator/acceptance-v1.tsv"
        # Alias search remains available only through the explicit product directory.
        for line in corpus.read_text().splitlines():
            target, *questions = line.split("\t")
            for i, question in enumerate(questions):
                res = client.get(
                    url.removesuffix("/conversations") + "/features",
                    params={"q": question, "language": "en" if i < 2 else "zh-CN", "page": "tasks"},
                    headers=headers,
                )
                assert res.is_success and res.json()[0]["id"] == target, question


def test_topics_and_actual_capacity() -> None:
    from sqlalchemy import select

    from apps.api.db.models.access import WorkspaceMember

    with TestClient(create_app()) as client:
        env = _setup_asr_eval_fixture(client)
        headers = login(client)
        ws = UUID(env["ws_id"])
        nav = f"/api/workspaces/{ws}/navigator"
        url = nav + "/memories"
        language = {"key": "language", "value": "en", "confirmed": True}
        assert client.post(url, json=dict(language, topic="acl.members"), headers=headers).status_code == 404
        assert client.post(url, json=language, headers=headers).is_success
        assert client.post(
            url, json=dict(language, topic="evaluations.create", value="zh-CN"), headers=headers
        ).is_success
        threads = nav + "/conversations"
        path = threads + "/" + client.post(threads, headers=headers).json()["id"]

        def title(query: str, version: int) -> str:
            with scripted(
                client,
                dict(
                    tool="navigate_to", feature_id=["evaluations.create", "evaluations.report"][version - 1]
                ),
            ):
                reply = client.post(
                    path + "/messages",
                    headers=headers,
                    json={
                        "version": version,
                        "request_id": str(uuid4()),
                        "text": query,
                        "language": "en",
                        "allow_model": True,
                    },
                )
            return Message.model_validate(reply.json()["answer"]).evidence.features[0].title

        assert title("发起评估", 1) == "发起评估"
        assert title("Evaluation report", 2) == "Evaluation report"
        with get_session_factory(TEST_DATABASE_URL)() as db:
            member = db.scalar(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws, WorkspaceMember.user_id == UUID(env["alice_id"])
                )
            )
            assert member
            member.is_workspace_admin = True
            db.commit()
        caps = client.get(nav + "/capabilities").json()
        rows = [
            {"key": key, "value": values[0], "confirmed": True, "topic": topic}
            for topic in caps["topics"]
            for key, values in caps["preferences"].items()
            if (topic, key) != ("evaluations.create", "language")
        ]
        for row in rows[:98]:
            assert client.post(url, headers=headers, json=row).is_success
        assert client.post(url, headers=headers, json=rows[98]).status_code == 409
        all_saved = client.get(url).json()
        assert len(all_saved) == 100
        versions = {item["id"]: item["version"] for item in all_saved}
        assert (
            client.post(
                url + "/clear", headers=headers, json={"versions": versions, "confirmed": True}
            ).status_code
            == 204
        )
        assert not client.get(url).json()
