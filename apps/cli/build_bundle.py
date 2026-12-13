"""Package apps/cli into a standalone executable zipapp (cedar-cli.pyz)."""

from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import zipapp

CLI_DIR = Path(__file__).resolve().parent
APPS_DIR = CLI_DIR.parent


def build_cli_zipapp(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "bundle"
        target_cli = stage / "apps" / "cli"
        target_cli.mkdir(parents=True)
        (stage / "apps" / "__init__.py").write_text("", encoding="utf-8")
        (stage / "__main__.py").write_text(
            "from apps.cli.__main__ import main\nraise SystemExit(main())\n",
            encoding="utf-8",
        )

        for py_file in CLI_DIR.rglob("*.py"):
            if py_file.name == Path(__file__).name or "__pycache__" in py_file.parts:
                continue
            rel = py_file.relative_to(CLI_DIR)
            dest = target_cli / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(py_file, dest)

        zipapp.create_archive(
            stage,
            target=output_path,
            interpreter="/usr/bin/env python3",
            compressed=True,
        )
    return output_path


def main() -> int:
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("cedar-cli.pyz")
    build_cli_zipapp(dest)
    print(f"Built CLI bundle: {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
