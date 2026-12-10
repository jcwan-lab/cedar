from __future__ import annotations

import argparse
import sys

from apps.api.core.errors import CedarError
from apps.api.db.session import get_session_factory
from apps.api.services.access import bootstrap_platform_admin


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    cmd = subparsers.add_parser(
        "bootstrap-admin",
        help="Initialize the first CEDAR platform administrator",
    )
    cmd.add_argument("--username", required=True, help="Admin username")
    cmd.add_argument("--password", required=True, help="Admin password (min 8 characters)")


def run(args: argparse.Namespace) -> int:
    if len(args.password) < 8:
        print("Password must be at least 8 characters long", file=sys.stderr)
        return 1

    session = get_session_factory()()
    try:
        profile = bootstrap_platform_admin(session, username=args.username, password=args.password)
    except CedarError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        session.close()

    print(f"Bootstrapped platform admin '{profile.username}' ({profile.id})")
    return 0
