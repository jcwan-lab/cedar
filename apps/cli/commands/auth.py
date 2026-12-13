from __future__ import annotations

import argparse
import getpass
from http.client import HTTPException
import json
import sys
from typing import TYPE_CHECKING
from urllib.error import URLError

from apps.cli.client import api_url
from apps.cli.common import (
    add_common_args,
    call_api,
    format_api_error,
    positive_timeout,
    resolve_api_url,
    resolve_session,
)
from apps.cli.config import clear_session, save_session

if TYPE_CHECKING:
    from apps.cli.common import RequestFn


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    login = subparsers.add_parser("login", help="Sign in to CEDAR and store a CLI session")
    login.add_argument("--api-url", type=api_url, default=None, help="API base URL (or set CEDAR_API_URL)")
    login.add_argument("--username", required=True)
    login.add_argument("--password", default=None)
    login.add_argument("--timeout", type=positive_timeout, default=None, help="HTTP request timeout in seconds")

    whoami = subparsers.add_parser("whoami", help="Show the active user and workspaces")
    add_common_args(whoami, with_workspace=False)

    logout = subparsers.add_parser("logout", help="Revoke the active CLI session")
    add_common_args(logout, with_workspace=False)


def require_saved_session(override_api_url: str | None = None) -> tuple[str, str] | None:
    return resolve_session(override_api_url)


def run_login(args: argparse.Namespace, request_fn: RequestFn) -> int:
    base_url = resolve_api_url(args.api_url, use_saved=False)
    if base_url is None:
        return 1
    password = args.password if args.password is not None else getpass.getpass("Password: ")
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            "/api/auth/login",
            payload={"username": args.username, "password": password, "client_type": "cli"},
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Login failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
        print(f"Login failed: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    save_session(
        {
            "api_url": base_url,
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
    creds = resolve_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "GET",
            "/api/auth/session",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Session check failed: {error}", file=sys.stderr)
        return 1

    if status_code != 200 or not isinstance(body, dict):
        print(f"Session invalid: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1

    print(json.dumps(body))
    return 0


def run_logout(args: argparse.Namespace, request_fn: RequestFn) -> int:
    creds = resolve_session(args.api_url)
    if creds is None:
        return 1
    base_url, token = creds
    try:
        status_code, body = call_api(
            request_fn,
            base_url,
            "POST",
            "/api/auth/logout",
            token=token,
            timeout=getattr(args, "timeout", None),
        )
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"Logout failed: {error}", file=sys.stderr)
        return 1

    clear_session()
    if status_code not in {200, 204, 401}:
        print(f"Logout warning: {format_api_error(status_code, body)}", file=sys.stderr)
        return 1
    print(json.dumps({"logged_out": True}))
    return 0
