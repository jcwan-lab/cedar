from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from apps.api.core.settings import get_settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_token_hash(expected_hash: str | None, raw_token: str | None) -> bool:
    if not expected_hash or not raw_token:
        return False
    return hmac.compare_digest(expected_hash, hash_token(raw_token))


class LoginRateLimiter:
    """Sliding-window in-memory login failure rate limiter (single-instance)."""

    def __init__(self, max_attempts: int | None = None, window_seconds: int | None = None) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._attempts: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = Lock()

    def _effective_limits(self) -> tuple[int, timedelta]:
        auth_cfg = get_settings().auth
        attempts = self._max_attempts if self._max_attempts is not None else auth_cfg.login_rate_limit_attempts
        window_s = (
            self._window_seconds
            if self._window_seconds is not None
            else auth_cfg.login_rate_limit_window_seconds
        )
        return attempts, timedelta(seconds=window_s)

    def _prune(self, key: str, now: datetime) -> deque[datetime]:
        _, window = self._effective_limits()
        bucket = self._attempts[key]
        cutoff = now - window
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        return bucket

    def is_limited(self, key: str, now: datetime | None = None) -> bool:
        current = now or datetime.now(timezone.utc)
        max_attempts, _ = self._effective_limits()
        with self._lock:
            bucket = self._prune(key, current)
            return len(bucket) >= max_attempts

    def record_failure(self, key: str, now: datetime | None = None) -> None:
        current = now or datetime.now(timezone.utc)
        with self._lock:
            bucket = self._prune(key, current)
            bucket.append(current)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear_all(self) -> None:
        with self._lock:
            self._attempts.clear()


login_rate_limiter = LoginRateLimiter()
