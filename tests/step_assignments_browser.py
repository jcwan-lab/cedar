"""Optional loopback check after the Web build. Requires Chrome and playwright-core on NODE_PATH."""

import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from test_workflow import _bootstrap_env
from test_workflow import clean_workflow_db as clean_workflow_db

from apps.api.main import create_app


def test_assignment_ui() -> None:
    app = create_app()
    password = secrets.token_urlsafe(20) + "Aa1!"
    with TestClient(app) as api:
        env = _bootstrap_env(api)
        base = f"/api/workspaces/{env['ws_id']}"
        auth = env["admin_h"]
        group = api.post(
            base + "/groups", headers=auth, json={"name": "Labellers"}
        ).json()
        assert api.post(
            base + "/groups/" + group["id"] + "/members",
            headers=auth,
            json={"user_id": env["users"]["ann1"]["id"]},
        ).is_success
        assert api.post(
            f"/api/admin/users/{env['admin_id']}/reset-password",
            headers=auth,
            json={"password": password},
        ).is_success
    app.mount("/assets", StaticFiles(directory="apps/web/dist/assets"))

    @app.get("/{rest:path}")
    def home(rest: str) -> FileResponse:
        return FileResponse("apps/web/dist/index.html")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="warning")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_suffix(".mjs")),
                    str(sock.getsockname()[1]),
                ],
                input=password,
                text=True,
                check=True,
                timeout=55,
            )
        finally:
            server.should_exit = True
            thread.join(timeout=5)
