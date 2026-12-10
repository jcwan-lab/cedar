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
    ds = subparsers.add_parser("dataset", help="List datasets, publish versions, and export training records")
    d_sub = ds.add_subparsers(dest="dataset_command", required=True)

    d_list = d_sub.add_parser("list", help="List accessible datasets in the active workspace")
    d_list.add_argument("--workspace", default=None)
    d_list.add_argument("--api-url", type=api_url, default=None)

    d_pub = d_sub.add_parser("publish", help="Publish a frozen train/test dataset version")
    d_pub.add_argument("--dataset", required=True, help="Dataset UUID")
    d_pub.add_argument("--purpose", choices=["train", "test"], required=True)
    d_pub.add_argument("--split-batch", default=None)
    d_pub.add_argument("--workspace", default=None)
    d_pub.add_argument("--api-url", type=api_url, default=None)

    d_exp = d_sub.add_parser("export", help="Create a training export for a frozen dataset version")
    d_exp.add_argument("--version", required=True, help="DatasetVersion UUID")
    d_exp.add_argument("--recipe", default="unspecified")
    d_exp.add_argument("--format", choices=["jsonl", "csv", "cedar_exchange_v1"], default="jsonl")
    d_exp.add_argument("--mapping-file", default=None, help="Optional JSON file defining reverse field_mapping")
    d_exp.add_argument("--workspace", default=None)
    d_exp.add_argument("--api-url", type=api_url, default=None)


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
        status_code, body = request_fn(base_url, "GET", f"/api/workspaces/{ws_id}/datasets", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to list datasets: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to list datasets: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_publish(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    base_url, token = creds
    payload: dict[str, Any] = {"purpose": args.purpose}
    if args.split_batch:
        payload["split_batch_id"] = args.split_batch
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/datasets/{args.dataset}/versions",
            token=token,
            payload=payload,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Failed to publish dataset version: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Failed to publish dataset version: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0


def run_export(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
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
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/exports",
            token=token,
            payload={
                "dataset_version_id": args.version,
                "recipe_name": args.recipe,
                "export_format": args.format,
                "field_mapping": field_mapping,
            },
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Export failed: {error}", file=sys.stderr)
        return 1
    if status_code != 201 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Export failed: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0
