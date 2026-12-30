"""End-to-end checks for step membership and the project-role data upgrade."""

from uuid import UUID, uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from test_workflow import TEST_DATABASE_URL, _bootstrap_env
from test_workflow import clean_workflow_db as clean_workflow_db

from apps.api.db.migrations.versions import d108_step_assignments
from apps.api.db.models.workflow import SourceItem
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.datasets.reviews import can_review


def test_step_membership_visibility_replacement_and_review() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        admin, users = env["admin_h"], env["users"]
        first, other = users["ann1"], users["ann2"]
        uid, alternate = first["id"], other["id"]
        base = f"/api/workspaces/{env['ws_id']}"
        project = base + f"/projects/{env['project_id']}"
        assert client.get(project + "/roles", headers=admin).status_code == 404
        assert client.put(
            base + f"/members/{uid}/modules", headers=admin, json={"modules": []}
        ).is_success
        assert (
            client.get(base + "/workflow/options", headers=first["headers"]).status_code
            == 403
        )
        options = client.get(
            base + "/workflow/options", headers=other["headers"]
        ).json()
        assert all(
            set(row) == {"id", "name", "version"} for row in options["templates"]
        )
        assert env["template_version_id"] in {row["id"] for row in options["templates"]}
        options = options["participants"]
        assert all(set(row) == {"user_id", "username"} for row in options)
        assert uid in {row["user_id"] for row in options}
        group = client.post(
            base + "/groups", json={"name": "Team"}, headers=admin
        ).json()["id"]
        roster = base + "/groups/" + group + "/members"
        batch = {"name": "One", "template_version_id": env["template_version_id"]}
        step = {"name": "Label", "kind": "annotate"}
        for invalid in (
            {},
            {"allowed_role": "annotator"},
            {"assigned_group_ids": [group]},
            {"assigned_user_ids": [uid, uid]},
            {"assigned_group_ids": [group, group]},
            {"assigned_user_ids": [str(uuid4())]},
            {"assigned_group_ids": [str(uuid4())]},
        ):
            response = client.post(
                project + "/batches",
                headers=admin,
                json={**batch, "steps": [{**step, **invalid}]},
            )
            assert response.status_code == 422, response.text
        assert client.get(project + "/batches", headers=admin).json() == []
        assert client.post(roster, headers=admin, json={"user_id": uid}).is_success
        label = {**step, "assigned_user_ids": [uid], "assigned_group_ids": [group]}
        result = client.post(
            project + "/batches", headers=admin, json={**batch, "steps": [label]}
        )
        assert result.is_success, result.text
        path = base + "/batches/" + result.json()["id"]
        steps = client.get(path + "/steps", headers=other["headers"]).json()
        sid = steps[0]["id"]
        assert "allowed_role" not in steps[0]
        assert client.get(path + "/steps", headers=first["headers"]).status_code == 403
        # Same project, different batch. The first user cannot discover this one.
        second = client.post(
            project + "/batches",
            headers=admin,
            json={
                **batch,
                "name": "Two",
                "steps": [
                    {**step, "assigned_user_ids": [alternate]},
                    {
                        "name": "Check",
                        "kind": "review",
                        "assigned_user_ids": [users["rev1"]["id"]],
                    },
                ],
            },
        )
        assert second.is_success
        queues = base + "/tasks/projects"
        assert client.get(queues, headers=admin).json() == []
        q = client.get(queues, headers=first["headers"]).json()
        assert q[0]["display_id"] == client.get(base + "/projects", headers=admin).json()[0]["display_id"]
        assert q[0]["batches"][0]["display_id"] == result.json()["display_id"]
        assert q[0]["batches"][0]["steps"][0]["display_id"] == steps[0]["display_id"]
        assert [b["name"] for b in q[0]["batches"]] == ["One"]
        assert len(q[0]["batches"][0]["steps"]) == 1
        assert [
            s["kind"]
            for s in client.get(queues, headers=other["headers"]).json()[0]["batches"][
                0
            ]["steps"]
        ] == ["annotate"]
        assert client.post(
            path + "/samples",
            headers=admin,
            json={
                "samples": [
                    {"stable_sample_key": "one", "input_payload": {"text": "Hello"}}
                ],
            },
        ).is_success
        claim = {"step_id": sid, "idempotency_key": "first"}
        old = client.post(
            path + "/claims/next", json=claim, headers=first["headers"]
        ).json()["attempts"][0]
        assert client.delete(roster + "/" + uid, headers=admin).is_success
        claimed = client.get(base + "/tasks/claimed", headers=first["headers"]).json()
        assert len(claimed) == 1
        details = client.get(
            project + "/details", headers=admin, params={"search": f"#{old['display_id']}"}
        ).json()
        assert [row["attempt_id"] for row in details["tasks"]] == [old["id"]]
        assert details["tasks"][0]["display_id"] == claimed[0]["display_id"] == old["display_id"]
        assignment = {"assigned_user_ids": [alternate]}
        patch = path + "/steps/" + sid
        assert (
            client.patch(
                patch, headers=first["headers"], json={"assignment": assignment}
            ).status_code
            == 403
        )
        for invalid_patch in (None, {}, {"assigned_user_ids": []}):
            assert (
                client.patch(
                    patch, headers=admin, json={"assignment": invalid_patch}
                ).status_code
                == 422
            )
        assert client.patch(
            patch, headers=admin, json={"assignment": assignment}
        ).is_success
        assert not client.get(queues, headers=first["headers"]).json()
        assert (
            client.post(
                path + "/claims/next", json=claim, headers=first["headers"]
            ).status_code
            == 403
        )
        claim["idempotency_key"] = "second"
        new = client.post(
            path + "/claims/next", json=claim, headers=other["headers"]
        ).json()["attempts"][0]
        assert (
            new["id"] == old["id"] and new["lease_generation"] > old["lease_generation"]
        )
        reviewers = path + "/dataset-reviewers"
        assert (
            client.put(reviewers, headers=other["headers"], json=assignment).status_code
            == 403
        )
        assert client.put(reviewers, headers=admin, json=assignment).status_code == 204
        assert (
            client.put(
                base + "/batches/" + second.json()["id"] + "/dataset-reviewers",
                headers=admin,
                json=assignment,
            ).status_code
            == 409
        )
        with get_session_factory(TEST_DATABASE_URL)() as db:
            source = db.scalars(select(SourceItem)).one()
            assert can_review(db, source, UUID(uid), UUID(alternate))
            assert not can_review(db, source, UUID(alternate), UUID(alternate))
            assert not can_review(db, source, UUID(alternate), UUID(uid))


def test_upgrade_restricts_scoped_groups_and_keeps_annotation_only_reviewers() -> None:
    # Shadow only the touched tables inside a disposable PostgreSQL transaction.
    with get_engine(TEST_DATABASE_URL).connect() as conn:
        conn.execute(text("SET LOCAL search_path TO pg_temp"))
        for definition in (
            "batches (id int, project_id int, workspace_id int)",
            "batch_steps (id int, batch_id int, kind text, assigned_group_ids jsonb, "
            "allowed_role text CONSTRAINT ck_batch_steps_role CHECK (allowed_role IS NOT NULL))",
            "workspace_groups (id uuid, workspace_id int)",
            "workspace_members (user_id uuid, workspace_id int)",
            "project_member_roles (user_id uuid, project_id int, role text)",
            "project_group_roles (group_id uuid, project_id int, role text)",
        ):
            conn.execute(text("CREATE TEMP TABLE " + definition))
        ids = {key: uuid4() for key in ("a", "r", "g", "h", "unbound")}
        for sql in (
            "INSERT INTO batches VALUES (1, 10, 7), (2, 10, 7)",
            "INSERT INTO workspace_members VALUES (:a, 7), (:r, 7)",
            "INSERT INTO workspace_groups VALUES (:g, 7), (:h, 7), (:unbound, 7)",
            "INSERT INTO project_member_roles VALUES (:a, 10, 'annotator'), (:r, 10, 'reviewer')",
            "INSERT INTO project_group_roles VALUES (:g, 10, 'annotator'), (:h, 10, 'annotator'), (:h, 10, 'reviewer')",
            "INSERT INTO batch_steps VALUES (1, 1, 'annotate', '[]', 'annotator'), "
            "(2, 2, 'annotate', jsonb_build_array(:g, :unbound), 'annotator'), "
            "(3, 2, 'review', jsonb_build_array(:unbound), 'reviewer')",
        ):
            conn.execute(text(sql), ids)
        with Operations.context(MigrationContext.configure(conn)):
            d108_step_assignments.upgrade()
        one, scoped, empty = conn.execute(
            text("SELECT * FROM batch_steps ORDER BY id")
        ).all()
        assert one.assigned_user_ids == [str(ids["a"])]
        assert set(one.assigned_group_ids) == {str(ids["g"]), str(ids["h"])}
        assert scoped.assigned_user_ids == [] and scoped.assigned_group_ids == [
            str(ids["g"])
        ]
        assert empty.assigned_user_ids == empty.assigned_group_ids == []
        assert empty.legacy_assignment == {
            "role": "reviewer",
            "groups": [str(ids["unbound"])],
        }
        solo, gated = conn.execute(text("SELECT * FROM batches ORDER BY id")).all()
        assert solo.reviewer_user_ids == [str(ids["r"])]
        assert solo.reviewer_group_ids == [str(ids["h"])]
        assert gated.reviewer_user_ids == gated.reviewer_group_ids == []


def test_foreign_workspace_rejected_and_reservations_released() -> None:
    with TestClient(create_app()) as client:
        env = _bootstrap_env(client)
        admin = env["admin_h"]
        base = f"/api/workspaces/{env['ws_id']}"
        foreign = client.post(
            "/api/admin/workspaces",
            headers=admin,
            json={"name": "Other", "slug": "other"},
        ).json()
        other = "/api/workspaces/" + foreign["id"]
        outsider = env["users"]["rev1"]
        assert client.delete(
            base + "/members/" + outsider["id"], headers=admin
        ).is_success
        for uid in (env["admin_id"], outsider["id"]):
            assert client.put(
                other + "/members",
                headers=admin,
                json={
                    "user_id": uid,
                    "is_workspace_admin": uid == env["admin_id"],
                },
            ).is_success
        group = client.post(
            other + "/groups", headers=admin, json={"name": "Other group"}
        ).json()
        assert client.post(
            other + f"/groups/{group['id']}/members",
            headers=admin,
            json={
                "user_id": outsider["id"],
            },
        ).is_success
        a, b = env["users"]["ann1"], env["users"]["ann2"]
        batch = client.post(
            base + f"/projects/{env['project_id']}/batches",
            headers=admin,
            json={
                "name": "Reservations",
                "template_version_id": env["template_version_id"],
                "steps": [
                    {
                        "name": "Label",
                        "kind": "annotate",
                        "claim_mode": "batch_reserve",
                        "assigned_user_ids": [a["id"]],
                    }
                ],
            },
        ).json()
        url = base + "/batches/" + batch["id"]
        step = client.get(url + "/steps", headers=admin).json()[0]
        patch = url + "/steps/" + step["id"]
        for invalid in (
            {"assigned_user_ids": [a["id"], outsider["id"]]},
            {"assigned_user_ids": [a["id"]], "assigned_group_ids": [group["id"]]},
        ):
            assert (
                client.patch(
                    patch, headers=admin, json={"assignment": invalid}
                ).status_code
                == 422
            )
        assert client.post(
            url + "/samples",
            headers=admin,
            json={
                "samples": [
                    {"stable_sample_key": str(i), "input_payload": {"text": "One"}}
                    for i in range(2)
                ]
            },
        ).is_success
        claim = {"step_id": step["id"], "idempotency_key": "reserve", "count": 2}
        held = client.post(
            url + "/claims/next", headers=a["headers"], json=claim
        ).json()["attempts"]
        assert len(held) == 2
        assert client.patch(
            patch, headers=admin, json={"assignment": {"assigned_user_ids": [b["id"]]}}
        ).is_success
        assert client.get(base + "/tasks/claimed", headers=a["headers"]).json() == []
        reissued = client.post(
            url + "/claims/next", headers=b["headers"], json=claim
        ).json()["attempts"]
        assert {row["id"] for row in reissued} == {row["id"] for row in held}
