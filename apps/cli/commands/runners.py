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
from apps.cli.config import load_saved_session

RequestFn = Callable[..., tuple[int, dict[str, Any] | list[Any] | None]]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    runner = subparsers.add_parser("runner", help="Inspect registered Argo evaluation runners and versions")
    r_sub = runner.add_subparsers(dest="runner_command", required=True)
    r_list = r_sub.add_parser("list", help="List Argo runners and published WorkflowTemplate versions")
    r_list.add_argument("--workspace", default=None)
    r_list.add_argument("--api-url", type=api_url, default=None)

    model = subparsers.add_parser("model", help="Inspect registered models and pinned versions")
    m_sub = model.add_subparsers(dest="model_command", required=True)
    m_list = m_sub.add_parser("list", help="List candidate models and versions")
    m_list.add_argument("--workspace", default=None)
    m_list.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace(override: str | None) -> str | None:
    if override:
        return override
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print("No active workspace selected. Pass --workspace or run 'cedar workspace use'.", file=sys.stderr)
        return None
    return str(ws_id)


def _list_resource(args: argparse.Namespace, request_fn: RequestFn, endpoint: str, label: str) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", f"/api/workspaces/{ws_id}/{endpoint}", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list {label}: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to list {label}: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_runner_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _list_resource(args, request_fn, "runners", "runners")


def run_model_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _list_resource(args, request_fn, "models", "models")
