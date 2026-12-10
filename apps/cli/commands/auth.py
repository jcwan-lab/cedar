from __future__ import annotations

import argparse
from collections.abc import Callable
import getpass
from http.client import HTTPException
import json
import sys
from typing import Any
from urllib.error import URLError

from apps.cli.client import api_url
from apps.cli.config import clear_session, load_saved_session, save_session

RequestFn = Callable[..., tuple[int, dict[str, Any] | None]]


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    login = subparsers.add_parser("login", help="Sign in to CEDAR and store a CLI session")
    login.add_argument("--api-url", type=api_url, default="http://127.0.0.1:8000")
    login.add_argument("--username", required=True)
    login.add_argument("--password", default=None)

    whoami = subparsers.add_parser("whoami", help="Show the active user and workspaces")
    whoami.add_argument("--api-url", type=api_url, default=None)

    logout = subparsers.add_parser("logout", help="Revoke the active CLI session")
    logout.add_argument("--api-url", type=api_url, default=None)


def require_saved_session(override_api_url: str | None = None) -> tuple[str, str] | None:
    saved = load_saved_session()
    if not saved or not saved.get("access_token"):
        print("Not logged in. Run 'cedar login' first.", file=sys.stderr)
        return None
    base = override_api_url or saved.get("api_url") or "http://127.0.0.1:8000"
    return str(base), str(saved["access_token"])


def run_login(args: argparse.Namespace, request_fn: RequestFn) -> int:
    password = args.password if args.password is not None else getpass.getpass("Password: ")
    try:
        status_code, body = request_fn(
            args.api_url,
            "POST",
            "/api/auth/login",
            payload={"username": args.username, "password": password, "client_type": "cli"},
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Login failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Login failed: {msg}", file=sys.stderr)
        return 1

    save_session(
        {
            "api_url": args.api_url,
            "access_token": body["access_token"],
            "username": body["user"]["username"],
            "active_workspace_id": body.get("active_workspace_id"),
        }
    )
    print(
        json.dumps(
            {
                "username": body["user"]["username"],
                "active_workspace_id": body.get("active_workspace_id"),
                "workspaces": body.get("workspaces", []),
            }
        )
    )
    return 0


def run_whoami(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "GET", "/api/auth/session", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Session check failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Session invalid: {msg}", file=sys.stderr)
        return 1

    print(json.dumps(body))
    return 0


def run_logout(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = require_saved_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = request_fn(base_url, "POST", "/api/auth/logout", token=token)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Logout failed: {error}", file=sys.stderr)
        return 1

    clear_session()
    if status_code not in {200, 204, 401}:
        msg = body.get("message") if isinstance(body, dict) else f"HTTP {status_code}"
        print(f"Logout warning: {msg}", file=sys.stderr)
        return 1
    print(json.dumps({"logged_out": True}))
    return 0
