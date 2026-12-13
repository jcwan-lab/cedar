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
    proj = subparsers.add_parser("project", help="Inspect projects, batches, task queues, and accepted exports")
    p_sub = proj.add_subparsers(dest="project_command", required=True)

    p_list = p_sub.add_parser("list", help="List annotation projects in the active workspace")
    p_list.add_argument("--workspace", default=None)
    p_list.add_argument("--api-url", type=api_url, default=None)

    p_batches = p_sub.add_parser("batches", help="List batches belonging to a project")
    p_batches.add_argument("--project", required=True, help="Project UUID")
    p_batches.add_argument("--workspace", default=None)
    p_batches.add_argument("--api-url", type=api_url, default=None)

    p_queues = p_sub.add_parser("queues", help="Inspect My Tasks queues and per-step progress counts")
    p_queues.add_argument("--workspace", default=None)
    p_queues.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace(override: str | None) -> str | None:
    if override:
        return override
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print("No active workspace selected. Pass --workspace or run 'cedar workspace use'.", file=sys.stderr)
        return None
    return str(ws_id)


def _get_json(args: argparse.Namespace, request_fn: RequestFn, path_template: str, label: str) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", path_template.format(ws_id=ws_id), token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to {label}: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or body is None:
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to {label}: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _get_json(args, request_fn, "/api/workspaces/{ws_id}/projects", "list projects")


def run_batches(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _get_json(
        args,
        request_fn,
        f"/api/workspaces/{{ws_id}}/projects/{args.project}/batches",
        "list project batches",
    )


def run_queues(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _get_json(args, request_fn, "/api/workspaces/{ws_id}/tasks/projects", "list task queues")
