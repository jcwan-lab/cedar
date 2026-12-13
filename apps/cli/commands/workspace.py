from __future__ import annotations

import argparse
from http.client import HTTPException
import json
import sys
from typing import TYPE_CHECKING
from urllib.error import URLError

from apps.cli.common import add_common_args, call_api, format_api_error, resolve_session
from apps.cli.config import load_saved_session, save_session

if TYPE_CHECKING:
    from apps.cli.common import RequestFn


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    workspace = subparsers.add_parser("workspace", help="List or switch active workspaces")
    ws_sub = workspace.add_subparsers(dest="workspace_command", required=True)
    ws_list = ws_sub.add_parser("list", help="List accessible workspaces")
    add_common_args(ws_list, with_workspace=False)
    ws_use = ws_sub.add_parser("use", help="Switch active workspace by slug or ID")
    ws_use.add_argument("workspace", help="Workspace slug or UUID")
    add_common_args(ws_use, with_workspace=False)


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            "/api/auth/session",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list workspaces: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to list workspaces: {format_api_error(status_code, body)}", file=sys.stderr)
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
    creds = resolve_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    target = args.workspace
    timeout = getattr(args, "timeout", None)

    try:
        status_code, session_body = call_api(
            request_fn,
            base_url,
            "GET",
            "/api/auth/session",
            token=token,
            timeout=timeout,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to resolve workspace: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(session_body, dict):
        print(f"Session invalid: {format_api_error(status_code, session_body)}", file=sys.stderr)
        return 1

    workspace_id = target
    for ws in session_body.get("workspaces", []):
        if ws.get("slug") == target or ws.get("id") == target:
            workspace_id = ws["id"]
            break

    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            "/api/auth/active-workspace",
            token=token,
            payload={"workspace_id": workspace_id},
            timeout=timeout,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to switch workspace: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to switch workspace: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    saved = load_saved_session() or {}
    saved["active_workspace_id"] = body.get("active_workspace_id")
    save_session(saved)
    print(json.dumps({"active_workspace_id": body.get("active_workspace_id")}))
    return 0
