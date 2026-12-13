from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
import inspect
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any
from urllib.error import URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from apps.cli.client import api_url
from apps.cli.config import load_saved_session

if TYPE_CHECKING:
    from collections.abc import Callable

    RequestFn = Callable[..., tuple[int, dict[str, Any] | list[Any] | None]]
    DownloadFn = Callable[..., tuple[int, bytes, dict[str, str]]]

DEFAULT_API_URL = "http://127.0.0.1:8000"


def positive_timeout(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timeout must be a positive number") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive number")
    return parsed


def resolve_api_url(override: str | None = None, *, use_saved: bool = True) -> str | None:
    if override:
        return override.rstrip("/")
    env_url = os.environ.get("CEDAR_API_URL", "").strip()
    if env_url:
        try:
            return api_url(env_url)
        except argparse.ArgumentTypeError as exc:
            print(f"Invalid CEDAR_API_URL: {exc}", file=sys.stderr)
            return None
    if use_saved:
        saved = load_saved_session()
        if saved and saved.get("api_url"):
            return str(saved["api_url"]).rstrip("/")
    return DEFAULT_API_URL


def resolve_session(override_api_url: str | None = None) -> tuple[str, str] | None:
    saved = load_saved_session()
    env_token = os.environ.get("CEDAR_TOKEN", "").strip()
    token = env_token or (str(saved["access_token"]) if saved and saved.get("access_token") else "")
    if not token:
        print("Not logged in. Run 'cedar login' first or set CEDAR_TOKEN.", file=sys.stderr)
        return None
    base = resolve_api_url(override_api_url, use_saved=True)
    if base is None:
        return None
    return base, token


def resolve_workspace(override: str | None = None) -> str | None:
    if override:
        return override
    env_ws = os.environ.get("CEDAR_WORKSPACE", "").strip()
    if env_ws:
        return env_ws
    saved = load_saved_session()
    ws_id = saved.get("active_workspace_id") if saved else None
    if not ws_id:
        print(
            "No active workspace selected. Pass --workspace, set CEDAR_WORKSPACE, or run 'cedar workspace use'.",
            file=sys.stderr,
        )
        return None
    return str(ws_id)


def _format_validation_detail(detail: Any) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        parts: list[str] = []
        for item in detail:
            if isinstance(item, dict):
                loc = item.get("loc")
                msg = item.get("msg") or item.get("message") or json.dumps(item, ensure_ascii=False)
                if isinstance(loc, list) and loc:
                    loc_str = ".".join(str(part) for part in loc)
                    parts.append(f"{loc_str}: {msg}")
                else:
                    parts.append(str(msg))
            else:
                parts.append(str(item))
        return "; ".join(part for part in parts if part)
    return json.dumps(detail, ensure_ascii=False)


def format_api_error(status_code: int, body: Any) -> str:
    if isinstance(body, bytes):
        if not body:
            return f"HTTP {status_code}"
        try:
            parsed = json.loads(body.decode("utf-8"))
        except ValueError:
            text = body.decode("utf-8", errors="replace").strip()
            if text and len(text) <= 300 and not text.lstrip().startswith("<"):
                return f"HTTP {status_code}: {text}"
            return f"HTTP {status_code}"
        return format_api_error(status_code, parsed)

    if isinstance(body, dict):
        message = body.get("message")
        code = body.get("code")
        details = body.get("details")
        if isinstance(message, str) and message.strip():
            prefix = f"[{code}] " if isinstance(code, str) and code.strip() else ""
            if isinstance(details, list) and details:
                detail_str = _format_validation_detail(details)
                if detail_str:
                    return f"{prefix}{message} ({detail_str})"
            return f"{prefix}{message}"
        if "detail" in body and body["detail"] is not None:
            detail_str = _format_validation_detail(body["detail"])
            if detail_str:
                return f"HTTP {status_code}: {detail_str}"
        if isinstance(code, str) and code.strip():
            return f"HTTP {status_code} [{code}]"

    return f"HTTP {status_code}"


def build_query_string(params: dict[str, Any]) -> str:
    items = [(key, str(value)) for key, value in params.items() if value is not None]
    if not items:
        return ""
    return f"?{urlencode(items)}"


def append_download_param(url: str) -> str:
    parts = urlsplit(url)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    if not any(key == "download" for key, _ in query_pairs):
        query_pairs.append(("download", "true"))
    new_query = urlencode(query_pairs)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def _accepts_kwarg(fn: Any, name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD or param.name == name:
            return True
    return False


def call_api(
    request_fn: RequestFn,
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float | None = None,
) -> tuple[int, dict[str, Any] | list[Any] | None]:
    kwargs: dict[str, Any] = {}
    if token is not None:
        kwargs["token"] = token
    if payload is not None:
        kwargs["payload"] = payload
    if timeout is not None and _accepts_kwarg(request_fn, "timeout"):
        kwargs["timeout"] = timeout
    return request_fn(base_url, method, path, **kwargs)


def call_download(
    download_fn: DownloadFn,
    base_url: str,
    path: str,
    *,
    token: str | None = None,
    timeout: float | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    kwargs: dict[str, Any] = {}
    if token is not None:
        kwargs["token"] = token
    if timeout is not None and _accepts_kwarg(download_fn, "timeout"):
        kwargs["timeout"] = timeout
    return download_fn(base_url, path, **kwargs)


def download_and_verify_artifact(
    download_fn: DownloadFn,
    base_url: str,
    download_url: str,
    out_path: str,
    *,
    token: str | None = None,
    expected_digest: str | None = None,
    timeout: float | None = 60.0,
) -> tuple[bool, dict[str, Any] | str]:
    target_url = append_download_param(download_url)
    try:
        status_code, data, _headers = call_download(
            download_fn,
            base_url,
            target_url,
            token=token,
            timeout=timeout,
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        return False, f"Artifact download failed: {error}"

    if status_code != 200:
        return False, f"Artifact download failed: {format_api_error(status_code, data)}"

    actual_sha256 = hashlib.sha256(data).hexdigest()
    verified = False
    if expected_digest:
        norm_expected = expected_digest.strip().lower()
        if norm_expected.startswith("sha256:"):
            norm_expected = norm_expected[len("sha256:") :]
        if actual_sha256 != norm_expected:
            return (
                False,
                f"Artifact SHA-256 mismatch: expected {norm_expected}, got {actual_sha256}",
            )
        verified = True

    dest = Path(out_path)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    except OSError as error:
        return False, f"Failed to write artifact to {dest}: {error}"

    return True, {
        "downloaded_file": str(dest),
        "downloaded_bytes": len(data),
        "sha256": actual_sha256,
        "digest_verified": verified,
    }


def add_common_args(parser: argparse.ArgumentParser, *, with_workspace: bool = True, with_timeout: bool = True) -> None:
    if with_workspace:
        parser.add_argument("--workspace", default=None, help="Override workspace UUID (or set CEDAR_WORKSPACE)")
    parser.add_argument("--api-url", type=api_url, default=None, help="Override API base URL (or set CEDAR_API_URL)")
    if with_timeout:
        parser.add_argument("--timeout", type=positive_timeout, default=None, help="HTTP request timeout in seconds")
