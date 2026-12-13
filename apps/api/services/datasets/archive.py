"""ZIP export archive builder supporting data files (JSONL/CSV) plus optional media attachments."""

from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
from typing import Any
from uuid import UUID
import zipfile

from apps.api.core.errors import CedarError
from apps.api.core.storage import get_object_storage


@dataclass(frozen=True)
class CollectedAttachment:
    storage_key: str
    archive_path: str
    data: bytes


@dataclass(frozen=True)
class ExportArchiveResult:
    zip_bytes: bytes
    data_filename: str
    attachment_count: int
    missing_attachment_keys: list[str]
    archive_path_by_storage_key: dict[str, str]


def _safe_basename(raw_name: str, fallback: str) -> str:
    cleaned = Path(raw_name.replace("\\", "/")).name.strip()
    if not cleaned or cleaned in {".", ".."}:
        return fallback
    return cleaned


def _extract_media_refs(value: Any, out: list[tuple[str, str | None]]) -> None:
    """Recursively discover (storage_key, preferred_filename) pairs from payloads."""
    if isinstance(value, list):
        for item in value:
            _extract_media_refs(item, out)
        return
    if isinstance(value, dict):
        storage_key = value.get("storage_key")
        if isinstance(storage_key, str) and storage_key.strip():
            fname = value.get("filename")
            out.append((storage_key.strip(), str(fname).strip() if isinstance(fname, str) and fname.strip() else None))
        for v in value.values():
            _extract_media_refs(v, out)


def collect_workspace_attachments(
    *,
    workspace_id: UUID,
    payloads: list[Any],
) -> tuple[list[CollectedAttachment], list[str], dict[str, str]]:
    """Collect unique workspace-scoped media attachments referenced in payloads."""
    raw_refs: list[tuple[str, str | None]] = []
    for p in payloads:
        _extract_media_refs(p, raw_refs)

    ws_prefix = f"workspaces/{workspace_id}/"
    storage = get_object_storage()
    seen_keys: set[str] = set()
    used_names: set[str] = set()
    collected: list[CollectedAttachment] = []
    missing: list[str] = []
    path_by_key: dict[str, str] = {}

    for storage_key, preferred_filename in raw_refs:
        if storage_key in seen_keys:
            continue
        seen_keys.add(storage_key)

        clean_key = storage_key.lstrip("/")
        if not clean_key.startswith(ws_prefix):
            # Ignore external or cross-workspace storage keys for strict isolation
            missing.append(storage_key)
            continue

        try:
            data, _meta = storage.get_object(clean_key)
        except CedarError:
            missing.append(storage_key)
            continue

        fallback_name = _safe_basename(clean_key, "attachment.bin")
        base_name = _safe_basename(preferred_filename or fallback_name, fallback_name)
        if base_name in used_names:
            digest8 = hashlib.sha256(clean_key.encode("utf-8")).hexdigest()[:8]
            base_name = f"{digest8}_{base_name}"
        used_names.add(base_name)

        archive_path = f"attachments/{base_name}"
        path_by_key[storage_key] = archive_path
        collected.append(
            CollectedAttachment(
                storage_key=storage_key,
                archive_path=archive_path,
                data=data,
            )
        )

    return collected, missing, path_by_key


def annotate_archive_paths(value: Any, path_by_key: dict[str, str]) -> Any:
    """Return a deep copy with archive_path attached to packed media reference dicts."""
    if not path_by_key:
        return value
    if isinstance(value, list):
        return [annotate_archive_paths(item, path_by_key) for item in value]
    if isinstance(value, dict):
        copied = {k: annotate_archive_paths(v, path_by_key) for k, v in value.items()}
        storage_key = copied.get("storage_key")
        if isinstance(storage_key, str) and storage_key.strip() in path_by_key:
            copied["archive_path"] = path_by_key[storage_key.strip()]
        return copied
    return value


def build_export_zip(
    *,
    data_filename: str,
    data_bytes: bytes,
    attachments: list[CollectedAttachment],
) -> bytes:
    """Create a ZIP archive containing the rendered data file and optional attachments/."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(data_filename, data_bytes)
        for att in attachments:
            zf.writestr(att.archive_path, att.data)
    return buf.getvalue()
