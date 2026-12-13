from __future__ import annotations

import argparse
from http.client import HTTPException
import json
import sys
from typing import TYPE_CHECKING, Any
from urllib.error import URLError

from apps.cli.client import api_url
from apps.cli.common import positive_timeout, resolve_api_url

if TYPE_CHECKING:
    from collections.abc import Callable


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    health = subparsers.add_parser("health", help="Check the CEDAR API connection")
    health.add_argument("--api-url", type=api_url, default=None, help="API base URL (or set CEDAR_API_URL)")
    health.add_argument("--timeout", type=positive_timeout, default=5.0, help="HTTP request timeout in seconds")


def run(args: argparse.Namespace, open_url: Callable[..., Any]) -> int:
    base_url = resolve_api_url(args.api_url, use_saved=True)
    if base_url is None:
        return 1
    timeout = getattr(args, "timeout", 5.0) or 5.0
    try:
        with open_url(f"{base_url}/api/health", timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"API health check failed: {error}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        print("Unexpected API health response", file=sys.stderr)
        return 1
    print(json.dumps(payload))
    return 0
