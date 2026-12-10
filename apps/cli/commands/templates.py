from __future__ import annotations

import argparse
from collections.abc import Callable
from http.client import HTTPException
import json
from pathlib import Path
import sys
from typing import Any
from urllib.error import URLError

from apps.cli.client import api_url
from apps.cli.commands.auth import require_saved_session
from apps.cli.config import load_saved_session

RequestFn = Callable[..., tuple[int, dict[str, Any] | list[Any] | None]]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    tpl = subparsers.add_parser("template", help="List, publish, and validate annotation templates")
    tpl_sub = tpl.add_subparsers(dest="template_command", required=True)

    t_list = tpl_sub.add_parser("list", help="List templates accessible in the active workspace")
    t_list.add_argument("--workspace", default=None, help="Override workspace UUID")
    t_list.add_argument("--api-url", type=api_url, default=None)

    t_pub = tpl_sub.add_parser("publish", help="Publish a draft template version")
    t_pub.add_argument("--template", required=True, help="Template UUID")
    t_pub.add_argument("--version", required=True, help="Template version UUID")
    t_pub.add_argument("--workspace", default=None, help="Override workspace UUID")
    t_pub.add_argument("--api-url", type=api_url, default=None)

    t_val = tpl_sub.add_parser("validate", help="Validate a JSON sample file against a template version")
    t_val.add_argument("--template", required=True, help="Template UUID")
    t_val.add_argument("--version", required=True, help="Template version UUID")
    t_val.add_argument("--sample", required=True, help="Path to sample JSON file with input/annotation keys")
    t_val.add_argument("--workspace", default=None, help="Override workspace UUID")
    t_val.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace_id(override: str | None) -> str | None:
    if override:
        return override
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print("No active workspace selected. Pass --workspace or run 'cedar workspace use'.", file=sys.stderr)
        return None
    return str(ws_id)


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    ws_id = _resolve_workspace_id(args.workspace)
    if ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", f"/api/workspaces/{ws_id}/templates", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list templates: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to list templates: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_publish(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    ws_id = _resolve_workspace_id(args.workspace)
    if ws_id is None:
        return 1
    base_url, token = creds
    path = f"/api/workspaces/{ws_id}/templates/{args.template}/versions/{args.version}/publish"
    try:
        status_code, body = request_fn(base_url, "POST", path, token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to publish template version: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to publish template version: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_validate(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    ws_id = _resolve_workspace_id(args.workspace)
    if ws_id is None:
        return 1

    try:
        sample_payload = json.loads(Path(args.sample).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Failed to read sample JSON: {error}", file=sys.stderr)
        return 1
    if not isinstance(sample_payload, dict) or "input" not in sample_payload:
        print("Sample JSON must be an object containing an 'input' key", file=sys.stderr)
        return 1

    base_url, token = creds
    path = f"/api/workspaces/{ws_id}/templates/{args.template}/versions/{args.version}/validate-sample"
    try:
        status_code, body = request_fn(base_url, "POST", path, token=token, payload=sample_payload)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Sample validation request failed: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Sample validation failed: {msg}", file=sys.stderr)
        return 1

    print(json.dumps(body))
    return 0 if body.get("valid") is True else 1
