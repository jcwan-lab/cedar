from __future__ import annotations

import argparse
from http.client import HTTPException
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any
from urllib.error import URLError
from uuid import uuid4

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
    task = subparsers.add_parser("task", help="Claim, submit, and review annotation/review tasks")
    t_sub = task.add_subparsers(dest="task_command", required=True)

    claim = t_sub.add_parser("claim", help="Claim the next attempt in a batch step")
    claim.add_argument("--batch", required=True, help="Batch UUID")
    claim.add_argument("--step", required=True, help="BatchStep UUID")
    claim.add_argument("--count", type=int, default=1)
    claim.add_argument("--idempotency-key", default=None)
    add_common_args(claim)

    submit = t_sub.add_parser("submit", help="Submit an annotation payload for a claimed attempt")
    submit.add_argument("--attempt", required=True, help="StepAttempt UUID")
    submit.add_argument("--generation", type=int, required=True, help="Active lease generation")
    submit.add_argument("--payload", required=True, help="Path to annotation JSON file")
    submit.add_argument("--idempotency-key", default=None)
    add_common_args(submit)

    review = t_sub.add_parser("review", help="Approve or reject a claimed review/acceptance attempt")
    review.add_argument("--attempt", required=True, help="StepAttempt UUID")
    review.add_argument("--generation", type=int, required=True, help="Active lease generation")
    decision = review.add_mutually_exclusive_group(required=True)
    decision.add_argument("--approved", action="store_true", help="Approve this attempt")
    decision.add_argument("--reject", action="store_true", help="Reject and return this attempt")
    review.add_argument("--return-to-step", default=None, help="Target BatchStep UUID when rejecting")
    review.add_argument("--reason", default=None, help="Optional return/review reason")
    review.add_argument("--idempotency-key", default=None)
    add_common_args(review)


def run_claim(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    idem = args.idempotency_key or f"cli-claim-{uuid4().hex}"
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/batches/{args.batch}/claims/next",
            token=token,
            payload={"step_id": args.step, "idempotency_key": idem, "count": args.count},
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Claim failed: {error}", file=sys.stderr)
        return 1

    if status_code == 204:
        print(json.dumps({"empty": True, "attempts": []}))
        return 0
    if status_code != 200 or not isinstance(body, dict):
        print(f"Claim failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_submit(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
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
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/attempts/{args.attempt}/submit",
            token=token,
            payload={
                "payload": payload_data,
                "lease_generation": args.generation,
                "idempotency_key": idem,
            },
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Submit failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        print(f"Submit failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_review(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    idem = args.idempotency_key or f"cli-review-{uuid4().hex}"
    payload: dict[str, Any] = {
        "approved": bool(args.approved),
        "lease_generation": args.generation,
        "idempotency_key": idem,
    }
    if args.return_to_step:
        payload["return_to_step_id"] = args.return_to_step
    if args.reason is not None:
        payload["return_reason"] = args.reason

    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/attempts/{args.attempt}/review",
            token=token,
            payload=payload,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Review failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        print(f"Review failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0
