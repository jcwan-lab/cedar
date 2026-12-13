from __future__ import annotations

import argparse
from http.client import HTTPException
import json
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
    runner = subparsers.add_parser("runner", help="Inspect registered Argo evaluation runners and versions")
    r_sub = runner.add_subparsers(dest="runner_command", required=True)
    r_list = r_sub.add_parser("list", help="List Argo runners and published WorkflowTemplate versions")
    add_common_args(r_list)

    model = subparsers.add_parser("model", help="Inspect registered models and pinned versions")
    m_sub = model.add_subparsers(dest="model_command", required=True)
    m_list = m_sub.add_parser("list", help="List candidate models and versions")
    add_common_args(m_list)


def _list_resource(args: argparse.Namespace, request_fn: RequestFn, endpoint: str, label: str) -> int:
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
            f"/api/workspaces/{ws_id}/{endpoint}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list {label}: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list {label}: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_runner_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _list_resource(args, request_fn, "runners", "runners")


def run_model_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _list_resource(args, request_fn, "models", "models")
