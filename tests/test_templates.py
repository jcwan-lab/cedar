from collections.abc import Generator
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.api.core.security import login_rate_limiter
from apps.api.core.settings import clear_settings_cache
from apps.api.db.session import get_engine, get_session_factory
from apps.api.main import create_app
from apps.api.services.access import bootstrap_platform_admin
from apps.cli import __main__ as cli
from packages.contracts.templates import (
    BUILTIN_DIALOGUE_TEMPLATE_ID,
    BUILTIN_DIALOGUE_VERSION_V1_ID,
)

ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "CEDAR_TEST_DATABASE_URL",
    "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar_test",
)


@pytest.fixture(autouse=True)
def clean_template_test_db(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Generator[None, None, None]:
    monkeypatch.setenv("CEDAR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path))
    clear_settings_cache()
    get_engine.cache_clear()
    login_rate_limiter.clear_all()

    engine = get_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE batches, projects, template_versions, templates, "
                "access_audit_logs, sessions, workspace_module_grants, "
                "workspace_members, workspaces, users RESTART IDENTITY CASCADE"
            )
        )
    yield
    login_rate_limiter.clear_all()


def _setup_workspace_and_headers(client: TestClient) -> tuple[str, dict[str, str]]:
    session = get_session_factory(TEST_DATABASE_URL)()
    try:
        admin = bootstrap_platform_admin(session, "admin", "AdminPass123!")
    finally:
        session.close()

    token = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminPass123!", "client_type": "cli"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ws = client.post(
        "/api/admin/workspaces",
        json={"slug": "nlp", "name": "NLP"},
        headers=headers,
    ).json()
    client.put(
        f"/api/workspaces/{ws['id']}/members",
        json={"user_id": str(admin.id), "is_workspace_admin": True},
        headers=headers,
    )
    return ws["id"], headers


def test_same_name_templates_isolated_and_v2_does_not_mutate_v1_batch() -> None:
    with TestClient(create_app()) as client:
        ws_id, headers = _setup_workspace_and_headers(client)

        valid_payload = {
            "name": "Intent Classification",
            "description": "v1",
            "input_schema": {
                "type": "object",
                "required": ["text"],
                "properties": {"text": {"type": "string", "minLength": 1}},
            },
            "annotation_schema": {
                "type": "object",
                "required": ["intent"],
                "properties": {"intent": {"type": "string", "enum": ["billing", "support"]}},
            },
            "ui_schema": {
                "items": [
                    {"key": "text", "component": "text", "field": "input.text"},
                    {"key": "intent", "component": "choice", "field": "annotation.intent"},
                ]
            },
        }
        t1 = client.post(f"/api/workspaces/{ws_id}/templates", json=valid_payload, headers=headers)
        t2 = client.post(f"/api/workspaces/{ws_id}/templates", json=valid_payload, headers=headers)
        assert t1.status_code == 201 and t2.status_code == 201
        t1_body, t2_body = t1.json(), t2.json()
        assert t1_body["id"] != t2_body["id"]
        assert t1_body["data_type"] == t1_body["id"]

        v1 = t1_body["versions"][0]
        project = client.post(
            f"/api/workspaces/{ws_id}/projects",
            json={"name": "Support Triage"},
            headers=headers,
        ).json()

        # Draft version cannot be bound to a batch
        draft_batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{project['id']}/batches",
            json={"name": "Batch 0", "template_version_id": v1["id"]},
            headers=headers,
        )
        assert draft_batch.status_code == 409
        assert draft_batch.json()["code"] == "templates.version_not_published"

        # Publish v1 and create batch bound to v1
        pub_v1 = client.post(
            f"/api/workspaces/{ws_id}/templates/{t1_body['id']}/versions/{v1['id']}/publish",
            headers=headers,
        )
        assert pub_v1.status_code == 200
        assert pub_v1.json()["status"] == "published"

        batch1 = client.post(
            f"/api/workspaces/{ws_id}/projects/{project['id']}/batches",
            json={"name": "Batch 1", "template_version_id": v1["id"]},
            headers=headers,
        )
        assert batch1.status_code == 201
        original_digest = batch1.json()["schema_digest"]

        # Mutating published v1 is rejected
        immutable = client.put(
            f"/api/workspaces/{ws_id}/templates/{t1_body['id']}/versions/{v1['id']}",
            json={
                "input_schema": valid_payload["input_schema"],
                "annotation_schema": valid_payload["annotation_schema"],
                "ui_schema": {"items": []},
            },
            headers=headers,
        )
        assert immutable.status_code == 409
        assert immutable.json()["code"] == "templates.version_immutable"

        # Create & edit v2 draft -> existing batch remains pinned to v1 and same digest
        v2 = client.post(
            f"/api/workspaces/{ws_id}/templates/{t1_body['id']}/versions",
            json={
                "input_schema": valid_payload["input_schema"],
                "annotation_schema": {
                    "type": "object",
                    "required": ["intent", "notes"],
                    "properties": {
                        "intent": {"type": "string", "enum": ["billing", "support", "sales"]},
                        "notes": {"type": "string"},
                    },
                },
                "ui_schema": {
                    "items": [
                        {"key": "text", "component": "text", "field": "input.text"},
                        {"key": "intent", "component": "choice", "field": "annotation.intent"},
                        {"key": "notes", "component": "text", "field": "annotation.notes"},
                    ]
                },
            },
            headers=headers,
        )
        assert v2.status_code == 201
        assert v2.json()["version"] == 2
        assert v2.json()["schema_digest"] != original_digest

        batches = client.get(f"/api/workspaces/{ws_id}/projects/{project['id']}/batches", headers=headers).json()
        assert len(batches) == 1
        assert batches[0]["template_version_id"] == v1["id"]
        assert batches[0]["template_version"] == 1
        assert batches[0]["schema_digest"] == original_digest


def test_prepublish_checks_and_builtin_dialogue_registration() -> None:
    with TestClient(create_app()) as client:
        ws_id, headers = _setup_workspace_and_headers(client)

        # Built-in Dialogue template is registered under fixed template_id
        templates = client.get(f"/api/workspaces/{ws_id}/templates", headers=headers).json()
        dialogue = next(t for t in templates if t["id"] == str(BUILTIN_DIALOGUE_TEMPLATE_ID))
        assert dialogue["ownership"] == "system"
        assert dialogue["versions"][0]["id"] == str(BUILTIN_DIALOGUE_VERSION_V1_ID)
        assert dialogue["versions"][0]["renderer_key"] == "dialogue_graph"

        # Built-in Dialogue can be bound to a project batch directly
        project = client.post(f"/api/workspaces/{ws_id}/projects", json={"name": "Support Chat"}, headers=headers).json()
        batch = client.post(
            f"/api/workspaces/{ws_id}/projects/{project['id']}/batches",
            json={"name": "Dialogue Batch", "template_version_id": str(BUILTIN_DIALOGUE_VERSION_V1_ID)},
            headers=headers,
        )
        assert batch.status_code == 201
        assert batch.json()["template_id"] == str(BUILTIN_DIALOGUE_TEMPLATE_ID)

        # Pre-publish catches duplicate key, unknown component, invalid field ref, and visibility cycle
        broken = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "Broken",
                "input_schema": {"type": "object", "properties": {"a": {"type": "string"}, "b": {"type": "string"}}},
                "annotation_schema": {"type": "object", "properties": {}},
                "ui_schema": {
                    "items": [
                        {"key": "dup", "component": "unknown_widget", "field": "input.missing"},
                        {
                            "key": "dup",
                            "component": "text",
                            "field": "input.a",
                            "visible_when": {"field": "input.b", "op": "eq", "value": "x"},
                        },
                        {
                            "key": "b_item",
                            "component": "text",
                            "field": "input.b",
                            "visible_when": {"field": "input.a", "op": "eq", "value": "y"},
                        },
                    ]
                },
            },
            headers=headers,
        ).json()
        pub = client.post(
            f"/api/workspaces/{ws_id}/templates/{broken['id']}/versions/{broken['versions'][0]['id']}/publish",
            headers=headers,
        )
        assert pub.status_code == 422
        codes = {item["code"] for item in pub.json()["details"]}
        assert "template.unknown_component" in codes
        assert "template.duplicate_key" in codes
        assert "template.invalid_field_ref" in codes
        assert "template.visibility_cycle" in codes


def test_ui_and_api_report_identical_field_paths_for_invalid_sample() -> None:
    node_bin = shutil.which("node") or "/opt/homebrew/bin/node"
    assert Path(node_bin).exists(), "node binary required to verify UI/API validator parity"

    input_schema = {
        "type": "object",
        "required": ["audio_url", "meta"],
        "properties": {
            "audio_url": {"type": "string", "minLength": 5},
            "meta": {
                "type": "object",
                "required": ["locale"],
                "properties": {"locale": {"type": "string", "enum": ["en", "zh-CN"]}},
            },
        },
    }
    annotation_schema = {
        "type": "object",
        "required": ["transcript", "segments"],
        "properties": {
            "transcript": {"type": "string", "minLength": 2},
            "segments": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["text"],
                    "properties": {"text": {"type": "string", "minLength": 1}},
                },
            },
        },
    }
    invalid_input = {"audio_url": "a", "meta": {"locale": "fr"}}
    invalid_annotation = {"transcript": "", "segments": [{"text": ""}]}

    with TestClient(create_app()) as client:
        ws_id, headers = _setup_workspace_and_headers(client)
        tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "ASR",
                "input_schema": input_schema,
                "annotation_schema": annotation_schema,
                "ui_schema": {"items": []},
            },
            headers=headers,
        ).json()
        ver_id = tpl["versions"][0]["id"]
        api_res = client.post(
            f"/api/workspaces/{ws_id}/templates/{tpl['id']}/versions/{ver_id}/validate-sample",
            json={"input": invalid_input, "annotation": invalid_annotation},
            headers=headers,
        )
        assert api_res.status_code == 200
        api_body = api_res.json()
        assert api_body["valid"] is False
        api_pairs = [(i["path"], i["code"]) for i in api_body["issues"]]

    validator_ts = ROOT / "apps" / "web" / "src" / "core" / "validation" / "templateValidator.ts"
    node_script = (
        f"import {{ validateSampleClientSide }} from {json.dumps(validator_ts.as_uri())};"
        f"const res = validateSampleClientSide({json.dumps(input_schema)}, {json.dumps(annotation_schema)}, "
        f"{json.dumps(invalid_input)}, {json.dumps(invalid_annotation)});"
        "console.log(JSON.stringify(res));"
    )
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", node_script],
        capture_output=True,
        text=True,
        check=True,
    )
    ui_issues = json.loads(proc.stdout)
    ui_pairs = [(i["path"], i["code"]) for i in ui_issues]

    assert ui_pairs == api_pairs
    assert ("input.audio_url", "validation.min_length") in api_pairs
    assert ("input.meta.locale", "validation.enum_mismatch") in api_pairs
    assert ("annotation.transcript", "validation.required") in api_pairs
    assert ("annotation.segments[0].text", "validation.required") in api_pairs


def test_cli_template_list_publish_and_validate(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    with TestClient(create_app()) as client:
        ws_id, headers = _setup_workspace_and_headers(client)
        tpl = client.post(
            f"/api/workspaces/{ws_id}/templates",
            json={
                "name": "Simple Text",
                "input_schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
                "annotation_schema": {"type": "object", "required": ["label"], "properties": {"label": {"type": "string"}}},
                "ui_schema": {
                    "items": [
                        {"key": "t", "component": "text", "field": "input.text"},
                        {"key": "l", "component": "text", "field": "annotation.label"},
                    ]
                },
            },
            headers=headers,
        ).json()
        ver_id = tpl["versions"][0]["id"]

        def fake_api_request(
            _base_url: str,
            method: str,
            path: str,
            token: str | None = None,
            payload: dict[str, Any] | None = None,
        ) -> tuple[int, Any]:
            req_headers = {"Authorization": f"Bearer {token}"} if token else {}
            res = client.request(method, path, headers=req_headers, json=payload)
            body = res.json() if res.content else None
            return res.status_code, body

        with patch.object(cli, "api_request", side_effect=fake_api_request):
            with patch.object(sys, "argv", ["cedar", "login", "--username", "admin", "--password", "AdminPass123!"]):
                assert cli.main() == 0
            capsys.readouterr()

            with patch.object(sys, "argv", ["cedar", "template", "list"]):
                assert cli.main() == 0
            listed = json.loads(capsys.readouterr().out)
            assert any(t["id"] == str(BUILTIN_DIALOGUE_TEMPLATE_ID) for t in listed)

            with patch.object(sys, "argv", ["cedar", "template", "publish", "--template", tpl["id"], "--version", ver_id]):
                assert cli.main() == 0
            assert json.loads(capsys.readouterr().out)["status"] == "published"

            bad_sample = tmp_path / "bad.json"
            bad_sample.write_text(json.dumps({"input": {"text": ""}, "annotation": {"label": "ok"}}), encoding="utf-8")
            with patch.object(
                sys,
                "argv",
                ["cedar", "template", "validate", "--template", tpl["id"], "--version", ver_id, "--sample", str(bad_sample)],
            ):
                assert cli.main() == 1
            val_out = json.loads(capsys.readouterr().out)
            assert val_out["valid"] is False
            assert val_out["issues"][0]["path"] == "input.text"
