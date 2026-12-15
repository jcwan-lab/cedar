from pathlib import Path
from typing import Any
from uuid import UUID

from apps.api.core.storage import get_object_storage


def _enrich_value(value: object, workspace_id: UUID) -> object:
    if isinstance(value, list):
        return [_enrich_value(item, workspace_id) for item in value]
    if isinstance(value, dict):
        return with_media_download_urls(value, workspace_id=workspace_id)
    return value


def with_media_download_urls(payload: dict[str, Any], *, workspace_id: UUID) -> dict[str, Any]:
    """Refresh media URLs only for objects stored within this workspace."""
    enriched = {key: _enrich_value(value, workspace_id) for key, value in payload.items()}
    storage_key = enriched.get("storage_key")
    if isinstance(storage_key, str) and storage_key:
        normalized = storage_key.lstrip("/")
        if normalized.startswith(f"workspaces/{workspace_id}/") and ".." not in Path(normalized).parts:
            enriched["download_url"] = get_object_storage().presign_download(normalized).url
        else:
            enriched.pop("download_url", None)
    return enriched
