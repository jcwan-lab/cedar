"""Keep the published interfaces and both lockfiles aligned with the project."""

import json
from pathlib import Path
import tomllib
from uuid import UUID

from apps.api.main import create_app
from apps.cli import CLI_VERSION
from apps.mcp.server import create_server

ROOT = Path(__file__).resolve().parents[1]


def test_release_versions_match() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    version = project["version"]
    packages = tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    assert [row["version"] for row in packages if row["name"] == project["name"]] == [version]
    assert create_app().version == CLI_VERSION == version
    server = create_server(lambda _: UUID(int=1))
    assert server.create_initialization_options().server_version == version
    web = ROOT / "apps/web"
    package = json.loads((web / "package.json").read_text())
    lock = json.loads((web / "package-lock.json").read_text())
    assert package["version"] == lock["version"] == lock["packages"][""]["version"] == version
