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
    dlg = subparsers.add_parser("dialogue", help="Validate, diff, and export Dialogue graph packages")
    d_sub = dlg.add_subparsers(dest="dialogue_command", required=True)

    val = d_sub.add_parser("validate", help="Validate a Dialogue graph JSON file via API")
    val.add_argument("file", help="Path to Dialogue graph JSON file")
    val.add_argument("--workspace", default=None)
    val.add_argument("--api-url", type=api_url, default=None)

    diff = d_sub.add_parser("diff", help="Diff two Dialogue graph JSON files via API")
    diff.add_argument("left", help="Left graph JSON file")
    diff.add_argument("right", help="Right graph JSON file")
    diff.add_argument("--workspace", default=None)
    diff.add_argument("--api-url", type=api_url, default=None)

    exp = d_sub.add_parser("export", help="Export Dialogue revisions as cedar-exchange-v1 package")
    exp.add_argument("--revisions", required=True, help="Comma-separated revision UUIDs")
    exp.add_argument("--out-dir", required=True, help="Output directory for manifest.json, samples.jsonl, conversations.jsonl")
    exp.add_argument("--workspace", default=None)
    exp.add_argument("--api-url", type=api_url, default=None)


def _resolve_workspace(override: str | None) -> str | None:
    if override:
        return override
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print("No active workspace selected. Pass --workspace or run 'cedar workspace use'.", file=sys.stderr)
        return None
    return str(ws_id)


def run_validate(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    try:
        graph = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Failed to read graph JSON: {error}", file=sys.stderr)
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/dialogue/validate",
            token=token,
            payload={"graph": graph},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Validation request failed: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Validation failed: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0 if body.get("valid") is True else 1


def run_diff(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    try:
        left = json.loads(Path(args.left).read_text(encoding="utf-8"))
        right = json.loads(Path(args.right).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Failed to read graph JSON: {error}", file=sys.stderr)
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/dialogue/diff",
            token=token,
            payload={"left": left, "right": right},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Diff request failed: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Diff failed: {msg}", file=sys.stderr)
        return 1
    print(json.dumps(body))
    return 0 if body.get("identical") is True else 1


def run_export(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    ws_id = _resolve_workspace(args.workspace)
    if creds is None or ws_id is None:
        return 1
    rev_ids = [r.strip() for r in args.revisions.split(",") if r.strip()]
    base_url, token = creds
    try:
        status_code, body = request_fn(
            base_url,
            "POST",
            f"/api/workspaces/{ws_id}/dialogue/export",
            token=token,
            payload={"revision_ids": rev_ids},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Export request failed: {error}", file=sys.stderr)
        return 1
    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Export failed: {msg}", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(body["manifest"], indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "samples.jsonl").write_text(body["samples_jsonl"], encoding="utf-8")
    (out_dir / "conversations.jsonl").write_text(body["conversations_jsonl"], encoding="utf-8")
    print(json.dumps({"out_dir": str(out_dir), "manifest": body["manifest"]}))
    return 0
