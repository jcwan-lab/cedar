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
    ev = subparsers.add_parser("eval", help="Submit Argo evaluation runs, trigger/rerun, and inspect reports")
    e_sub = ev.add_subparsers(dest="eval_command", required=True)

    e_list = e_sub.add_parser("list", help="List accessible evaluation runs")
    e_list.add_argument("--workspace", default=None)
    e_list.add_argument("--api-url", type=api_url, default=None)

    e_run = e_sub.add_parser("run", help="Submit a new evaluation run on a frozen test dataset version")
    e_run.add_argument("--dataset-version", required=True)
    e_run.add_argument("--model-version", required=True)
    e_run.add_argument("--runner-version", required=True)
    e_run.add_argument("--inputs", default="{}", help="JSON object of declared runner business inputs")
    e_run.add_argument("--workspace", default=None)
    e_run.add_argument("--api-url", type=api_url, default=None)

    e_status = e_sub.add_parser("status", help="Inspect evaluation run status and attempts")
    e_status.add_argument("--run", required=True)
    e_status.add_argument("--workspace", default=None)
    e_status.add_argument("--api-url", type=api_url, default=None)

    e_rep = e_sub.add_parser("report", help="Fetch evaluation metrics, alerts, and per-sample predictions")
    e_rep.add_argument("--run", required=True)
    e_rep.add_argument("--attempt", default=None)
    e_rep.add_argument("--workspace", default=None)
    e_rep.add_argument("--api-url", type=api_url, default=None)

    e_trig = e_sub.add_parser("trigger", help="Immediately trigger a queued evaluation run")
    e_trig.add_argument("--run", required=True)
    e_trig.add_argument("--workspace", default=None)
    e_trig.add_argument("--api-url", type=api_url, default=None)

    e_rerun = e_sub.add_parser("rerun", help="Launch a new attempt for an evaluation run")
    e_rerun.add_argument("--run", required=True)
    e_rerun.add_argument("--workspace", default=None)
    e_rerun.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace(override: str | None) -> str | None:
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
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", f"/api/workspaces/{ws_id}/evaluations", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list evaluations: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to list evaluations: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_submit(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    try:
        inputs_obj = json.loads(args.inputs)
        if not isinstance(inputs_obj, dict):
            raise ValueError("--inputs must be a JSON object")
    except ValueError as error:
        print(f"Invalid --inputs JSON: {error}", file=sys.stderr)
        return 1

    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/evaluations",
            token=token,
            payload={
                "dataset_version_id": args.dataset_version,
                "model_version_id": args.model_version,
                "runner_version_id": args.runner_version,
                "inputs": inputs_obj,
            },
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to submit evaluation: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to submit evaluation: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_status(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}",
            token=token,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch evaluation status: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to fetch evaluation status: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_report(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    query = f"?attempt_id={args.attempt}" if args.attempt else ""
    try:
        status_code, body = request_fn(
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/report{query}",
            token=token,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch evaluation report: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to fetch evaluation report: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def _post_eval_action(args: argparse.Namespace, request_fn: RequestFn, action: str) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/{action}",
            token=token,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to {action} evaluation: {error}", file=sys.stderr)
        return 1
    if status_code not in (200, 201) or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to {action} evaluation: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_trigger(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _post_eval_action(args, request_fn, "trigger")


def run_rerun(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _post_eval_action(args, request_fn, "rerun")
