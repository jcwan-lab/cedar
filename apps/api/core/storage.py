"""S3-compatible object storage abstraction: real SigV4 S3/MinIO client + local filesystem fallback."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlsplit

try:
    import httpx
except ImportError:  # pragma: no cover - project installs httpx2
    import httpx2 as httpx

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
    bucket: str

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> StoredObjectMeta: ...
    def get_object(self, key: str, bucket: str | None = None) -> tuple[bytes, StoredObjectMeta]: ...
    def head_object(self, key: str) -> StoredObjectMeta | None: ...
    def presign_download(self, key: str, ttl_seconds: int | None = None, now: datetime | None = None) -> PresignedDownload: ...
    def verify_presigned(self, bucket: str, key: str, exp: int, sig: str, now: datetime | None = None) -> bool: ...


def _hmac_sha256_bytes(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _validate_storage_key(key: str) -> str:
    clean_key = key.lstrip("/")
    if not clean_key or ".." in Path(clean_key).parts:
        raise CedarError(400, "storage.invalid_key", "Invalid object storage key")
    return clean_key


class LocalFilesystemS3Storage:
    """Local filesystem-backed S3-like object store with SHA-256 metadata and HMAC presigned URLs."""

    def __init__(self, root_dir: Path, bucket: str, signing_secret: str, default_ttl: int = 900) -> None:
        self.root_dir = root_dir.resolve()
        self.bucket = bucket
        self.signing_secret = signing_secret
        self.default_ttl = default_ttl

    def _safe_paths(self, key: str, bucket: str | None = None) -> tuple[Path, Path]:
        target_bucket = bucket or self.bucket
        clean_key = _validate_storage_key(key)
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


class S3ObjectStorage:
    """Real S3 / MinIO compatible object storage using stdlib AWS SigV4 and httpx."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "us-east-1",
        default_ttl: int = 900,
        signing_secret: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.endpoint_url = endpoint_url.rstrip("/")
        parsed = urlsplit(self.endpoint_url)
        if not parsed.scheme or not parsed.netloc:
            raise CedarError(500, "storage.invalid_endpoint", "Invalid S3 endpoint URL")
        self._scheme = parsed.scheme
        self._host = parsed.netloc
        self._base_path = parsed.path.rstrip("/")
        self.bucket = bucket
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.region = region or "us-east-1"
        self.default_ttl = default_ttl
        self.signing_secret = signing_secret
        self._transport = transport
        self._timeout = timeout

    def _canonical_uri(self, key: str, bucket: str | None = None) -> tuple[str, str, str]:
        target_bucket = bucket or self.bucket
        clean_key = _validate_storage_key(key)
        quoted_bucket = quote(target_bucket, safe="~-._")
        quoted_key = quote(clean_key, safe="/~-._")
        canonical_uri = f"{self._base_path}/{quoted_bucket}/{quoted_key}"
        return target_bucket, clean_key, canonical_uri

    def _signing_key(self, date_stamp: str) -> bytes:
        k_date = _hmac_sha256_bytes(f"AWS4{self.secret_access_key}".encode("utf-8"), date_stamp)
        k_region = _hmac_sha256_bytes(k_date, self.region)
        k_service = _hmac_sha256_bytes(k_region, "s3")
        return _hmac_sha256_bytes(k_service, "aws4_request")

    def _build_signed_headers(
        self,
        *,
        method: str,
        canonical_uri: str,
        payload: bytes = b"",
        extra_headers: dict[str, str] | None = None,
        now: datetime | None = None,
    ) -> dict[str, str]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        amz_date = current.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = current.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()

        canonical_map: dict[str, str] = {
            "host": self._host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if extra_headers:
            for k, v in extra_headers.items():
                canonical_map[k.lower().strip()] = " ".join(v.strip().split())

        sorted_keys = sorted(canonical_map.keys())
        canonical_headers = "".join(f"{k}:{canonical_map[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)

        canonical_request = "\n".join(
            [
                method.upper(),
                canonical_uri,
                "",
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            self._signing_key(date_stamp),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        headers = {k: v for k, v in canonical_map.items() if k != "host"}
        headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return headers

    def _client(self) -> httpx.Client:
        return httpx.Client(transport=self._transport, timeout=self._timeout)

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> StoredObjectMeta:
        target_bucket, clean_key, canonical_uri = self._canonical_uri(key)
        digest = hashlib.sha256(data).hexdigest()
        headers = self._build_signed_headers(
            method="PUT",
            canonical_uri=canonical_uri,
            payload=data,
            extra_headers={
                "content-type": content_type,
                "x-amz-meta-cedar-sha256": digest,
            },
        )
        url = f"{self._scheme}://{self._host}{canonical_uri}"
        with self._client() as client:
            resp = client.put(url, content=data, headers=headers)
        if resp.status_code not in (200, 201, 204):
            raise CedarError(502, "storage.s3_error", f"S3 PUT failed with status {resp.status_code}")
        return StoredObjectMeta(
            bucket=target_bucket,
            key=clean_key,
            sha256=digest,
            size=len(data),
            content_type=content_type,
        )

    def head_object(self, key: str, bucket: str | None = None) -> StoredObjectMeta | None:
        target_bucket, clean_key, canonical_uri = self._canonical_uri(key, bucket=bucket)
        headers = self._build_signed_headers(method="HEAD", canonical_uri=canonical_uri)
        url = f"{self._scheme}://{self._host}{canonical_uri}"
        with self._client() as client:
            resp = client.head(url, headers=headers)
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise CedarError(502, "storage.s3_error", f"S3 HEAD failed with status {resp.status_code}")
        size = int(resp.headers.get("content-length") or 0)
        content_type = resp.headers.get("content-type") or "application/octet-stream"
        sha256 = resp.headers.get("x-amz-meta-cedar-sha256") or resp.headers.get("etag", "").strip('"')
        return StoredObjectMeta(
            bucket=target_bucket,
            key=clean_key,
            sha256=sha256,
            size=size,
            content_type=content_type,
        )

    def get_object(self, key: str, bucket: str | None = None) -> tuple[bytes, StoredObjectMeta]:
        target_bucket, clean_key, canonical_uri = self._canonical_uri(key, bucket=bucket)
        headers = self._build_signed_headers(method="GET", canonical_uri=canonical_uri)
        url = f"{self._scheme}://{self._host}{canonical_uri}"
        with self._client() as client:
            resp = client.get(url, headers=headers)
        if resp.status_code == 404:
            raise CedarError(404, "storage.not_found", "Object not found")
        if resp.status_code >= 400:
            raise CedarError(502, "storage.s3_error", f"S3 GET failed with status {resp.status_code}")
        data = resp.content
        content_type = resp.headers.get("content-type") or "application/octet-stream"
        sha256 = resp.headers.get("x-amz-meta-cedar-sha256") or hashlib.sha256(data).hexdigest()
        meta = StoredObjectMeta(
            bucket=target_bucket,
            key=clean_key,
            sha256=sha256,
            size=len(data),
            content_type=content_type,
        )
        return data, meta

    def presign_download(
        self,
        key: str,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> PresignedDownload:
        _target_bucket, _clean_key, canonical_uri = self._canonical_uri(key)
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        ttl = max(1, min(int(ttl), 604800))
        expires_at = current + timedelta(seconds=ttl)

        amz_date = current.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = current.strftime("%Y%m%d")
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"

        query_params = {
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Credential": f"{self.access_key_id}/{credential_scope}",
            "X-Amz-Date": amz_date,
            "X-Amz-Expires": str(ttl),
            "X-Amz-SignedHeaders": "host",
        }
        canonical_querystring = "&".join(
            f"{quote(k, safe='~-._')}={quote(v, safe='~-._')}"
            for k, v in sorted(query_params.items())
        )
        canonical_headers = f"host:{self._host}\n"
        canonical_request = "\n".join(
            [
                "GET",
                canonical_uri,
                canonical_querystring,
                canonical_headers,
                "host",
                "UNSIGNED-PAYLOAD",
            ]
        )
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            self._signing_key(date_stamp),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        url = f"{self._scheme}://{self._host}{canonical_uri}?{canonical_querystring}&X-Amz-Signature={signature}"
        return PresignedDownload(url=url, expires_at=expires_at)

    def verify_presigned(
        self,
        bucket: str,
        key: str,
        exp: int,
        sig: str,
        now: datetime | None = None,
    ) -> bool:
        if not self.signing_secret:
            return False
        current_ts = int((now or datetime.now(timezone.utc)).timestamp())
        if exp < current_ts:
            return False
        msg = f"GET\n{bucket}\n{key.lstrip('/')}\n{exp}".encode("utf-8")
        expected = hmac.new(self.signing_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig)


def get_object_storage() -> ObjectStorage:
    cfg = get_settings().storage
    if cfg.is_configured:
        assert cfg.endpoint_url is not None
        assert cfg.access_key_id is not None
        assert cfg.secret_access_key is not None
        return S3ObjectStorage(
            endpoint_url=cfg.endpoint_url,
            bucket=cfg.bucket,
            access_key_id=cfg.access_key_id,
            secret_access_key=cfg.secret_access_key,
            region=cfg.region or "us-east-1",
            default_ttl=cfg.presign_ttl_seconds,
            signing_secret=cfg.signing_secret,
        )
    return LocalFilesystemS3Storage(
        root_dir=Path(cfg.local_root),
        bucket=cfg.bucket,
        signing_secret=cfg.signing_secret,
        default_ttl=cfg.presign_ttl_seconds,
    )
