from __future__ import annotations

from collections.abc import Callable
from email.message import Message
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from apps.cli import __main__ as cli
from apps.cli import client as cli_client
from apps.cli.build_bundle import build_cli_zipapp
from apps.cli.client import api_download, api_request
from apps.cli.common import append_download_param, format_api_error

BASE_URL = "http://cedar.local:8000"
WS_ID = "11111111-1111-1111-1111-111111111111"
PROJ_ID = "22222222-2222-2222-2222-222222222222"
BATCH_ID = "33333333-3333-3333-3333-333333333333"
STEP_ID = "44444444-4444-4444-4444-444444444444"
ATTEMPT_ID = "55555555-5555-5555-5555-555555555555"
DATASET_ID = "66666666-6666-6666-6666-666666666666"
VERSION_ID = "77777777-7777-7777-7777-777777777777"
EXPORT_ID = "88888888-8888-8888-8888-888888888888"
JOB_ID = "99999999-9999-9999-9999-999999999999"
RUN_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
RUN_ID_2 = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
USER_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
FOLDER_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"

HandlerFn = Callable[
    [str, str, dict[str, list[str]], dict[str, str], bytes],
    tuple[int, bytes, dict[str, str]],
]


class _FakeHTTPResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        self.status = status
        self._buf = io.BytesIO(body)
        msg = Message()
        for key, value in headers.items():
            msg[key] = value
        self.headers = msg

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: Any) -> None:
        self._buf.close()


class FakeHTTPTransport:
    """Offline in-memory urllib transport exercising real apps.cli.client.api_request/api_download."""

    def __init__(self) -> None:
        self.base_url = BASE_URL
        self.requests: list[dict[str, Any]] = []
        self._handler: HandlerFn | None = None

    def set_handler(self, fn: HandlerFn) -> None:
        self._handler = fn
        self.requests.clear()

    def urlopen(self, req: str | Request, timeout: float | None = None) -> _FakeHTTPResponse:
        if isinstance(req, str):
            url = req
            method = "GET"
            headers: dict[str, str] = {}
            raw_body = b""
        else:
            url = req.full_url
            method = req.get_method()
            headers = {k.lower(): v for k, v in req.header_items()}
            raw_body = req.data if isinstance(req.data, bytes) else b""

        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        self.requests.append(
            {
                "url": url,
                "method": method,
                "path": parsed.path,
                "query": query,
                "headers": headers,
                "body": raw_body,
                "timeout": timeout,
            }
        )
        assert self._handler is not None, "No handler configured on FakeHTTPTransport"
        status, resp_bytes, resp_headers = self._handler(method, parsed.path, query, headers, raw_body)
        if status >= 400:
            msg = Message()
            for key, value in resp_headers.items():
                msg[key] = value
            raise HTTPError(url, status, f"HTTP {status}", msg, io.BytesIO(resp_bytes))
        return _FakeHTTPResponse(status, resp_bytes, resp_headers)


def _json_response(status: int, payload: Any) -> tuple[int, bytes, dict[str, str]]:
    data = json.dumps(payload).encode("utf-8")
    return status, data, {"Content-Type": "application/json"}


@pytest.fixture()
def mock_http(monkeypatch: pytest.MonkeyPatch) -> FakeHTTPTransport:
    transport = FakeHTTPTransport()
    monkeypatch.setattr(cli_client, "urlopen", transport.urlopen)
    monkeypatch.setattr(cli, "urlopen", transport.urlopen)
    return transport


@pytest.fixture(autouse=True)
def isolated_cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CEDAR_CONFIG_DIR", str(tmp_path / "cedar-config"))
    monkeypatch.delenv("CEDAR_API_URL", raising=False)
    monkeypatch.delenv("CEDAR_TOKEN", raising=False)
    monkeypatch.delenv("CEDAR_WORKSPACE", raising=False)


def _configure_env_session(monkeypatch: pytest.MonkeyPatch, base_url: str = BASE_URL) -> None:
    monkeypatch.setenv("CEDAR_API_URL", base_url)
    monkeypatch.setenv("CEDAR_TOKEN", "test-cli-token")
    monkeypatch.setenv("CEDAR_WORKSPACE", WS_ID)


# ---------------------------------------------------------------------------
# 1. client.py & common.py HTTP path, errors, timeouts & download verification
# ---------------------------------------------------------------------------


def test_client_api_request_http_statuses_and_errors(mock_http: FakeHTTPTransport) -> None:
    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if path == "/api/ok":
            return _json_response(200, {"ok": True, "auth": headers.get("authorization")})
        if path == "/api/empty":
            return 204, b"", {}
        if path == "/api/not-found":
            return _json_response(404, {"code": "projects.not_found", "message": "Project missing"})
        if path == "/api/validation":
            return _json_response(
                422,
                {
                    "detail": [
                        {"loc": ["body", "purpose"], "msg": "Input should be 'train' or 'test'", "type": "enum"}
                    ]
                },
            )
        if path == "/api/network-fail":
            raise URLError("Connection refused")
        return _json_response(500, {"message": None})

    mock_http.set_handler(handler)

    code, body = api_request(BASE_URL, "GET", "/api/ok", token="tok-1", timeout=7.5)
    assert code == 200
    assert body == {"ok": True, "auth": "Bearer tok-1"}
    assert mock_http.requests[-1]["timeout"] == 7.5

    code, body = api_request(BASE_URL, "POST", "/api/empty", token="tok-1", payload={"x": 1})
    assert code == 204
    assert body is None
    assert json.loads(mock_http.requests[-1]["body"].decode("utf-8")) == {"x": 1}

    code, body = api_request(BASE_URL, "GET", "/api/not-found")
    assert code == 404
    assert format_api_error(code, body) == "[projects.not_found] Project missing"

    code, body = api_request(BASE_URL, "POST", "/api/validation", payload={"purpose": "bad"})
    assert code == 422
    formatted_422 = format_api_error(code, body)
    assert "body.purpose" in formatted_422
    assert "Input should be 'train' or 'test'" in formatted_422
    assert "None" not in formatted_422

    code, body = api_request(BASE_URL, "GET", "/api/server-err")
    assert code == 500
    assert format_api_error(code, body) == "HTTP 500"

    with pytest.raises(URLError):
        api_request(BASE_URL, "GET", "/api/network-fail", timeout=0.5)


def test_client_api_download_same_and_cross_origin(mock_http: FakeHTTPTransport) -> None:
    payload = b"PK\x03\x04dummy-zip-bytes"

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if path == "/api/storage/signed/bucket/file.zip":
            if query.get("download") == ["true"]:
                return 200, payload, {"Content-Type": "application/zip"}
            return 400, b'{"message":"missing download flag"}', {"Content-Type": "application/json"}
        if path == "/ext/object.zip":
            return 200, payload, {"Content-Type": "application/zip"}
        return 404, b'{"code":"storage.not_found","message":"Object not found"}', {"Content-Type": "application/json"}

    mock_http.set_handler(handler)

    signed = "/api/storage/signed/bucket/file.zip?exp=9999999999&sig=abc"
    with_dl = append_download_param(signed)
    assert "exp=9999999999" in with_dl
    assert "sig=abc" in with_dl
    assert "download=true" in with_dl
    assert append_download_param(with_dl).count("download=") == 1

    code, data, resp_headers = api_download(BASE_URL, with_dl, token="tok-dl", timeout=12.0)
    assert code == 200
    assert data == payload
    assert resp_headers["content-type"] == "application/zip"
    assert mock_http.requests[-1]["headers"].get("authorization") == "Bearer tok-dl"
    assert mock_http.requests[-1]["timeout"] == 12.0

    # Cross-origin presigned S3 URL must NOT leak Bearer token
    code, data, _ = api_download(BASE_URL, "https://s3.example.com/ext/object.zip", token="tok-dl")
    assert code == 200
    assert data == payload
    assert "authorization" not in mock_http.requests[-1]["headers"]

    code, err_data, _ = api_download(BASE_URL, "/api/missing", token="tok-dl")
    assert code == 404
    assert format_api_error(code, err_data) == "[storage.not_found] Object not found"


# ---------------------------------------------------------------------------
# 2. --version, health, env fallbacks & 422 error display
# ---------------------------------------------------------------------------


def test_cli_version_and_env_fallbacks(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "cedar 1.0.2"

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if path == "/api/health":
            return _json_response(200, {"status": "ok"})
        if path == f"/api/workspaces/{WS_ID}/projects":
            assert headers.get("authorization") == "Bearer test-cli-token"
            return _json_response(200, [{"id": PROJ_ID, "name": "ASR"}])
        if path == f"/api/workspaces/{WS_ID}/datasets":
            return _json_response(
                422,
                {"detail": [{"loc": ["query", "limit"], "msg": "Input should be greater than or equal to 1"}]},
            )
        return _json_response(404, {"code": "not_found", "message": "not found"})

    mock_http.set_handler(handler)
    _configure_env_session(monkeypatch)

    # health uses CEDAR_API_URL automatically
    assert cli.main(["health"]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "ok"}

    # project list works via CEDAR_API_URL + CEDAR_TOKEN + CEDAR_WORKSPACE (no session.json)
    assert cli.main(["project", "list", "--timeout", "15"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"id": PROJ_ID, "name": "ASR"}]
    assert mock_http.requests[-1]["timeout"] == 15.0

    # 422 FastAPI validation error is cleanly rendered (never prints None)
    assert cli.main(["dataset", "list", "--limit", "0"]) == 1
    err = capsys.readouterr().err
    assert "query.limit" in err
    assert "None" not in err

    # Missing token returns 1 with clear guidance
    monkeypatch.delenv("CEDAR_TOKEN", raising=False)
    assert cli.main(["project", "list"]) == 1
    assert "CEDAR_TOKEN" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# 3. Project commands (overview, details, metrics, exports, async export + SHA-256 + timeout)
# ---------------------------------------------------------------------------


def test_project_management_and_async_export_commands(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)
    zip_bytes = b"PK\x03\x04project-export-content"
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    poll_state = {"count": 0}

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/overview":
            return _json_response(200, {"project_id": PROJ_ID, "total_items": 12, "accepted_items": 9})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/details":
            return _json_response(200, {"total": 1, "items": [], "echo_query": query})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/metrics":
            return _json_response(200, {"throughput": 15, "echo_query": query})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/exports":
            return _json_response(200, [{"id": EXPORT_ID, "status": "ready"}])
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/export":
            req = json.loads(body.decode("utf-8"))
            if req["mode"] == "migrate":
                return _json_response(
                    201,
                    {
                        "id": EXPORT_ID,
                        "job_id": JOB_ID,
                        "mode": "migrate",
                        "status": "pending",
                        "target_dataset_id": req.get("target_dataset_id"),
                    },
                )
            poll_state["count"] = 0
            return _json_response(
                201,
                {
                    "id": EXPORT_ID,
                    "job_id": JOB_ID,
                    "mode": "download",
                    "status": "pending",
                    "include_attachments": req["include_attachments"],
                },
            )
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/projects/{PROJ_ID}/exports/{EXPORT_ID}":
            poll_state["count"] += 1
            if poll_state["count"] < 2:
                return _json_response(200, {"id": EXPORT_ID, "job_id": JOB_ID, "status": "running"})
            return _json_response(
                200,
                {
                    "id": EXPORT_ID,
                    "job_id": JOB_ID,
                    "mode": "download",
                    "status": "ready",
                    "artifact_digest": zip_sha,
                    "download_url": "/api/storage/signed/cedar/project-export.zip?exp=9999999999&sig=ok",
                },
            )
        if method == "GET" and path == "/api/storage/signed/cedar/project-export.zip":
            assert query.get("download") == ["true"]
            return 200, zip_bytes, {"Content-Type": "application/zip"}
        return _json_response(404, {"message": f"unhandled {method} {path}"})

    mock_http.set_handler(handler)

    assert cli.main(["project", "overview", "--project", PROJ_ID]) == 0
    assert json.loads(capsys.readouterr().out)["accepted_items"] == 9

    assert (
        cli.main(
            [
                "project",
                "details",
                "--project",
                PROJ_ID,
                "--batch",
                BATCH_ID,
                "--step",
                STEP_ID,
                "--status",
                "accepted",
                "--search",
                "utt-1",
                "--user",
                USER_ID,
            ]
        )
        == 0
    )
    details_out = json.loads(capsys.readouterr().out)
    assert details_out["echo_query"] == {
        "batch_id": [BATCH_ID],
        "step_id": [STEP_ID],
        "status": ["accepted"],
        "search": ["utt-1"],
        "user_id": [USER_ID],
    }

    assert (
        cli.main(
            [
                "project",
                "metrics",
                "--project",
                PROJ_ID,
                "--batch",
                BATCH_ID,
                "--step",
                STEP_ID,
                "--search",
                "utt",
                "--user",
                USER_ID,
            ]
        )
        == 0
    )
    metrics_out = json.loads(capsys.readouterr().out)
    assert metrics_out["throughput"] == 15
    assert metrics_out["echo_query"]["batch_id"] == [BATCH_ID]

    assert cli.main(["project", "exports", "--project", PROJ_ID]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == EXPORT_ID

    out_zip = tmp_path / "out" / "project.zip"
    assert (
        cli.main(
            [
                "project",
                "export",
                "--project",
                PROJ_ID,
                "--mode",
                "download",
                "--batch",
                BATCH_ID,
                "--status",
                "accepted",
                "--format",
                "csv",
                "--no-attachments",
                "--out",
                str(out_zip),
            ]
        )
        == 0
    )
    export_out = json.loads(capsys.readouterr().out)
    assert export_out["status"] == "ready"
    assert export_out["digest_verified"] is True
    assert out_zip.read_bytes() == zip_bytes

    # Migrate with --no-wait returns immediately
    assert (
        cli.main(
            [
                "project",
                "export",
                "--project",
                PROJ_ID,
                "--mode",
                "migrate",
                "--target-dataset",
                DATASET_ID,
                "--no-wait",
            ]
        )
        == 0
    )
    mig_out = json.loads(capsys.readouterr().out)
    assert mig_out["mode"] == "migrate"
    assert mig_out["target_dataset_id"] == DATASET_ID


def test_project_export_timeout_and_digest_mismatch(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)

    def stuck_handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "POST":
            return _json_response(201, {"id": EXPORT_ID, "job_id": JOB_ID, "status": "pending"})
        return _json_response(200, {"id": EXPORT_ID, "job_id": JOB_ID, "status": "running"})

    mock_http.set_handler(stuck_handler)
    assert cli.main(["project", "export", "--project", PROJ_ID, "--mode", "download", "--timeout", "0.05"]) == 1
    err = capsys.readouterr().err
    assert EXPORT_ID in err
    assert JOB_ID in err

    # Digest mismatch prevents writing corrupted file
    def bad_digest_handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "POST":
            return _json_response(
                201,
                {
                    "id": EXPORT_ID,
                    "job_id": JOB_ID,
                    "status": "ready",
                    "artifact_digest": "0" * 64,
                    "download_url": "/api/storage/signed/cedar/corrupt.zip?exp=9999999999&sig=ok",
                },
            )
        return 200, b"tampered-bytes", {"Content-Type": "application/zip"}

    mock_http.set_handler(bad_digest_handler)
    bad_file = tmp_path / "corrupt.zip"
    assert (
        cli.main(
            [
                "project",
                "export",
                "--project",
                PROJ_ID,
                "--mode",
                "download",
                "--out",
                str(bad_file),
            ]
        )
        == 1
    )
    assert "SHA-256 mismatch" in capsys.readouterr().err
    assert not bad_file.exists()


# ---------------------------------------------------------------------------
# 4. Job list & status timeline commands
# ---------------------------------------------------------------------------


def test_job_list_and_status_commands(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/jobs":
            assert query == {
                "subject_type": ["project_export"],
                "subject_id": [EXPORT_ID],
                "status": ["running"],
                "limit": ["25"],
            }
            return _json_response(200, [{"id": JOB_ID, "status": "running", "progress_percent": 40}])
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/jobs/{JOB_ID}":
            return _json_response(
                200,
                {
                    "id": JOB_ID,
                    "status": "succeeded",
                    "progress_percent": 100,
                    "events": [
                        {"seq": 1, "stage": "queued", "message": "Enqueued"},
                        {"seq": 2, "stage": "done", "message": "Completed"},
                    ],
                },
            )
        return _json_response(404, {"message": "not found"})

    mock_http.set_handler(handler)

    assert (
        cli.main(
            [
                "job",
                "list",
                "--subject-type",
                "project_export",
                "--subject-id",
                EXPORT_ID,
                "--status",
                "running",
                "--limit",
                "25",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)[0]["id"] == JOB_ID

    assert cli.main(["job", "status", "--job", JOB_ID]) == 0
    status_out = json.loads(capsys.readouterr().out)
    assert status_out["status"] == "succeeded"
    assert len(status_out["events"]) == 2


# ---------------------------------------------------------------------------
# 5. Dataset commands (folders, list, versions, version-members, publish, export, exports, export-status, timeout)
# ---------------------------------------------------------------------------


def test_dataset_commands_and_export_timeout(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)
    zip_bytes = b"PK\x03\x04dataset-export-zip"
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    state = {"stuck": False, "polls": 0}

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/datasets":
            return _json_response(200, {"total": 1, "items": [{"id": DATASET_ID}], "echo": query})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/dataset-folders":
            return _json_response(200, [{"id": FOLDER_ID, "name": "ASR"}])
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/datasets/versions":
            assert query == {"purpose": ["test"], "dataset_id": [DATASET_ID]}
            return _json_response(200, [{"id": VERSION_ID, "purpose": "test"}])
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/datasets/versions/{VERSION_ID}/members":
            assert query == {"search": ["utt"], "diff_status": ["modified"], "limit": ["10"], "offset": ["5"]}
            return _json_response(200, {"version_id": VERSION_ID, "total": 1, "items": [{"diff_status": "modified"}]})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/datasets/{DATASET_ID}/versions":
            req = json.loads(body.decode("utf-8"))
            assert req == {
                "purpose": "train",
                "parent_version_id": VERSION_ID,
                "split_batch_id": "split-01",
                "split_seed": 42,
                "source_item_ids": [PROJ_ID, BATCH_ID],
            }
            return _json_response(201, {"id": VERSION_ID, "version_number": 2})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/exports":
            return _json_response(200, [{"id": EXPORT_ID, "status": "ready"}])
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/exports":
            state["polls"] = 0
            return _json_response(201, {"id": EXPORT_ID, "job_id": JOB_ID, "status": "pending"})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/exports/{EXPORT_ID}":
            state["polls"] += 1
            if state["stuck"] or state["polls"] < 2:
                return _json_response(200, {"id": EXPORT_ID, "job_id": JOB_ID, "status": "running"})
            return _json_response(
                200,
                {
                    "id": EXPORT_ID,
                    "job_id": JOB_ID,
                    "status": "ready",
                    "artifact_digest": zip_sha,
                    "download_url": "/api/storage/signed/cedar/ds.zip?exp=9999999999&sig=ok",
                },
            )
        if method == "GET" and path == "/api/storage/signed/cedar/ds.zip":
            assert query.get("download") == ["true"]
            return 200, zip_bytes, {"Content-Type": "application/zip"}
        return _json_response(404, {"message": f"unhandled {method} {path}"})

    mock_http.set_handler(handler)

    assert cli.main(["dataset", "list", "--folder", FOLDER_ID, "--limit", "10", "--offset", "5"]) == 0
    assert json.loads(capsys.readouterr().out)["echo"] == {
        "folder_id": [FOLDER_ID],
        "limit": ["10"],
        "offset": ["5"],
    }

    assert cli.main(["dataset", "folders"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == FOLDER_ID

    assert cli.main(["dataset", "versions", "--purpose", "test", "--dataset", DATASET_ID]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == VERSION_ID

    assert (
        cli.main(
            [
                "dataset",
                "version-members",
                "--version",
                VERSION_ID,
                "--search",
                "utt",
                "--diff-status",
                "modified",
                "--limit",
                "10",
                "--offset",
                "5",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["items"][0]["diff_status"] == "modified"

    assert (
        cli.main(
            [
                "dataset",
                "publish",
                "--dataset",
                DATASET_ID,
                "--purpose",
                "train",
                "--parent-version",
                VERSION_ID,
                "--split-batch",
                "split-01",
                "--split-seed",
                "42",
                "--source-items",
                f"{PROJ_ID},{BATCH_ID}",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["version_number"] == 2

    assert cli.main(["dataset", "exports"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == EXPORT_ID

    out_zip = tmp_path / "ds-export.zip"
    assert (
        cli.main(
            [
                "dataset",
                "export",
                "--version",
                VERSION_ID,
                "--format",
                "csv",
                "--recipe",
                "whisper-v1",
                "--out",
                str(out_zip),
            ]
        )
        == 0
    )
    exp_out = json.loads(capsys.readouterr().out)
    assert exp_out["digest_verified"] is True
    assert out_zip.read_bytes() == zip_bytes

    # export-status with --out
    state["polls"] = 5
    out_zip_2 = tmp_path / "ds-status.zip"
    assert cli.main(["dataset", "export-status", "--export", EXPORT_ID, "--out", str(out_zip_2)]) == 0
    assert json.loads(capsys.readouterr().out)["digest_verified"] is True
    assert out_zip_2.read_bytes() == zip_bytes

    # Timeout must return non-zero and print export_id + job_id
    state["stuck"] = True
    assert cli.main(["dataset", "export", "--version", VERSION_ID, "--timeout", "0.05"]) == 1
    err = capsys.readouterr().err
    assert EXPORT_ID in err
    assert JOB_ID in err


# ---------------------------------------------------------------------------
# 6. Evaluation commands (report-export, cancel, compare, pipeline, logs)
# ---------------------------------------------------------------------------


def test_eval_commands(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/evaluations/{RUN_ID}/report/export":
            if query.get("format") == ["markdown"]:
                md = f"# CEDAR 评估报告 ({query.get('locale', ['en'])[0]})\n- WER: 4.2%\n".encode("utf-8")
                return 200, md, {"Content-Type": "text/markdown; charset=utf-8"}
            return _json_response(200, {"run_id": RUN_ID, "locale": query.get("locale", ["en"])[0], "metrics": []})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/evaluations/{RUN_ID}/cancel":
            return _json_response(200, {"id": RUN_ID, "status": "cancelled"})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/evaluations/compare":
            assert query == {"left_run_id": [RUN_ID], "right_run_id": [RUN_ID_2]}
            return _json_response(200, {"left_run_id": RUN_ID, "right_run_id": RUN_ID_2, "delta": {"wer": -0.02}})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/evaluations/{RUN_ID}/pipeline":
            assert query == {"attempt_id": [ATTEMPT_ID]}
            return _json_response(200, {"run_id": RUN_ID, "nodes": [{"name": "score-wer", "phase": "Succeeded"}]})
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/evaluations/{RUN_ID}/nodes/score-wer/logs":
            assert query == {"attempt_id": [ATTEMPT_ID]}
            return _json_response(200, {"node_name": "score-wer", "logs": "WER=0.042\n"})
        return _json_response(404, {"message": f"unhandled {method} {path}"})

    mock_http.set_handler(handler)

    md_file = tmp_path / "report-zh.md"
    assert (
        cli.main(
            [
                "eval",
                "report-export",
                "--run",
                RUN_ID,
                "--locale",
                "zh-CN",
                "--format",
                "markdown",
                "--out",
                str(md_file),
            ]
        )
        == 0
    )
    saved_meta = json.loads(capsys.readouterr().out)
    assert saved_meta["saved_to"] == str(md_file)
    assert "CEDAR 评估报告 (zh-CN)" in md_file.read_text(encoding="utf-8")

    # Markdown without --out returns valid JSON wrapping markdown
    assert cli.main(["eval", "report-export", "--run", RUN_ID, "--locale", "zh-CN", "--format", "markdown"]) == 0
    inline_md = json.loads(capsys.readouterr().out)
    assert "WER: 4.2%" in inline_md["markdown"]

    # JSON format without --out returns parsed report JSON
    assert cli.main(["eval", "report-export", "--run", RUN_ID, "--locale", "en", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["locale"] == "en"

    assert cli.main(["eval", "cancel", "--run", RUN_ID]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "cancelled"

    assert cli.main(["eval", "compare", "--left", RUN_ID, "--right", RUN_ID_2]) == 0
    assert json.loads(capsys.readouterr().out)["delta"]["wer"] == -0.02

    assert cli.main(["eval", "pipeline", "--run", RUN_ID, "--attempt", ATTEMPT_ID]) == 0
    assert json.loads(capsys.readouterr().out)["nodes"][0]["name"] == "score-wer"

    assert cli.main(["eval", "logs", "--run", RUN_ID, "--node", "score-wer", "--attempt", ATTEMPT_ID]) == 0
    assert "WER=0.042" in json.loads(capsys.readouterr().out)["logs"]


# ---------------------------------------------------------------------------
# 7. Task (claim, submit, review), Dialogue (validate, diff, export), Runner & Model
# ---------------------------------------------------------------------------


def test_task_dialogue_runner_and_model_commands(
    mock_http: FakeHTTPTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _configure_env_session(monkeypatch)

    def handler(
        method: str, path: str, query: dict[str, list[str]], headers: dict[str, str], body: bytes
    ) -> tuple[int, bytes, dict[str, str]]:
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/batches/{BATCH_ID}/claims/next":
            req = json.loads(body.decode("utf-8"))
            if req.get("count") == 9:
                return 204, b"", {}
            return _json_response(200, {"mode": "single", "attempts": [{"id": ATTEMPT_ID, "lease_generation": 1}]})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/attempts/{ATTEMPT_ID}/submit":
            req = json.loads(body.decode("utf-8"))
            assert req["lease_generation"] == 1
            assert req["payload"] == {"transcript": "hello"}
            return _json_response(200, {"work_item_lifecycle": "in_progress"})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/attempts/{ATTEMPT_ID}/review":
            req = json.loads(body.decode("utf-8"))
            return _json_response(
                200,
                {
                    "approved": req["approved"],
                    "return_to_step_id": req.get("return_to_step_id"),
                    "return_reason": req.get("return_reason"),
                },
            )
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/dialogue/validate":
            req = json.loads(body.decode("utf-8"))
            return _json_response(200, {"valid": bool(req["graph"].get("nodes")), "errors": []})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/dialogue/diff":
            req = json.loads(body.decode("utf-8"))
            return _json_response(200, {"identical": req["left"] == req["right"]})
        if method == "POST" and path == f"/api/workspaces/{WS_ID}/dialogue/export":
            req = json.loads(body.decode("utf-8"))
            assert req["revision_ids"] == ["rev-1", "rev-2"]
            return _json_response(
                200,
                {
                    "manifest": {"schema": "cedar-exchange-v1", "count": 2},
                    "samples_jsonl": '{"id":"s1"}\n',
                    "conversations_jsonl": '{"id":"c1"}\n',
                },
            )
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/runners":
            return _json_response(200, [{"id": "runner-1", "name": "asr-wer"}])
        if method == "GET" and path == f"/api/workspaces/{WS_ID}/models":
            return _json_response(200, [{"id": "model-1", "name": "whisper-large"}])
        return _json_response(404, {"message": f"unhandled {method} {path}"})

    mock_http.set_handler(handler)

    # task claim (200 & 204)
    assert cli.main(["task", "claim", "--batch", BATCH_ID, "--step", STEP_ID]) == 0
    assert json.loads(capsys.readouterr().out)["attempts"][0]["id"] == ATTEMPT_ID

    assert cli.main(["task", "claim", "--batch", BATCH_ID, "--step", STEP_ID, "--count", "9"]) == 0
    assert json.loads(capsys.readouterr().out)["empty"] is True

    # task submit
    ann_file = tmp_path / "ann.json"
    ann_file.write_text(json.dumps({"transcript": "hello"}), encoding="utf-8")
    assert cli.main(["task", "submit", "--attempt", ATTEMPT_ID, "--generation", "1", "--payload", str(ann_file)]) == 0
    assert json.loads(capsys.readouterr().out)["work_item_lifecycle"] == "in_progress"

    # task review (approved & reject)
    assert cli.main(["task", "review", "--attempt", ATTEMPT_ID, "--generation", "2", "--approved"]) == 0
    assert json.loads(capsys.readouterr().out)["approved"] is True

    assert (
        cli.main(
            [
                "task",
                "review",
                "--attempt",
                ATTEMPT_ID,
                "--generation",
                "2",
                "--reject",
                "--return-to-step",
                STEP_ID,
                "--reason",
                "missing punctuation",
                "--idempotency-key",
                "rev-key-1",
            ]
        )
        == 0
    )
    rej_out = json.loads(capsys.readouterr().out)
    assert rej_out["approved"] is False
    assert rej_out["return_to_step_id"] == STEP_ID
    assert rej_out["return_reason"] == "missing punctuation"

    # dialogue validate / diff / export
    g1 = tmp_path / "g1.json"
    g2 = tmp_path / "g2.json"
    g1.write_text(json.dumps({"nodes": [{"id": "n1"}]}), encoding="utf-8")
    g2.write_text(json.dumps({"nodes": []}), encoding="utf-8")

    assert cli.main(["dialogue", "validate", str(g1)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True
    assert cli.main(["dialogue", "validate", str(g2)]) == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False

    assert cli.main(["dialogue", "diff", str(g1), str(g1)]) == 0
    assert json.loads(capsys.readouterr().out)["identical"] is True
    assert cli.main(["dialogue", "diff", str(g1), str(g2)]) == 1
    assert json.loads(capsys.readouterr().out)["identical"] is False

    out_dir = tmp_path / "exchange_out"
    assert cli.main(["dialogue", "export", "--revisions", "rev-1,rev-2", "--out-dir", str(out_dir)]) == 0
    assert json.loads(capsys.readouterr().out)["manifest"]["count"] == 2
    assert (out_dir / "manifest.json").exists()
    assert (out_dir / "samples.jsonl").read_text(encoding="utf-8") == '{"id":"s1"}\n'
    assert (out_dir / "conversations.jsonl").read_text(encoding="utf-8") == '{"id":"c1"}\n'

    # runner list & model list
    assert cli.main(["runner", "list"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "asr-wer"

    assert cli.main(["model", "list"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "whisper-large"


# ---------------------------------------------------------------------------
# 8. Standalone zipapp bundle (.pyz) verification
# ---------------------------------------------------------------------------


def test_zipapp_bundle_standalone_help_version_and_exit_code(tmp_path: Path) -> None:
    bundle_path = tmp_path / "cedar-cli.pyz"
    built = build_cli_zipapp(bundle_path)
    assert built.exists()

    # Run from tmp_path with clean PYTHONPATH to guarantee zero repo/third-party dependency
    clean_env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "CEDAR_TOKEN", "CEDAR_WORKSPACE"}}
    clean_env["CEDAR_CONFIG_DIR"] = str(tmp_path / "bundle-cfg")

    ver = subprocess.run(
        [sys.executable, str(bundle_path), "--version"],
        cwd=tmp_path,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ver.returncode == 0, ver.stderr
    assert ver.stdout.strip() == "cedar 1.0.2"

    top_commands = [
        "health",
        "login",
        "whoami",
        "logout",
        "workspace",
        "template",
        "project",
        "task",
        "dialogue",
        "dataset",
        "job",
        "runner",
        "model",
        "eval",
    ]
    for cmd in top_commands:
        res = subprocess.run(
            [sys.executable, str(bundle_path), cmd, "--help"],
            cwd=tmp_path,
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"{cmd} --help failed: {res.stderr}"

    # Verify non-zero exit code propagation from zipapp (e.g. unauthenticated whoami)
    unauth = subprocess.run(
        [sys.executable, str(bundle_path), "whoami"],
        cwd=tmp_path,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert unauth.returncode == 1
    assert "Not logged in" in unauth.stderr
