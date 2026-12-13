from __future__ import annotations

import argparse
from http.client import HTTPException
import json
from pathlib import Path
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
    ds = subparsers.add_parser("dataset", help="List datasets, folders, versions, members, lineage, publish, and export")
    d_sub = ds.add_subparsers(dest="dataset_command", required=True)

    d_list = d_sub.add_parser("list", help="List accessible datasets in the active workspace")
    d_list.add_argument("--folder", default=None, help="Filter by DatasetFolder UUID")
    d_list.add_argument("--limit", type=int, default=None, help="Page size (1-200)")
    d_list.add_argument("--offset", type=int, default=None, help="Pagination offset")
    add_common_args(d_list)

    d_folders = d_sub.add_parser("folders", help="List accessible dataset folders in the active workspace")
    add_common_args(d_folders)

    d_vers = d_sub.add_parser("versions", help="List frozen dataset versions (train/test)")
    d_vers.add_argument("--purpose", choices=["train", "test"], default=None)
    d_vers.add_argument("--dataset", default=None, help="Filter by Dataset UUID")
    add_common_args(d_vers)

    d_members = d_sub.add_parser("version-members", help="List members and diff status for a frozen dataset version")
    d_members.add_argument("--version", required=True, help="DatasetVersion UUID")
    d_members.add_argument("--search", default=None, help="Search by sample key")
    d_members.add_argument("--diff-status", choices=["added", "modified", "unchanged"], default=None)
    d_members.add_argument("--limit", type=int, default=None, help="Page size (1-200)")
    d_members.add_argument("--offset", type=int, default=None, help="Pagination offset")
    add_common_args(d_members)

    d_lin = d_sub.add_parser("lineage", help="Inspect cross-module lineage for a frozen dataset version")
    d_lin.add_argument("--version", required=True, help="DatasetVersion UUID")
    add_common_args(d_lin)

    d_pub = d_sub.add_parser("publish", help="Publish a frozen train/test dataset version")
    d_pub.add_argument("--dataset", required=True, help="Dataset UUID")
    d_pub.add_argument("--purpose", choices=["train", "test"], required=True)
    d_pub.add_argument("--parent-version", default=None, help="Optional parent DatasetVersion UUID")
    d_pub.add_argument("--split-batch", default=None, help="Optional split batch identifier")
    d_pub.add_argument("--split-seed", type=int, default=None, help="Optional integer split seed")
    d_pub.add_argument(
        "--source-items",
        default=None,
        help="Optional comma-separated source item UUIDs (or JSON list)",
    )
    add_common_args(d_pub)

    d_exp = d_sub.add_parser("export", help="Create an asynchronous training export ZIP for a frozen dataset version")
    d_exp.add_argument("--version", required=True, help="DatasetVersion UUID")
    d_exp.add_argument("--recipe", default="unspecified")
    d_exp.add_argument("--format", choices=["jsonl", "csv", "cedar_exchange_v1"], default="jsonl")
    d_exp.add_argument("--mapping-file", default=None, help="Optional JSON file defining reverse field_mapping")
    d_exp.add_argument("--no-attachments", action="store_true", help="Exclude media attachments from the ZIP archive")
    d_exp.add_argument("--no-wait", action="store_true", help="Return immediately without waiting for async export completion")
    d_exp.add_argument(
        "--timeout",
        type=positive_timeout,
        default=60.0,
        help="Polling timeout in seconds (default: 60)",
    )
    d_exp.add_argument("--out", default=None, help="Save exported ZIP to local file and verify SHA-256")
    add_common_args(d_exp, with_timeout=False)

    d_exports = d_sub.add_parser("exports", help="List training export records in the active workspace")
    add_common_args(d_exports)

    d_exp_status = d_sub.add_parser("export-status", help="Inspect a training export record and optionally download it")
    d_exp_status.add_argument("--export", required=True, help="ExportRecord UUID")
    d_exp_status.add_argument("--out", default=None, help="Save exported ZIP to local file and verify SHA-256")
    add_common_args(d_exp_status)


def _parse_source_items(raw: str) -> list[str]:
    stripped = raw.strip()
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list) or not all(isinstance(item, str) and item.strip() for item in parsed):
            raise ValueError("--source-items JSON must be a list of UUID strings")
        return [item.strip() for item in parsed]
    items = [item.strip() for item in stripped.split(",") if item.strip()]
    if not items:
        raise ValueError("--source-items must contain at least one UUID")
    return items


def run_list(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string(
        {
            "folder_id": getattr(args, "folder", None),
            "limit": getattr(args, "limit", None),
            "offset": getattr(args, "offset", None),
        }
    )
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/datasets{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list datasets: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to list datasets: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_folders(args: argparse.Namespace, request_fn: RequestFn) -> int:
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
            f"/api/workspaces/{ws_id}/dataset-folders",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list dataset folders: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list dataset folders: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_versions(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string(
        {
            "purpose": getattr(args, "purpose", None),
            "dataset_id": getattr(args, "dataset", None),
        }
    )
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/datasets/versions{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list dataset versions: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list dataset versions: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_version_members(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    qs = build_query_string(
        {
            "search": args.search,
            "diff_status": args.diff_status,
            "limit": args.limit,
            "offset": args.offset,
        }
    )
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            f"/api/workspaces/{ws_id}/datasets/versions/{args.version}/members{qs}",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list dataset version members: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to list dataset version members: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_lineage(args: argparse.Namespace, request_fn: RequestFn) -> int:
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
            f"/api/workspaces/{ws_id}/datasets/versions/{args.version}/lineage",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch dataset lineage: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch dataset lineage: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_publish(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    payload: dict[str, Any] = {"purpose": args.purpose}
    if getattr(args, "parent_version", None):
        payload["parent_version_id"] = args.parent_version
    if args.split_batch:
        payload["split_batch_id"] = args.split_batch
    if getattr(args, "split_seed", None) is not None:
        payload["split_seed"] = args.split_seed
    if getattr(args, "source_items", None):
        try:
            payload["source_item_ids"] = _parse_source_items(args.source_items)
        except ValueError as error:
            print(f"Invalid --source-items: {error}", file=sys.stderr)
            return 1

    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{args.dataset}/versions",
            token=token,
            payload=payload,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to publish dataset version: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        print(f"Failed to publish dataset version: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def _maybe_download_export(
    body: dict[str, Any],
    out_path: str | None,
    *,
    download_fn: DownloadFn,
    base_url: str,
    token: str,
    timeout: float | None = 60.0,
) -> tuple[bool, dict[str, Any]]:
    if not out_path:
        return True, body
    download_url = body.get("download_url")
    if body.get("status") != "ready" or not isinstance(download_url, str) or not download_url:
        print(
            f"Cannot download export to {out_path}: export status is '{body.get('status')}' "
            f"and no download_url is available (export_id={body.get('id')}, job_id={body.get('job_id')}).",
            file=sys.stderr,
        )
        return False, body
    ok, info = download_and_verify_artifact(
        download_fn,
        base_url,
        download_url,
        out_path,
        token=token,
        expected_digest=body.get("artifact_digest"),
        timeout=timeout,
    )
    if not ok:
        print(str(info), file=sys.stderr)
        return False, body
    assert isinstance(info, dict)
    return True, {**body, **info}


def run_export(
    args: argparse.Namespace,
    request_fn: RequestFn,
    download_fn: DownloadFn = api_download,
) -> int:
    creds = resolve_session(args.api_url)
    ws_id = resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    field_mapping: dict[str, Any] = {}
    if args.mapping_file:
        try:
            field_mapping = json.loads(Path(args.mapping_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print(f"Failed to read mapping file: {error}", file=sys.stderr)
            return 1

    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/exports",
            token=token,
            payload={
                "dataset_version_id": args.version,
                "recipe_name": args.recipe,
                "export_format": args.format,
                "include_attachments": not getattr(args, "no_attachments", False),
                "field_mapping": field_mapping,
            },
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Export failed: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        print(f"Export failed: {format_api_error(status_code, body)}", file=sys.stderr)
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
                    f"/api/workspaces/{ws_id}/exports/{export_id}",
                    token=token,
                )
            except (OSError, URLError, HTTPException, ValueError) as error:
                print(f"Export poll failed: {error}", file=sys.stderr)
                return 1
            if p_code != 200 or not isinstance(p_body, dict):
                print(f"Export poll failed: {format_api_error(p_code, p_body)}", file=sys.stderr)
                return 1
            body = p_body
            if body.get("status") in ("ready", "failed"):
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(
                    f"Export timed out after {poll_timeout:g}s "
                    f"(status={body.get('status')}, export_id={export_id}, job_id={body.get('job_id')}).",
                    file=sys.stderr,
                )
                return 1
            time.sleep(min(0.25, remaining))

    if body.get("status") == "failed":
        print(
            f"Export failed: {body.get('error_message') or 'background export failed'} "
            f"(export_id={body.get('id')}, job_id={body.get('job_id')})",
            file=sys.stderr,
        )
        return 1

    ok, body = _maybe_download_export(
        body,
        getattr(args, "out", None),
        download_fn=download_fn,
        base_url=base_url,
        token=token,
    )
    if not ok:
        return 1

    print(json.dumps(body))
    return 0


def run_exports(args: argparse.Namespace, request_fn: RequestFn) -> int:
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
            f"/api/workspaces/{ws_id}/exports",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list exports: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, list):
        print(f"Failed to list exports: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_export_status(
    args: argparse.Namespace,
    request_fn: RequestFn,
    download_fn: DownloadFn = api_download,
) -> int:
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
            f"/api/workspaces/{ws_id}/exports/{args.export}",
            token=token,
            timeout=timeout,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to fetch export status: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        print(f"Failed to fetch export status: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    ok, body = _maybe_download_export(
        body,
        getattr(args, "out", None),
        download_fn=download_fn,
        base_url=base_url,
        token=token,
        timeout=timeout or 60.0,
    )
    if not ok:
        return 1

    print(json.dumps(body))
    return 0
