import argparse

from apps.api.cmd import bootstrap, db, oauth


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m apps.api.cmd",
        description="CEDAR backend management and migration commands",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap.register(subparsers)
    db.register(subparsers)
    oauth.register(subparsers)

    args = parser.parse_args(argv)
    if args.command == "bootstrap-admin":
        return bootstrap.run(args)
    if args.command == "register-oauth-client":
        return oauth.run(args)
    if args.command == "db":
        return db.run(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
