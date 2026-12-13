from __future__ import annotations

import argparse
import json
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def api_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.query or parsed.fragment:
        raise argparse.ArgumentTypeError("expected an HTTP(S) service base URL")
    return value.rstrip("/")


def api_request(
    base_url: str,
    method: str,
    path: str,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> tuple[int, dict[str, Any] | list[Any] | None]:
    headers: dict[str, str] = {"Accept": "application/json"}
    body: bytes | None = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")

    request = Request(f"{base_url.rstrip('/')}{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            status_code = getattr(response, "status", 200)
            raw = response.read()
            if not raw:
                return status_code, None
            return status_code, json.loads(raw.decode("utf-8"))
    except HTTPError as error:
        raw = error.read()
        try:
            err_body = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            err_body = None
        return error.code, err_body


def _is_same_origin(url_a: str, url_b: str) -> bool:
    a = urlsplit(url_a)
    b = urlsplit(url_b)
    return a.scheme == b.scheme and a.netloc == b.netloc


def api_download(
    base_url: str,
    path: str,
    token: str | None = None,
    timeout: float = 60.0,
) -> tuple[int, bytes, dict[str, str]]:
    if path.startswith("http://") or path.startswith("https://"):
        url = path
        send_auth = bool(token and _is_same_origin(base_url, url))
    else:
        normalized_path = path if path.startswith("/") else f"/{path}"
        url = f"{base_url.rstrip('/')}{normalized_path}"
        send_auth = bool(token)

    headers: dict[str, str] = {"Accept": "*/*"}
    if send_auth and token:
        headers["Authorization"] = f"Bearer {token}"

    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            status_code = getattr(response, "status", 200)
            data = response.read()
            resp_headers = {k.lower(): v for k, v in response.headers.items()}
            return status_code, data, resp_headers
    except HTTPError as error:
        raw = error.read()
        resp_headers = {k.lower(): v for k, v in error.headers.items()} if error.headers else {}
        return error.code, raw, resp_headers
