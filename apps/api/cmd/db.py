from __future__ import annotations

import argparse
from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config

ROOT_DIR = Path(__file__).resolve().parents[3]


def _alembic_config() -> Config:
    return Config(str(ROOT_DIR / "alembic.ini"))


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    db_parser = subparsers.add_parser("db", help="Run Alembic database migrations")
    db_sub = db_parser.add_subparsers(dest="db_command", required=True)

    upgrade = db_sub.add_parser("upgrade", help="Upgrade database to target revision (default: head)")
    upgrade.add_argument("revision", nargs="?", default="head")

    downgrade = db_sub.add_parser("downgrade", help="Downgrade database to target revision")
    downgrade.add_argument("revision", default="-1", nargs="?")

    db_sub.add_parser("current", help="Display the current revision for the database")
    db_sub.add_parser("history", help="Show Alembic migration revision history")

    rev = db_sub.add_parser("revision", help="Create a new Alembic migration script")
    rev.add_argument("-m", "--message", required=True, help="Short migration description")
    rev.add_argument("--autogenerate", action="store_true", help="Detect schema diffs from ORM models")


def run(args: argparse.Namespace) -> int:
    cfg = _alembic_config()
    if args.db_command == "upgrade":
        alembic_command.upgrade(cfg, args.revision)
        return 0
    if args.db_command == "downgrade":
        alembic_command.downgrade(cfg, args.revision)
        return 0
    if args.db_command == "current":
        alembic_command.current(cfg)
        return 0
    if args.db_command == "history":
        alembic_command.history(cfg)
        return 0
    if args.db_command == "revision":
        alembic_command.revision(cfg, message=args.message, autogenerate=args.autogenerate)
        return 0
    return 1
