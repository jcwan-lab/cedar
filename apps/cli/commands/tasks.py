from __future__ import annotations

import argparse
from collections.abc import Callable
from http.client import HTTPException
import json
from pathlib import Path
import sys
from typing import Any
from urllib.error import URLError
from uuid import uuid4

from apps.cli.client import api_url
from apps.cli.commands.auth import require_saved_session
from apps.cli.config import load_saved_session

RequestFn = Callable[..., tuple[int, dict[str, Any] | list[Any] | None]]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    task = subparsers.add_parser("task", help="Claim and submit annotation/review tasks")
    t_sub = task.add_subparsers(dest="task_command", required=True)

    claim = t_sub.add_parser("claim", help="Claim the next attempt in a batch step")
    claim.add_argument("--batch", required=True, help="Batch UUID")
    claim.add_argument("--step", required=True, help="BatchStep UUID")
    claim.add_argument("--count", type=int, default=1)
    claim.add_argument("--idempotency-key", default=None)
    claim.add_argument("--workspace", default=None)
    claim.add_argument("--api-url", type=api_url, default=None)

    submit = t_sub.add_parser("submit", help="Submit an annotation payload for a claimed attempt")
    submit.add_argument("--attempt", required=True, help="StepAttempt UUID")
    submit.add_argument("--generation", type=int, required=True, help="Active lease generation")
    submit.add_argument("--payload", required=True, help="Path to annotation JSON file")
    submit.add_argument("--idempotency-key", default=None)
    submit.add_argument("--workspace", default=None)
    submit.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace(override: str | None) -> str | None:
    if override:
        return override
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print("No active workspace selected. Pass --workspace or run 'cedar workspace use'.", file=sys.stderr)
        return None
    return str(ws_id)


def run_claim(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    idem = args.idempotency_key or f"cli-claim-{uuid4().hex}"
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/batches/{args.batch}/claims/next",
            token=token,
            payload={"step_id": args.step, "idempotency_key": idem, "count": args.count},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Claim failed: {error}", file=sys.stderr)
        return 1

    if status_code == 204:
        print(json.dumps({"empty": True, "attempts": []}))
        return 0
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Claim failed: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_submit(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    try:
        payload_data = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Failed to read payload JSON: {error}", file=sys.stderr)
        return 1
    if not isinstance(payload_data, dict):
        print("Payload JSON must be an object", file=sys.stderr)
        return 1

    base_url, token = creds
    idem = args.idempotency_key or f"cli-submit-{uuid4().hex}"
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/attempts/{args.attempt}/submit",
            token=token,
            payload={
                "payload": payload_data,
                "lease_generation": args.generation,
                "idempotency_key": idem,
            },
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Submit failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Submit failed: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0
