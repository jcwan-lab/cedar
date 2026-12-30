"""Exercise the 28 local Web adapters through the same preview and review APIs as the drawer."""

from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from test_navigator_controlled import Local, local as isolated_fixture
from test_evaluations import (
    clean_eval_db as clean_eval_db,
    ASR_WORKFLOW_TEMPLATE_SPEC,
    PINNED_MODEL_IMG,
)
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.templates import Batch, TemplateVersion
from apps.api.db.models.workflow import BatchStep, StepAttempt
from apps.api.db.models.datasets import (
    Dataset,
    DatasetMember,
    ExportRecord,
    ProjectExportTask,
    DatasetFolder,
)
from apps.api.db.models.navigator import ActionRow
from apps.api.services.navigator import web_forms
from apps.api.services.datasets import reviews, regression
from packages.contracts.templates import BUILTIN_DIALOGUE_VERSION_V1_ID


local = isolated_fixture


def grant(local: Local) -> None:
    res = local.client.put(
        local.base + "/members/" + local.env["alice_id"] + "/modules",
        headers=local.admin,
        json={
            "modules": [
                "datasets",
                "templates",
                "runners",
                "evaluations",
                "projects",
                "exports",
            ]
        },
    )
    assert res.is_success, res.text


def run(local: Local, tool: str, key: str, **params: object) -> str:
    assert key in {o["id"] for o in local.options(tool)}, tool
    path = local.preview(tool, key, params=params)
    before = local.client.get(path).json()
    assert (
        before["state"] == "pending_confirmation"
        and before["parameters"]["target_id"] == key
    ), (tool, before)
    out = local.confirm(path)
    assert out["parameters"] is None
    if tool in ("create_project_export", "migrate_project_data", "create_export"):
        with local.sessions() as db:
            model = ExportRecord if tool == "create_export" else ProjectExportTask
            assert out["labels"]["job_id"] == str(
                db.get(model, UUID(out["resource_id"])).job_id
            )
    return out["resource_id"]


def test_templates_and_versions(local: Local) -> None:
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
    template = run(
        local, "create_template", local.env["ws_id"], name="Test template", **fields
    )
    version = run(local, "create_template_version", template)
    assert run(local, "update_template_version", version, **fields) == version
    runner = local.client.post(
        local.base + "/runners", headers=local.admin, json={"name": "Test Runner"}
    ).json()["id"]
    rv = dict(
        template_id=local.env["asr_tpl_id"],
        compatible_template_versions=[1],
        workflow_template_name="synthetic-workflow",
        workflow_template_spec=ASR_WORKFLOW_TEMPLATE_SPEC,
    )
    vid = run(local, "create_runner_version", runner, **rv)
    assert (
        run(local, "update_runner_version", vid, resource_preset={"cpu": "1"}, **rv)
        == vid
    )
    model = local.client.post(
        local.base + "/models", headers=local.admin, json={"name": "Test model"}
    ).json()["id"]
    run(
        local,
        "create_model_version",
        model,
        version_label="v1",
        source_type="container_image",
        image_digest=PINNED_MODEL_IMG,
    )


def admin(local: Local, enabled: bool) -> None:
    with local.sessions() as db:
        m = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.user_id == UUID(local.env["alice_id"]),
                WorkspaceMember.workspace_id == UUID(local.env["ws_id"]),
            )
        )
        assert m
        m.is_workspace_admin = enabled
        db.commit()


def test_folder_admin(local: Local) -> None:
    ws = local.env["ws_id"]
    local.preview("create_folder", ws, 404, params={"name": "Denied"})
    admin(local, True)
    parent = run(local, "create_folder", ws, name="Parent")
    child = run(local, "create_folder", ws, name="Child")
    run(local, "update_folder", child, name="Edited")
    run(local, "move_folder", child, new_parent_id=parent)
    path = local.preview("update_folder", child, params={"name": "Denied"})
    token = local.client.get(path).json()["confirmation"]
    admin(local, False)
    assert (
        local.client.post(path + "/confirm", headers=local.h, json=token).status_code
        == 404
    )
    with local.sessions() as db:
        row = db.get(DatasetFolder, UUID(child))
        assert row and row.name == "Edited" and str(row.parent_id) == parent


def test_dataset_edits(local: Local) -> None:
    ds = local.env["dataset_id"]
    run(local, "update_dataset", ds, description="Checked")
    run(local, "derive_dataset_draft", ds)
    with local.sessions() as db:
        member = db.scalar(
            select(DatasetMember).where(DatasetMember.dataset_id == UUID(ds))
        )
        assert member
        sample, baseline = str(member.source_item_id), str(member.accepted_revision_id)
    params = dict(
        source_item_id=sample,
        baseline_revision_id=baseline,
        payload={"transcript": "Synthetic update"},
        expected_version=0,
    )
    run(local, "save_item_draft", ds, **params)
    local.preview("save_item_draft", ds, 409, params=params)
    with local.sessions() as db:
        draft = reviews.changed_answers(db, UUID(ds), [UUID(sample)])[0].draft
        batch = db.scalar(
            select(Batch).where(Batch.workspace_id == UUID(local.env["ws_id"]))
        )
        assert batch
        vote = dict(
            source_item_id=sample, draft_version_id=str(draft.id), approved=True
        )
        batch_id = str(batch.id)
    steps = local.client.get(
        local.base + f"/batches/{batch_id}/steps", headers=local.admin
    ).json()
    assert local.client.patch(
        local.base + f"/batches/{batch_id}/steps/" + steps[-1]["id"],
        headers=local.admin,
        json={"assignment": {"assigned_user_ids": [local.env["alice_id"]]}},
    ).is_success
    local.preview("review_dataset_draft", ds, 404, params=vote)
    with local.sessions() as db:
        regression.save_dataset_item_draft(
            db,
            workspace_id=UUID(local.env["ws_id"]),
            user_id=UUID(str(local.env["admin_id"])),
            dataset_id=UUID(ds),
            source_item_id=UUID(sample),
            payload={"transcript": "New example"},
            expected_version=1,
            request_id=str(uuid4()),
        )
        vote["draft_version_id"] = str(
            reviews.changed_answers(db, UUID(ds), [UUID(sample)])[0].draft.id
        )
    run(local, "review_dataset_draft", ds, **vote)


def test_export_records_only(local: Local) -> None:
    grant(local)
    project = local.options("create_project_export")[0]["id"]
    first = run(local, "create_project_export", project)
    second = run(
        local,
        "migrate_project_data",
        project,
        target_dataset_id=local.env["dataset_id"],
        status="accepted",
    )
    train = run(local, "create_export", local.env["train_ver_id"])
    local.preview("create_export", local.env["test_ver_id"], 404, params={})
    with local.sessions() as db:
        assert db.get(ProjectExportTask, UUID(first)).mode == "download"
        assert db.get(ProjectExportTask, UUID(second)).mode == "migrate"
        assert (
            str(db.get(ExportRecord, UUID(train)).dataset_version_id)
            == local.env["train_ver_id"]
        )


def test_ephemeral_and_stale(local: Local) -> None:
    ds = local.env["dataset_id"]
    path = local.preview("update_dataset", ds, params={"description": "private data"})
    token = local.client.get(path).json()["confirmation"]
    with local.sessions() as db:
        row = db.get(ActionRow, UUID(path.split("/")[-1]))
        assert row and set(row.payload) == {"digest"}
        web_forms.discard(row.session_id, row.id)
    local.confirm(path, "stale", token)
    path = local.preview("update_dataset", ds, params={"description": "stale"})
    run(local, "update_dataset", ds, description="current")
    local.confirm(path, "stale")
    with local.sessions() as db:
        assert db.get(Dataset, UUID(ds)).description == "current"
    local.preview("update_dataset", str(uuid4()), 404, params={"description": "other"})
    local.preview("update_dataset", ds, 422, params={"actor_id": str(uuid4())})
    local.preview("configure_batch_steps", str(uuid4()), 422, params={"steps": []})


def batch(local: Local, dialogue: bool = False, acceptance: bool = False) -> str:
    grant(local)
    project = local.options("create_project_export")[0]["id"]
    with local.sessions() as db:
        tpl = db.scalar(
            select(TemplateVersion.id).where(
                TemplateVersion.template_id == UUID(local.env["asr_tpl_id"])
            )
        )
    res = local.client.post(
        local.base + "/projects/" + project + "/batches",
        headers=local.admin,
        json={
            "name": "Dialogue" if dialogue else "Sample",
            "template_version_id": str(
                BUILTIN_DIALOGUE_VERSION_V1_ID if dialogue else tpl
            ),
        },
    )
    assert res.is_success, res.text
    key = res.json()["id"]
    run(
        local,
        "configure_batch_steps",
        key,
        steps=[
            dict(
                name="Label",
                kind="annotate",
                assigned_user_ids=[local.env["alice_id"]],
                claim_mode="batch_reserve",
            )
        ]
        + (
            [
                dict(
                    name="Accept",
                    kind="acceptance",
                    assigned_user_ids=[local.env["alice_id"]],
                    allow_self_review=True,
                )
            ]
            if acceptance
            else []
        ),
    )
    return key


def test_imports(local: Local) -> None:
    key = batch(local)
    run(
        local,
        "import_preannotations",
        key,
        file_format="csv",
        sample_key_field="k",
        content="k,a,t\n1,test.wav,hello\n",
        input_mapping={"audio_name": "a"},
        annotation_mapping={"transcript": "t"},
    )
    dialogue = batch(local, True)
    run(
        local,
        "import_dialogue_package",
        dialogue,
        mode="openai_jsonl",
        content='{"messages":[{"role":"user","content":"Hi"},{"role":"assistant","content":"Hello"}]}',
    )


def test_assignment_and_lease(local: Local) -> None:
    key = batch(local)
    with local.sessions() as db:
        step = str(
            db.scalar(select(BatchStep.id).where(BatchStep.batch_id == UUID(key)))
        )
    run(local, "update_batch_step", step, lease_seconds=600)
    samples = [
        dict(stable_sample_key=f"sample-{i}", input_payload={"audio_name": f"{i}.wav"})
        for i in range(4)
    ]
    local.preview(
        "import_batch_samples", key, 409, params={"samples": [samples[0]] * 2}
    )
    run(local, "import_batch_samples", key, samples=samples)
    ready = local.options("assign_attempt")[0]["id"]
    local.preview("assign_attempt", ready, 404, params={"user_id": str(uuid4())})
    run(local, "assign_attempt", ready, user_id=local.env["alice_id"])
    reserved = run(local, "claim_task", step, count=3)
    run(local, "open_reserved", reserved)
    with local.sessions() as db:
        task = db.get(StepAttempt, UUID(reserved))
        assert task and str(task.lease_holder_id) == local.env["alice_id"]
        lease = task.lease_generation
    assert local.options("save_attempt_draft")[0]["lease"] == {
        "lease_generation": lease,
        "expected_version": 0,
    }
    run(
        local,
        "save_attempt_draft",
        reserved,
        lease_generation=lease,
        expected_version=0,
        payload={"transcript": "Synthetic"},
    )
    assert local.options("save_attempt_draft")[0]["lease"] == {
        "lease_generation": lease,
        "expected_version": 1,
    }
    stale = local.preview("release_claims", step, params={})
    run(local, "skip_attempt", reserved, lease_generation=lease, reason="Skipped")
    local.confirm(stale, "stale")
    run(local, "release_claims", step)
    assert not local.options("open_reserved")
    work = local.options("cancel_work_item")[0]["id"]
    run(local, "cancel_work_item", work, reason="Cancelled")
    local.preview("cancel_work_item", work, 404, params={"reason": "Duplicate"})


def test_every_form_has_a_translated_capability(local: Local) -> None:
    from apps.api.services.navigator.registry import FORMS
    from apps.api.services.navigator.catalog import documents
    from apps.api.services.navigator.planner import FEATURES
    from apps.api.services.navigator.actions import DRAFT
    from pydantic import ValidationError

    assert len(FORMS) == 28
    admin(local, True)
    enabled = local.client.get(local.nav + "/capabilities").json()["operations"]
    assert set(FORMS) <= set(enabled)
    for name, spec in FORMS.items():
        for language in ("en", "zh-CN"):
            title = next(
                d.feature.title
                for d in documents(language)
                if d.feature.id == spec.feature
            )
            assert title and FEATURES[spec.feature] == name
        options = local.client.get(local.nav + "/options?tool=" + name)
        assert options.is_success, name
        fields = options.json()["fields"]
        assert len({f["name"] for f in fields}) == len(fields)
        assert not {
            "media_assets",
            "preview_only",
            "execution_key",
            "actor_user_id",
            "request_id",
        }.intersection(f["name"] for f in fields)
        for invalid in (None, {"actor_user_id": str(uuid4())}):
            with pytest.raises(ValidationError):
                DRAFT.validate_python(
                    dict(tool=name, target_id=uuid4(), params=invalid)
                )


def test_stale_template_and_import(local: Local) -> None:
    key = run(local, "create_template", local.env["ws_id"], name="Versioned")
    path = local.preview("create_template_version", key, params={})
    run(local, "create_template_version", key)
    local.confirm(path, "stale")
    target = batch(local)
    local.preview(
        "configure_batch_steps",
        target,
        409,
        params={
            "steps": [
                dict(
                    name="Label",
                    kind="annotate",
                    assigned_user_ids=[local.env["alice_id"]],
                )
            ]
        },
    )
    data = [dict(stable_sample_key="first", input_payload={"audio_name": "one.wav"})]
    run(local, "import_batch_samples", target, samples=data)
    local.preview("import_batch_samples", target, 409, params={"samples": data})
    project = local.options("create_project_export")[0]["id"]
    local.preview(
        "migrate_project_data",
        project,
        409,
        params=dict(batch_id=target, target_dataset_id=local.env["dataset_id"]),
    )
    with local.sessions() as db:
        assert db.scalar(select(ProjectExportTask.id)) is None


def test_competing_confirm_and_denied_export(local: Local) -> None:
    from concurrent.futures import ThreadPoolExecutor

    assert (
        "create_export"
        not in local.client.get(local.nav + "/capabilities").json()["operations"]
    )
    local.preview("create_export", local.env["train_ver_id"], 404, params={})
    grant(local)
    path = local.preview(
        "create_export", local.env["train_ver_id"], params={"recipe_name": "race"}
    )
    approval = local.client.get(path).json()["confirmation"]

    def confirm(_: int) -> str:
        response = local.client.post(path + "/confirm", headers=local.h, json=approval)
        assert response.json()["state"] == "succeeded"
        return response.json()["resource_id"]

    with ThreadPoolExecutor(2) as workers:
        first, second = workers.map(confirm, (1, 2))
    assert first == second
    with local.sessions() as db:
        rows = list(
            db.scalars(select(ExportRecord).where(ExportRecord.recipe_name == "race"))
        )
        assert len(rows) == 1 and rows[0].job_id
    assert local.client.put(
        local.base + "/members/" + local.env["alice_id"] + "/modules",
        headers=local.admin,
        json={"modules": ["exports"]},
    ).is_success
    assert local.client.get(path).status_code == 404
    assert (
        local.client.get(local.nav + "/options?tool=create_export").status_code == 404
    )


def test_every_structured_entry_opens_only_its_form(local: Local) -> None:
    from apps.api.services.navigator.registry import FORMS, WRITES

    admin(local, True)
    pages = {WRITES[name].value for name in FORMS}
    threads = local.nav + "/conversations"
    visible = set()
    for module in sorted(pages):
        page = dict(page=module, schema_version=2, revision=str(uuid4()))
        r = local.client.post(
            local.nav + "/capabilities/resolve",
            headers=local.h,
            json=dict(page=page, language="zh-CN"),
        )
        assert r.is_success, r.text
        items = r.json()
        assert len(items["quick_actions"]) <= 3
        for item in items["quick_actions"] + items["more_actions"]:
            tool = next((k for k, v in FORMS.items() if v.feature == item["key"]), None)
            if not tool:
                continue
            assert (
                item["kind"] == "prepare"
                and tool not in visible
                and WRITES[tool].value == module
            )
            visible.add(tool)
            path = (
                threads + "/" + local.client.post(threads, headers=local.h).json()["id"]
            )
            response = local.client.post(
                path + "/messages",
                headers=local.h,
                json=dict(
                    request_id=str(uuid4()),
                    version=1,
                    page=page,
                    language="zh-CN",
                    text=item["label"],
                    quick=dict(key=item["key"], revision=page["revision"]),
                ),
            )
            assert response.is_success, response.text
            result = response.json()["answer"]["evidence"]
            assert result["operation"] == tool and not result["action_id"]
    assert visible == set(FORMS)
    with local.sessions() as db:
        assert db.scalar(select(ActionRow.id)) is None


def test_move_cannot_expand_inherited_access(local: Local) -> None:
    from test_evaluations import ALICE_TEST_PASSWORD
    from apps.api.db.models.datasets import DatasetFolderMember

    ws = local.env["ws_id"]
    admin(local, True)
    parent = run(local, "create_folder", ws, name="Restricted")
    child = run(local, "create_folder", ws, name="Leaf", parent_id=parent)
    local.preview("move_folder", parent, 409, params={"new_parent_id": child})
    path = local.preview("move_folder", child, params={"new_parent_id": None})
    other = local.client.post(
        "/api/admin/users",
        headers=local.admin,
        json=dict(username="reader", password=ALICE_TEST_PASSWORD),
    ).json()["id"]
    assert local.client.put(
        local.base + "/members",
        headers=local.admin,
        json=dict(user_id=other, is_workspace_admin=False),
    ).is_success
    with local.sessions() as db:
        # Simulate revocation of the parent while the direct child grant remains.
        db.add(
            DatasetFolderMember(
                workspace_id=UUID(ws), folder_id=UUID(child), user_id=UUID(other)
            )
        )
        db.commit()
    local.confirm(path, "stale")
    local.preview("move_folder", child, 409, params={"new_parent_id": None})
    with local.sessions() as db:
        db.add(
            DatasetFolderMember(
                workspace_id=UUID(ws), folder_id=UUID(parent), user_id=UUID(other)
            )
        )
        db.commit()
    local.preview(
        "update_dataset", local.env["dataset_id"], 409, params={"folder_id": child}
    )
    with local.sessions() as db:
        assert db.get(DatasetFolder, UUID(child)).parent_id == UUID(parent)


def test_acceptance_and_expired_lease(local: Local) -> None:
    from datetime import timedelta
    from apps.api.db.base import utcnow
    from apps.api.db.models.workflow import WorkItem

    key = batch(local, acceptance=True)
    with local.sessions() as db:
        steps = list(
            db.scalars(
                select(BatchStep)
                .where(BatchStep.batch_id == UUID(key))
                .order_by(BatchStep.step_order)
            )
        )
        first, last = [str(step.id) for step in steps]
    run(
        local,
        "import_batch_samples",
        key,
        samples=[
            dict(stable_sample_key=f"new-{i}", input_payload={"audio_name": "a.wav"})
            for i in range(2)
        ],
    )
    reserved = run(local, "claim_task", first, count=2)
    path = local.preview("open_reserved", reserved, params={})
    with local.sessions() as db:
        assert db.get(StepAttempt, UUID(reserved)).lease_holder_id is None
    local.confirm(path)
    with local.sessions() as db:
        task = db.get(StepAttempt, UUID(reserved))
        generation = task.lease_generation
        item = task.work_item_id
    run(
        local,
        "save_attempt_draft",
        reserved,
        lease_generation=generation,
        payload={"transcript": "Synthetic"},
        expected_version=0,
    )
    local.confirm(local.preview("submit_annotation", reserved))
    accepted = run(local, "claim_task", last)
    local.confirm(local.preview("submit_review", accepted, decision="approve"))
    remaining = local.options("open_reserved")[0]["id"]
    run(local, "open_reserved", remaining)
    with local.sessions() as db:
        assert db.get(WorkItem, item).lifecycle == "completed"
        lease = db.get(StepAttempt, UUID(remaining)).lease_generation
    path = local.preview("skip_attempt", remaining, params={"lease_generation": lease})
    with local.sessions() as db:
        db.get(StepAttempt, UUID(remaining)).lease_expires_at = utcnow() - timedelta(
            seconds=1
        )
        db.commit()
    local.confirm(path, "stale")
    with local.sessions() as db:
        assert db.get(StepAttempt, UUID(remaining)).status == "in_progress"


def test_page_controls_switch_target_and_language(local: Local) -> None:
    grant(local)
    ws = local.env["ws_id"]

    def actions(
        module: str, view: str, version: str | None = None, lang: str = "zh-CN"
    ) -> list[tuple[str, str]]:
        focus = {"view": view}
        if view == "dataset":
            focus["object_id"] = local.env["dataset_id"]
        page = dict(
            page=module,
            schema_version=2,
            revision=str(uuid4()),
            focus=focus,
            version_id=version,
        )
        r = local.client.post(
            local.nav + "/capabilities/resolve",
            headers=local.h,
            json=dict(language=lang, page=page),
        )
        assert r.is_success, r.text
        data = r.json()
        assert data["revision"] == page["revision"]
        assert len(
            {a["key"] for a in data["quick_actions"] + data["more_actions"]}
        ) == len(data["quick_actions"] + data["more_actions"])
        return [(b["key"], b["label"]) for b in data["quick_actions"]]

    for lang in ("zh-CN", "en"):
        draft = actions("datasets", "dataset", lang=lang)
        assert [k for k, _ in draft] == [
            "dataset.summary",
            "dataset.items",
            "datasets.freeze",
        ]
        for version, last in (
            ("train_ver_id", "exports.create"),
            ("test_ver_id", "evaluations.create"),
        ):
            items = actions("datasets", "dataset", local.env[version], lang)
            assert [k for k, _ in items] == [
                "version.details",
                "datasets.lineage",
                last,
            ]
        for source in ("runners", "evaluations"):
            assert [k for k, _ in actions(source, "runners", lang=lang)] == [
                "runner.count",
                "runner.versions",
                "runners.create",
            ]
            assert [k for k, _ in actions(source, "models", lang=lang)] == [
                "model.count",
                "model.versions",
                "runners.model",
            ]
        assert draft[2][1] == ("冻结数据集" if lang == "zh-CN" else "Freeze dataset")
    assert ws == local.options("create_template")[0]["id"]


def test_evaluation_modal_read_only(local: Local) -> None:
    from test_evaluations import _publish_eval_inputs
    from apps.api.db.models.evaluation import EvaluationTask
    from apps.api.db.models.runner import RunnerVersion
    from apps.api.db.models.jobs import BackgroundJob

    rv, mv = _publish_eval_inputs(
        local.client, local.base, local.admin, local.env["asr_tpl_id"]
    )
    focus = dict(
        view="evaluation_form",
        runner_version_id=rv,
        model_version_id=mv,
        dataset_version_id=local.env["test_ver_id"],
    )
    page = dict(
        page="evaluations", schema_version=2, revision=str(uuid4()), focus=focus
    )

    def resolve(expected: int, **values: str) -> list[dict[str, str]]:
        res = local.client.post(
            local.nav + "/capabilities/resolve",
            headers=local.h,
            json=dict(page={**page, "focus": {**focus, **values}}, language="en"),
        )
        assert res.status_code == expected, res.text
        return res.json().get("quick_actions", [])

    assert not resolve(422, inputs="private")
    assert not resolve(404, model_version_id=str(uuid4()))
    assert not resolve(404, dataset_version_id=local.env["train_ver_id"])
    actions = resolve(200)
    assert [s["key"] for s in actions] == [
        "form.compatibility",
        "form.fields",
        "form.selection",
    ]
    path = local.nav + "/conversations"
    path += "/" + local.client.post(path, headers=local.h).json()["id"] + "/messages"

    def click(version: int, n: int) -> str:
        result = local.client.post(
            path,
            headers=local.h,
            json=dict(
                language="en",
                text=actions[n]["label"],
                version=version,
                request_id=str(uuid4()),
                page=page,
                quick={"revision": page["revision"], "key": actions[n]["key"]},
            ),
        )
        assert result.is_success and result.json()["state"] == "completed", result.text
        return result.json()["answer"]["text"]

    with local.sessions() as db:
        jobs = set(db.scalars(select(BackgroundJob.id)))
    assert "compatible." in click(1, 0)
    assert "required Runner" in click(2, 1)
    assert "Test dataset" in click(3, 2)
    with local.sessions() as db:
        db.get(RunnerVersion, UUID(rv)).compatible_template_versions = [999]
        db.commit()
    assert "incompatible." in click(4, 0)
    with local.sessions() as db:
        assert not db.scalar(select(EvaluationTask.id))
        assert set(db.scalars(select(BackgroundJob.id))) == jobs


def test_registry_empty_stale_and_published_versions(local: Local) -> None:
    path = local.nav + "/conversations"
    path += "/" + local.client.post(path, headers=local.h).json()["id"] + "/messages"
    v = 1

    def ask(
        module: str, focus: dict[str, object], question: str, expected: int = 200
    ) -> str:
        nonlocal v
        from apps.api.services.navigator.shortcuts import LABELS

        revision = str(uuid4())
        response = local.client.post(
            path,
            headers=local.h,
            json=dict(
                version=v,
                request_id=str(uuid4()),
                language="zh-CN",
                text=LABELS[question][0],
                quick=dict(key=question, revision=revision),
                page=dict(
                    page=module, revision=revision, schema_version=2, focus=focus
                ),
            ),
        )
        assert response.status_code == expected, response.text
        if expected != 200:
            return ""
        v += 1
        return response.json()["answer"]["text"]

    empty: dict[str, object] = {
        "view": "runners",
        "window": {"rows": [], "bound": True},
    }
    assert "0 个Runner" in ask("runners", empty, "runner.count")
    runner = local.client.post(
        local.base + "/runners", headers=local.admin, json={"name": "TwoVersions"}
    ).json()["id"]
    for i in (1, 2):
        version = run(
            local,
            "create_runner_version",
            runner,
            template_id=local.env["asr_tpl_id"],
            compatible_template_versions=[1],
            workflow_template_name=f"local-version-{i}",
            workflow_template_spec=ASR_WORKFLOW_TEMPLATE_SPEC,
        )
        local.confirm(local.preview("publish_runner", version))
        for module in ("runners", "evaluations"):
            assert f"v{i}" in ask(
                module,
                dict(view="dag", object_id=runner, runner_version_id=version),
                "runner.saved",
            )
    for module in ("runners", "evaluations"):
        ask(module, empty, "runner.count", 404)
        assert "1 个Runner" in ask(module, dict(view="runners"), "runner.count")
        listing = ask(module, dict(view="runners"), "runner.versions")
        assert "v1" in listing and "v2" in listing, listing
    assert local.client.put(
        local.base + "/members/" + local.env["alice_id"] + "/modules",
        headers=local.admin,
        json={"modules": ["evaluations"]},
    ).is_success
    local.preview(
        "create_runner_version",
        runner,
        404,
        params=dict(
            template_id=local.env["asr_tpl_id"],
            compatible_template_versions=[1],
            workflow_template_name="denied",
            workflow_template_spec=ASR_WORKFLOW_TEMPLATE_SPEC,
        ),
    )
    assert "1 个Runner" in ask("evaluations", dict(view="runners"), "runner.count")
