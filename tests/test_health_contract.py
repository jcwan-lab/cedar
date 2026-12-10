import io
import json
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from apps.cli import __main__ as cli


def test_cli_accepts_api_health_response(capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
        response.raise_for_status()
    with (
        patch.object(sys, "argv", ["cedar", "health"]),
        patch.object(cli, "urlopen", return_value=io.BytesIO(response.content)) as request,
    ):
        assert cli.main() == 0
    request.assert_called_once_with("http://127.0.0.1:8000/api/health", timeout=5)
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


@pytest.mark.parametrize("payload", [b"{}", b'{"status":true}', b'["ok"]', b"not-json"])
def test_cli_rejects_invalid_health_response(
    payload: bytes, capsys: pytest.CaptureFixture[str]
) -> None:
    with (
        patch.object(sys, "argv", ["cedar", "health"]),
        patch.object(cli, "urlopen", return_value=io.BytesIO(payload)),
    ):
        assert cli.main() == 1
    output = capsys.readouterr()
    assert output.err
    assert not output.out
