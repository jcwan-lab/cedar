"""S3-compatible object storage abstraction with local filesystem S3-like implementation."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from apps.api.core.errors import CedarError
from apps.api.core.settings import get_settings


@dataclass(frozen=True)
class StoredObjectMeta:
    bucket: str
    key: str
    sha256: str
    size: int
    content_type: str


@dataclass(frozen=True)
class PresignedDownload:
    url: str
    expires_at: datetime


class ObjectStorage(Protocol):
    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> StoredObjectMeta: ...
    def get_object(self, key: str) -> tuple[bytes, StoredObjectMeta]: ...
    def head_object(self, key: str) -> StoredObjectMeta | None: ...
    def presign_download(self, key: str, ttl_seconds: int | None = None, now: datetime | None = None) -> PresignedDownload: ...
    def verify_presigned(self, bucket: str, key: str, exp: int, sig: str, now: datetime | None = None) -> bool: ...


class LocalFilesystemS3Storage:
    """Local filesystem-backed S3-like object store with SHA-256 metadata and HMAC presigned URLs."""

    def __init__(self, root_dir: Path, bucket: str, signing_secret: str, default_ttl: int = 900) -> None:
        self.root_dir = root_dir.resolve()
        self.bucket = bucket
        self.signing_secret = signing_secret
        self.default_ttl = default_ttl

    def _safe_paths(self, key: str, bucket: str | None = None) -> tuple[Path, Path]:
        target_bucket = bucket or self.bucket
        clean_key = key.lstrip("/")
        if not clean_key or ".." in Path(clean_key).parts:
            raise CedarError(400, "storage.invalid_key", "Invalid object storage key")
        bucket_root = (self.root_dir / target_bucket).resolve()
        data_path = (bucket_root / clean_key).resolve()
        if bucket_root not in data_path.parents:
            raise CedarError(400, "storage.invalid_key", "Object key escapes bucket root")
        meta_path = data_path.with_name(data_path.name + ".cedar-meta.json")
        return data_path, meta_path

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> StoredObjectMeta:
        data_path, meta_path = self._safe_paths(key)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()
        data_path.write_bytes(data)
        meta = StoredObjectMeta(
            bucket=self.bucket,
            key=key.lstrip("/"),
            sha256=digest,
            size=len(data),
            content_type=content_type,
        )
        meta_path.write_text(
            json.dumps(
                {
                    "bucket": meta.bucket,
                    "key": meta.key,
                    "sha256": meta.sha256,
                    "size": meta.size,
                    "content_type": meta.content_type,
                }
            ),
            encoding="utf-8",
        )
        return meta

    def head_object(self, key: str) -> StoredObjectMeta | None:
        data_path, meta_path = self._safe_paths(key)
        if not data_path.exists():
            return None
        if meta_path.exists():
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            return StoredObjectMeta(
                bucket=raw["bucket"],
                key=raw["key"],
                sha256=raw["sha256"],
                size=int(raw["size"]),
                content_type=raw["content_type"],
            )
        raw_bytes = data_path.read_bytes()
        return StoredObjectMeta(
            bucket=self.bucket,
            key=key.lstrip("/"),
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            size=len(raw_bytes),
            content_type="application/octet-stream",
        )

    def get_object(self, key: str, bucket: str | None = None) -> tuple[bytes, StoredObjectMeta]:
        data_path, _ = self._safe_paths(key, bucket=bucket)
        if not data_path.exists():
            raise CedarError(404, "storage.not_found", "Object not found")
        meta = self.head_object(key)
        if meta is None:
            raise CedarError(404, "storage.not_found", "Object not found")
        return data_path.read_bytes(), meta

    def _sign(self, bucket: str, key: str, exp: int) -> str:
        msg = f"GET\n{bucket}\n{key.lstrip('/')}\n{exp}".encode("utf-8")
        return hmac.new(self.signing_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

    def presign_download(
        self,
        key: str,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> PresignedDownload:
        current = now or datetime.now(timezone.utc)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        expires_at = current + timedelta(seconds=ttl)
        exp = int(expires_at.timestamp())
        clean_key = key.lstrip("/")
        sig = self._sign(self.bucket, clean_key, exp)
        quoted_key = quote(clean_key, safe="/")
        url = f"/api/storage/signed/{self.bucket}/{quoted_key}?exp={exp}&sig={sig}"
        return PresignedDownload(url=url, expires_at=expires_at)

    def verify_presigned(
        self,
        bucket: str,
        key: str,
        exp: int,
        sig: str,
        now: datetime | None = None,
    ) -> bool:
        current_ts = int((now or datetime.now(timezone.utc)).timestamp())
        if exp < current_ts:
            return False
        expected = self._sign(bucket, key, exp)
        return hmac.compare_digest(expected, sig)


def get_object_storage() -> LocalFilesystemS3Storage:
    cfg = get_settings().storage
    return LocalFilesystemS3Storage(
        root_dir=Path(cfg.local_root),
        bucket=cfg.bucket,
        signing_secret=cfg.signing_secret,
        default_ttl=cfg.presign_ttl_seconds,
    )
