from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from apps.api.core.security import generate_token
from apps.api.db.session import get_session_factory
from apps.api.schemas.oauth import ClientRegistration
from apps.api.services.oauth.clients import register_client


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    cmd = subparsers.add_parser("register-oauth-client", help="Pre-register a confidential OAuth client")
    cmd.add_argument("--client-id", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--redirect-uri", action="append", required=True)
    cmd.add_argument(
        "--secret-file", type=Path, required=True, help="New private file for the generated secret"
    )


def run(args: argparse.Namespace) -> int:
    path: Path = args.secret_file
    created = False
    try:
        registration = ClientRegistration(
            client_id=args.client_id, name=args.name, redirect_uris=args.redirect_uri
        )
        secret = generate_token()
        with get_session_factory().begin() as db:
            register_client(db, registration, secret)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created = True
            with os.fdopen(fd, "w") as stream:
                stream.write(secret)
    except ValidationError as exc:
        print(
            "Invalid registration fields: " + ", ".join(str(e["loc"][0]) for e in exc.errors()), file=sys.stderr
        )
        return 1
    except (SQLAlchemyError, OSError):
        if created:
            path.unlink(missing_ok=True)
        print(
            "Registration failed. Check database, unique client ID and unused secret file path.",
            file=sys.stderr,
        )
        return 1
    print(f"Registered {registration.client_id} for {registration.scope}. Secret saved to the requested file.")
    return 0
