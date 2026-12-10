from __future__ import annotations

import argparse
from collections.abc import Callable
from http.client import HTTPException
import json
import sys
from typing import Any
from urllib.error import URLError

from apps.cli.client import api_url
from apps.cli.commands.auth import require_saved_session
from apps.cli.config import load_saved_session, save_session

RequestFn = Callable[..., tuple[int, dict[str, Any] | None]]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    workspace = subparsers.add_parser("workspace", help="List or switch active workspaces")
    ws_sub = workspace.add_subparsers(dest="workspace_command", required=True)
    ws_list = ws_sub.add_parser("list", help="List accessible workspaces")
    ws_list.add_argument("--api-url", type=api_url, default=None)
    ws_use = ws_sub.add_parser("use", help="Switch active workspace by slug or ID")
    ws_use.add_argument("workspace", help="Workspace slug or UUID")
    ws_use.add_argument("--api-url", type=api_url, default=None)


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", "/api/auth/session", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list workspaces: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to list workspaces: {msg}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "active_workspace_id": body.get("active_workspace_id"),
                "workspaces": body.get("workspaces", []),
            }
        )
    )
    return 0


def run_use(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    target = args.workspace

    try:
        status_code, session_body = request_fn(base_url, "GET", "/api/auth/session", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to resolve workspace: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(session_body, dict):
        msg = session_body.get("message") if isinstance(session_body, dict) else f"HTTP {status_code}"
        print(f"Session invalid: {msg}", file=sys.stderr)
        return 1

    workspace_id = target
    for ws in session_body.get("workspaces", []):
        if ws.get("slug") == target or ws.get("id") == target:
            workspace_id = ws["id"]
            break

    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            "/api/auth/active-workspace",
            token=token,
            payload={"workspace_id": workspace_id},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to switch workspace: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to switch workspace: {msg}", file=sys.stderr)
        return 1

    saved = load_saved_session() or {}
    saved["active_workspace_id"] = body.get("active_workspace_id")
    save_session(saved)
    print(json.dumps({"active_workspace_id": body.get("active_workspace_id")}))
    return 0
