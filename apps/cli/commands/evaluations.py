from __future__ import annotations

import argparse
from http.client import HTTPException
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING
from urllib.error import URLError
from urllib.parse import quote

from apps.cli.client import api_download
from apps.cli.common import (
    add_common_args,
    build_query_string,
    call_api,
    call_download,
    format_api_error,
    resolve_session,
    resolve_workspace,
)

if TYPE_CHECKING:
    from apps.cli.common import DownloadFn, RequestFn


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ev = subparsers.add_parser("eval", help="Submit Argo evaluation runs, inspect pipelines/logs, and export reports")
    e_sub = ev.add_subparsers(dest="eval_command", required=True)

    e_list = e_sub.add_parser("list", help="List accessible evaluation runs")
    add_common_args(e_list)

    e_run = e_sub.add_parser("run", help="Submit a new evaluation run on a frozen test dataset version")
    e_run.add_argument("--dataset-version", required=True)
    e_run.add_argument("--model-version", required=True)
    e_run.add_argument("--runner-version", required=True)
    e_run.add_argument("--inputs", default="{}", help="JSON object of declared runner business inputs")
    add_common_args(e_run)

    e_status = e_sub.add_parser("status", help="Inspect evaluation run status and attempts")
    e_status.add_argument("--run", required=True)
    add_common_args(e_status)

    e_rep = e_sub.add_parser("report", help="Fetch evaluation metrics, alerts, and per-sample predictions")
    e_rep.add_argument("--run", required=True)
    e_rep.add_argument("--attempt", default=None)
    add_common_args(e_rep)

    e_rep_exp = e_sub.add_parser("report-export", help="Export a localized evaluation report (Markdown or JSON)")
    e_rep_exp.add_argument("--run", required=True, help="EvaluationRun UUID")
    e_rep_exp.add_argument("--locale", choices=["en", "zh-CN"], default="en")
    e_rep_exp.add_argument("--format", choices=["markdown", "json"], default="json")
    e_rep_exp.add_argument("--attempt", default=None, help="Optional Attempt UUID")
    e_rep_exp.add_argument("--out", default=None, help="Write exported report directly to a local file")
    add_common_args(e_rep_exp)

    e_trig = e_sub.add_parser("trigger", help="Immediately trigger a queued evaluation run")
    e_trig.add_argument("--run", required=True)
    add_common_args(e_trig)

    e_rerun = e_sub.add_parser("rerun", help="Launch a new attempt for an evaluation run")
    e_rerun.add_argument("--run", required=True)
    add_common_args(e_rerun)

    e_cancel = e_sub.add_parser("cancel", help="Cancel a queued or running evaluation run")
    e_cancel.add_argument("--run", required=True, help="EvaluationRun UUID")
    add_common_args(e_cancel)

    e_compare = e_sub.add_parser("compare", help="Compare two evaluation runs side by side")
    e_compare.add_argument("--left", required=True, help="Left EvaluationRun UUID")
    e_compare.add_argument("--right", required=True, help="Right EvaluationRun UUID")
    add_common_args(e_compare)

    e_pipe = e_sub.add_parser("pipeline", help="Inspect Argo DAG pipeline nodes and phases for an evaluation run")
    e_pipe.add_argument("--run", required=True, help="EvaluationRun UUID")
    e_pipe.add_argument("--attempt", default=None, help="Optional Attempt UUID")
    add_common_args(e_pipe)

    e_logs = e_sub.add_parser("logs", help="Fetch logs for a specific Argo pipeline node")
    e_logs.add_argument("--run", required=True, help="EvaluationRun UUID")
    e_logs.add_argument("--node", required=True, help="Argo node name")
    e_logs.add_argument("--attempt", default=None, help="Optional Attempt UUID")
    add_common_args(e_logs)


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
            f"/api/workspaces/{ws_id}/evaluations",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list evaluations: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list evaluations: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_submit(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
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
        status_code, body = call_api(
            request_fn,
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
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to submit evaluation: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        print(f"Failed to submit evaluation: {format_api_error(status_code, body)}", file=sys.stderr)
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
            f"/api/workspaces/{ws_id}/evaluations/{args.run}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch evaluation status: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch evaluation status: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_report(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string({"attempt_id": args.attempt})
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/report{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch evaluation report: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch evaluation report: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_report_export(
    args: argparse.Namespace,
    download_fn: DownloadFn = api_download,
) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string(
        {
            "locale": args.locale,
            "format": args.format,
            "attempt_id": getattr(args, "attempt", None),
        }
    )
    path = f"/api/workspaces/{ws_id}/evaluations/{args.run}/report/export{qs}"
    try:
        status_code, data, _headers = call_download(
            download_fn,
            base_url,
            path,
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to export evaluation report: {error}", file=sys.stderr)
        return 1
    if status_code != 200:
        print(f"Failed to export evaluation report: {format_api_error(status_code, data)}", file=sys.stderr)
        return 1

    out_path = getattr(args, "out", None)
    if out_path:
        dest = Path(out_path)
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        except OSError as error:
            print(f"Failed to write report to {dest}: {error}", file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    "run_id": args.run,
                    "locale": args.locale,
                    "format": args.format,
                    "saved_to": str(dest),
                    "bytes": len(data),
                }
            )
        )
        return 0

    if args.format == "markdown":
        text = data.decode("utf-8", errors="replace")
        print(
            json.dumps(
                {
                    "run_id": args.run,
                    "locale": args.locale,
                    "format": "markdown",
                    "markdown": text,
                }
            )
        )
        return 0

    try:
        parsed = json.loads(data.decode("utf-8"))
    except ValueError as error:
        print(f"Invalid JSON in exported report: {error}", file=sys.stderr)
        return 1
    print(json.dumps(parsed))
    return 0


def _post_eval_action(args: argparse.Namespace, request_fn: RequestFn, action: str) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/{action}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to {action} evaluation: {error}", file=sys.stderr)
        return 1
    if status_code not in (200, 201) or not isinstance(body, dict):
        print(f"Failed to {action} evaluation: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_trigger(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _post_eval_action(args, request_fn, "trigger")


def run_rerun(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _post_eval_action(args, request_fn, "rerun")


def run_cancel(args: argparse.Namespace, request_fn: RequestFn) -> int:
    return _post_eval_action(args, request_fn, "cancel")


def run_compare(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string({"left_run_id": args.left, "right_run_id": args.right})
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/compare{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to compare evaluations: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to compare evaluations: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_pipeline(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string({"attempt_id": args.attempt})
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/pipeline{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch evaluation pipeline: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch evaluation pipeline: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_logs(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string({"attempt_id": args.attempt})
    encoded_node = quote(args.node, safe="")
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/evaluations/{args.run}/nodes/{encoded_node}/logs{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch node logs: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch node logs: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0
