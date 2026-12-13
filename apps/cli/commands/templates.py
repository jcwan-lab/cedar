from __future__ import annotations

import argparse
from http.client import HTTPException
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING
from urllib.error import URLError

from apps.cli.common import (
    add_common_args,
    call_api,
    format_api_error,
    resolve_session,
    resolve_workspace,
)

if TYPE_CHECKING:
    from apps.cli.common import RequestFn


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    tpl = subparsers.add_parser("template", help="List, publish, and validate annotation templates")
    tpl_sub = tpl.add_subparsers(dest="template_command", required=True)

    t_list = tpl_sub.add_parser("list", help="List templates accessible in the active workspace")
    add_common_args(t_list)

    t_pub = tpl_sub.add_parser("publish", help="Publish a draft template version")
    t_pub.add_argument("--template", required=True, help="Template UUID")
    t_pub.add_argument("--version", required=True, help="Template version UUID")
    add_common_args(t_pub)

    t_val = tpl_sub.add_parser("validate", help="Validate a JSON sample file against a template version")
    t_val.add_argument("--template", required=True, help="Template UUID")
    t_val.add_argument("--version", required=True, help="Template version UUID")
    t_val.add_argument("--sample", required=True, help="Path to sample JSON file with input/annotation keys")
    add_common_args(t_val)


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/templates",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list templates: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list templates: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_publish(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    path = f"/api/workspaces/{ws_id}/templates/{args.template}/versions/{args.version}/publish"
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            path,
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to publish template version: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to publish template version: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_validate(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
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
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            path,
            token=token,
            payload=sample_payload,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Sample validation request failed: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Sample validation failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    print(json.dumps(body))
    return 0 if body.get("valid") is True else 1
