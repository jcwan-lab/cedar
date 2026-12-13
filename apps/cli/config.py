from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TypedDict


class SavedSession(TypedDict, total=False):
    api_url: str
    access_token: str
    username: str
    active_workspace_id: str | None


def session_file_path() -> Path:
    base = os.environ.get("CEDAR_CONFIG_DIR")
    root = Path(base) if base else Path.home() / ".config" / "cedar"
    return root / "session.json"


def load_saved_session() -> SavedSession | None:
    path = session_file_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def save_session(data: SavedSession) -> None:
    path = session_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def clear_session() -> None:
    path = session_file_path()
    if path.exists():
        path.unlink()
