from __future__ import annotations

import argparse
from http.client import HTTPException
import json
import sys
import time
from typing import TYPE_CHECKING, Any
from urllib.error import URLError

from apps.cli.client import api_download
from apps.cli.common import (
    add_common_args,
    build_query_string,
    call_api,
    download_and_verify_artifact,
    format_api_error,
    positive_timeout,
    resolve_session,
    resolve_workspace,
)

if TYPE_CHECKING:
    from apps.cli.common import DownloadFn, RequestFn


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    proj = subparsers.add_parser("project", help="Inspect projects, batches, queues, metrics, and exports")
    p_sub = proj.add_subparsers(dest="project_command", required=True)

    p_list = p_sub.add_parser("list", help="List annotation projects in the active workspace")
    add_common_args(p_list)

    p_batches = p_sub.add_parser("batches", help="List batches belonging to a project")
    p_batches.add_argument("--project", required=True, help="Project UUID")
    add_common_args(p_batches)

    p_queues = p_sub.add_parser("queues", help="Inspect My Tasks queues and per-step progress counts")
    add_common_args(p_queues)

    p_overview = p_sub.add_parser("overview", help="Fetch project overview counts and progress summary")
    p_overview.add_argument("--project", required=True, help="Project UUID")
    add_common_args(p_overview)

    p_details = p_sub.add_parser("details", help="Query project work-item details with optional filters")
    p_details.add_argument("--project", required=True, help="Project UUID")
    p_details.add_argument("--batch", default=None, help="Filter by batch UUID")
    p_details.add_argument("--step", default=None, help="Filter by step UUID")
    p_details.add_argument("--status", default=None, help="Filter by status")
    p_details.add_argument("--search", default=None, help="Search by sample key or text")
    p_details.add_argument("--user", default=None, help="Filter by user UUID")
    add_common_args(p_details)

    p_metrics = p_sub.add_parser("metrics", help="Fetch project throughput and quality metrics")
    p_metrics.add_argument("--project", required=True, help="Project UUID")
    p_metrics.add_argument("--batch", default=None, help="Filter by batch UUID")
    p_metrics.add_argument("--step", default=None, help="Filter by step UUID")
    p_metrics.add_argument("--search", default=None, help="Search query filter")
    p_metrics.add_argument("--user", default=None, help="Filter by user UUID")
    add_common_args(p_metrics)

    p_exports = p_sub.add_parser("exports", help="List asynchronous export/migration tasks for a project")
    p_exports.add_argument("--project", required=True, help="Project UUID")
    add_common_args(p_exports)

    p_export = p_sub.add_parser("export", help="Create an asynchronous project download or dataset migration export")
    p_export.add_argument("--project", required=True, help="Project UUID")
    p_export.add_argument("--mode", choices=["download", "migrate"], required=True)
    p_export.add_argument("--batch", default=None, help="Optional batch UUID filter")
    p_export.add_argument(
        "--status",
        choices=["all", "accepted", "completed", "in_progress", "returned"],
        default="all",
    )
    p_export.add_argument("--search", default=None, help="Optional search filter")
    p_export.add_argument("--format", choices=["jsonl", "csv"], default="jsonl")
    p_export.add_argument("--target-dataset", default=None, help="Target Dataset UUID (for migrate mode)")
    p_export.add_argument("--no-attachments", action="store_true", help="Exclude media attachments from ZIP archive")
    p_export.add_argument("--no-wait", action="store_true", help="Return immediately without polling for completion")
    p_export.add_argument(
        "--timeout",
        type=positive_timeout,
        default=60.0,
        help="Polling timeout in seconds (default: 60)",
    )
    p_export.add_argument("--out", default=None, help="Save exported ZIP to local file and verify SHA-256")
    add_common_args(p_export, with_timeout=False)


def _get_json(args: argparse.Namespace, request_fn: RequestFn, path_template: str, label: str) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    timeout = getattr(args, "timeout", None)
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            path_template.format(ws_id=ws_id),
            token=token,
            timeout=timeout,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to {label}: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or body is None:
        print(f"Failed to {label}: {format_api_error(status_code, body)}", file=sys.stderr)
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


def run_overview(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _get_json(
        args,
        request_fn,
        f"/api/workspaces/{{ws_id}}/projects/{args.project}/overview",
        "fetch project overview",
    )


def run_details(args: argparse.Namespace, request_fn: RequestFn) -> int:
    qs = build_query_string(
        {
            "batch_id": args.batch,
            "step_id": args.step,
            "status": args.status,
            "search": args.search,
            "user_id": args.user,
        }
    )
    return _get_json(
        args,
        request_fn,
        f"/api/workspaces/{{ws_id}}/projects/{args.project}/details{qs}",
        "fetch project details",
    )


def run_metrics(args: argparse.Namespace, request_fn: RequestFn) -> int:
    qs = build_query_string(
        {
            "batch_id": args.batch,
            "step_id": args.step,
            "search": args.search,
            "user_id": args.user,
        }
    )
    return _get_json(
        args,
        request_fn,
        f"/api/workspaces/{{ws_id}}/projects/{args.project}/metrics{qs}",
        "fetch project metrics",
    )


def run_exports(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _get_json(
        args,
        request_fn,
        f"/api/workspaces/{{ws_id}}/projects/{args.project}/exports",
        "list project exports",
    )


def run_export(
    args: argparse.Namespace,
    request_fn: RequestFn,
    download_fn: DownloadFn = api_download,
) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds

    payload: dict[str, Any] = {
        "mode": args.mode,
        "status": args.status,
        "format": args.format,
        "include_attachments": not getattr(args, "no_attachments", False),
    }
    if args.batch:
        payload["batch_id"] = args.batch
    if args.search is not None:
        payload["search"] = args.search
    if args.target_dataset:
        payload["target_dataset_id"] = args.target_dataset

    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/projects/{args.project}/export",
            token=token,
            payload=payload,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Project export failed: {error}", file=sys.stderr)
        return 1

    if status_code not in (200, 201) or not isinstance(body, dict):
        print(f"Project export failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    export_id = body.get("id")
    poll_timeout = float(getattr(args, "timeout", 60.0))
    if not getattr(args, "no_wait", False) and export_id and body.get("status") in ("pending", "running"):
        deadline = time.monotonic() + poll_timeout
        while True:
            try:
                p_code, p_body = call_api(
                    request_fn,
                    base_url,
                    "GET",
                    f"/api/workspaces/{ws_id}/projects/{args.project}/exports/{export_id}",
                    token=token,
                )
            except (OSError, URLError, HTTPException, ValueError) as error:
                print(f"Project export poll failed: {error}", file=sys.stderr)
                return 1
            if p_code != 200 or not isinstance(p_body, dict):
                print(
                    f"Project export poll failed: {format_api_error(p_code, p_body)}",
                    file=sys.stderr,
                )
                return 1
            body = p_body
            if body.get("status") in ("ready", "failed"):
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(
                    f"Project export timed out after {poll_timeout:g}s "
                    f"(status={body.get('status')}, export_id={export_id}, job_id={body.get('job_id')}).",
                    file=sys.stderr,
                )
                return 1
            time.sleep(min(0.25, remaining))

    if body.get("status") == "failed":
        err = body.get("error_message") or "background project export failed"
        print(
            f"Project export failed: {err} (export_id={body.get('id')}, job_id={body.get('job_id')})",
            file=sys.stderr,
        )
        return 1

    out_path = getattr(args, "out", None)
    if out_path:
        download_url = body.get("download_url")
        if body.get("status") != "ready" or not isinstance(download_url, str) or not download_url:
            print(
                f"Cannot download artifact to {out_path}: export status is '{body.get('status')}' "
                f"and no download_url is available (export_id={body.get('id')}, job_id={body.get('job_id')}).",
                file=sys.stderr,
            )
            return 1
        ok, info = download_and_verify_artifact(
            download_fn,
            base_url,
            download_url,
            out_path,
            token=token,
            expected_digest=body.get("artifact_digest"),
        )
        if not ok:
            print(str(info), file=sys.stderr)
            return 1
        assert isinstance(info, dict)
        body = {**body, **info}

    print(json.dumps(body))
    return 0
