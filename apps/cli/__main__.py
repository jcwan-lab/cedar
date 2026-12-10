import argparse
import json
import sys
from http.client import HTTPException
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen


def api_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.query or parsed.fragment:
        raise argparse.ArgumentTypeError("expected an HTTP(S) service base URL")
    return value.rstrip("/")


def main() -> int:
    parser = argparse.ArgumentParser(prog="cedar", description="CEDAR command-line client")
    commands = parser.add_subparsers(dest="command", required=True)
    health = commands.add_parser("health", help="Check the CEDAR API connection")
    health.add_argument("--api-url", type=api_url, default="http://127.0.0.1:8000")
    args = parser.parse_args()

    try:
        with urlopen(f"{args.api_url}/api/health", timeout=5) as response:
            payload = json.load(response)
    except (OSError, URLError, HTTPException, ValueError) as error:
        print(f"API health check failed: {error}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        print("Unexpected API health response", file=sys.stderr)
        return 1
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
