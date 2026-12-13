from __future__ import annotations

import argparse
from http.client import HTTPException
import json
import sys
from typing import TYPE_CHECKING
from urllib.error import URLError

from apps.cli.common import (
    add_common_args,
    build_query_string,
    call_api,
    format_api_error,
    resolve_session,
    resolve_workspace,
)

if TYPE_CHECKING:
    from apps.cli.common import RequestFn

JOB_STATUS_CHOICES = [
    "awaiting_dispatch",
    "queued",
    "running",
    "retry_wait",
    "succeeded",
    "failed",
]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    job = subparsers.add_parser("job", help="Inspect unified background jobs and execution timelines")
    j_sub = job.add_subparsers(dest="job_command", required=True)

    j_list = j_sub.add_parser("list", help="List background jobs in the active workspace")
    j_list.add_argument("--subject-type", default=None, help="Filter by subject type (e.g. export, project_export)")
    j_list.add_argument("--subject-id", default=None, help="Filter by subject ID")
    j_list.add_argument("--status", choices=JOB_STATUS_CHOICES, default=None, help="Filter by job status")
    j_list.add_argument("--limit", type=int, default=None, help="Maximum number of jobs to return (1-200)")
    add_common_args(j_list)

    j_status = j_sub.add_parser("status", help="Inspect a background job's progress, status, and event timeline")
    j_status.add_argument("--job", required=True, help="BackgroundJob UUID")
    add_common_args(j_status)


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string(
        {
            "subject_type": args.subject_type,
            "subject_id": args.subject_id,
            "status": args.status,
            "limit": args.limit,
        }
    )
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/jobs{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list jobs: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list jobs: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_status(args: argparse.Namespace, request_fn: RequestFn) -> int:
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
            f"/api/workspaces/{ws_id}/jobs/{args.job}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch job status: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch job status: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0
