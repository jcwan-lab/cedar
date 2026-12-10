from __future__ import annotations

import argparse
from collections.abc import Callable
from http.client import HTTPException
import json
import sys
from typing import Any
from urllib.error import URLError

from apps.cli.client import api_url


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    health = subparsers.add_parser("health", help="Check the CEDAR API connection")
    health.add_argument("--api-url", type=api_url, default="http://127.0.0.1:8000")


def run(args: argparse.Namespace, open_url: Callable[..., Any]) -> int:
    try:
        with open_url(f"{args.api_url}/api/health", timeout=5) as response:
            payload = json.load(response)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"API health check failed: {error}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        print("Unexpected API health response", file=sys.stderr)
        return 1
    print(json.dumps(payload))
    return 0
