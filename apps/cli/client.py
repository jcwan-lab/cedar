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
) -> tuple[int, dict[str, Any] | None]:
    headers: dict[str, str] = {"Accept": "application/json"}
    body: bytes | None = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")

    request = Request(f"{base_url}{path}", data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=10) as response:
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
