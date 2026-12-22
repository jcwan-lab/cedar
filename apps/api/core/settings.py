from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
import os

from apps.api.enums.mcp import MCPHttpMode

CEDAR_VERSION = "1.0.2"
DEFAULT_DATABASE_URL = "postgresql+psycopg://cedar:cedar_dev_password@127.0.0.1:5432/cedar"


def _env_bool(name: str, default: bool | None = None) -> bool | None:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw.strip())


def _env_csv(name: str, *, reject_empty: bool = False) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if not raw:
        return ()
    items = tuple(item.strip() for item in raw.split(","))
    if reject_empty and "" in items:
        raise ValueError(f"{name} contains an empty list entry")
    return tuple(filter(None, items))


@dataclass(frozen=True)
class ServerSettings:
    title: str = "CEDAR API"
    version: str = CEDAR_VERSION
    log_level: str = "INFO"
    cors_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "ServerSettings":
        return cls(
            log_level=(os.environ.get("CEDAR_LOG_LEVEL") or "INFO").upper(),
            cors_origins=_env_csv("CEDAR_CORS_ORIGINS"),
        )


@dataclass(frozen=True)
class DatabaseSettings:
    url: str = DEFAULT_DATABASE_URL
    echo: bool = False
    pool_pre_ping: bool = True

    @classmethod
    def from_env(cls) -> "DatabaseSettings":
        return cls(
            url=os.environ.get("CEDAR_DATABASE_URL") or DEFAULT_DATABASE_URL,
            echo=bool(_env_bool("CEDAR_DB_ECHO", False)),
            pool_pre_ping=True,
        )


@dataclass(frozen=True)
class MCPSettings:
    http_enabled: bool = False
    oauth_config: str | None = None
    builtin_issuer: str | None = None
    session_token: str = field(default="", repr=False)
    signing_key_file: str | None = None
    http_mode: MCPHttpMode = MCPHttpMode.LOCAL
    oauth_tools: tuple[str, ...] = ()
    trusted_proxies: tuple[str, ...] = ()
    allowed_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "MCPSettings":
        try:
            mode = MCPHttpMode(os.environ.get("CEDAR_MCP_HTTP_MODE", "local"))
        except ValueError:
            raise ValueError("CEDAR_MCP_HTTP_MODE must be local or remote") from None
        return cls(
            http_mode=mode,
            oauth_tools=_env_csv("CEDAR_MCP_OAUTH_TOOLS", reject_empty=True),
            trusted_proxies=_env_csv("CEDAR_MCP_TRUSTED_PROXIES", reject_empty=True),
            allowed_origins=_env_csv("CEDAR_MCP_ALLOWED_ORIGINS", reject_empty=True),
            http_enabled=bool(_env_bool("CEDAR_MCP_HTTP_ENABLED", False)),
            oauth_config=os.environ.get("CEDAR_MCP_OAUTH_CONFIG") or None,
            builtin_issuer=os.environ.get("CEDAR_OAUTH_ISSUER") or None,
            signing_key_file=os.environ.get("CEDAR_OAUTH_SIGNING_KEY_FILE") or None,
            session_token=os.environ.get("CEDAR_MCP_SESSION_TOKEN", "").strip(),
        )


@dataclass(frozen=True)
class AuthSettings:
    web_session_ttl_hours: int = 12
    cli_session_ttl_days: int = 7
    cookie_secure: bool | None = None
    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300

    @property
    def web_session_ttl(self) -> timedelta:
        return timedelta(hours=self.web_session_ttl_hours)

    @property
    def cli_session_ttl(self) -> timedelta:
        return timedelta(days=self.cli_session_ttl_days)

    @classmethod
    def from_env(cls) -> "AuthSettings":
        return cls(
            web_session_ttl_hours=_env_int("CEDAR_WEB_SESSION_TTL_HOURS", 12),
            cli_session_ttl_days=_env_int("CEDAR_CLI_SESSION_TTL_DAYS", 7),
            cookie_secure=_env_bool("CEDAR_COOKIE_SECURE", None),
            login_rate_limit_attempts=_env_int("CEDAR_LOGIN_RATE_LIMIT_ATTEMPTS", 5),
            login_rate_limit_window_seconds=_env_int("CEDAR_LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300),
        )


@dataclass(frozen=True)
class StorageSettings:
    endpoint_url: str | None = None
    region: str | None = None
    bucket: str = "cedar-local"
    access_key_id: str | None = None
    secret_access_key: str | None = None
    presign_ttl_seconds: int = 900
    local_root: str = ".cedar_storage"
    signing_secret: str = "cedar-local-dev-storage-secret"

    @property
    def is_configured(self) -> bool:
        return bool(self.endpoint_url and self.bucket and self.access_key_id and self.secret_access_key)

    @classmethod
    def from_env(cls) -> "StorageSettings":
        return cls(
            endpoint_url=os.environ.get("CEDAR_S3_ENDPOINT_URL") or None,
            region=os.environ.get("CEDAR_S3_REGION") or None,
            bucket=os.environ.get("CEDAR_S3_BUCKET") or "cedar-local",
            access_key_id=os.environ.get("CEDAR_S3_ACCESS_KEY_ID") or None,
            secret_access_key=os.environ.get("CEDAR_S3_SECRET_ACCESS_KEY") or None,
            presign_ttl_seconds=_env_int("CEDAR_S3_PRESIGN_TTL_SECONDS", 900),
            local_root=os.environ.get("CEDAR_LOCAL_STORAGE_ROOT") or ".cedar_storage",
            signing_secret=os.environ.get("CEDAR_STORAGE_SIGNING_SECRET") or "cedar-local-dev-storage-secret",
        )


@dataclass(frozen=True)
class BrokerSettings:
    url: str | None = None
    scheduler_probe: bool = False

    @classmethod
    def from_env(cls) -> "BrokerSettings":
        return cls(
            url=os.environ.get("CEDAR_BROKER_URL") or None,
            scheduler_probe=bool(_env_bool("CEDAR_SCHEDULER_PROBE", False)),
        )


@dataclass(frozen=True)
class ArgoSettings:
    mode: str = "local_sim"
    server_url: str | None = None
    namespace: str = "evaluation"
    token: str | None = None

    @classmethod
    def from_env(cls) -> "ArgoSettings":
        return cls(
            mode=(os.environ.get("CEDAR_ARGO_MODE") or "local_sim").strip().lower(),
            server_url=os.environ.get("CEDAR_ARGO_SERVER_URL") or None,
            namespace=(os.environ.get("CEDAR_ARGO_NAMESPACE") or "evaluation").strip(),
            token=os.environ.get("CEDAR_ARGO_TOKEN") or None,
        )


@dataclass(frozen=True)
class AppSettings:
    server: ServerSettings
    database: DatabaseSettings
    auth: AuthSettings
    storage: StorageSettings
    broker: BrokerSettings
    argo: ArgoSettings
    mcp: MCPSettings = field(default_factory=MCPSettings)

    @classmethod
    def from_env(cls) -> "AppSettings":
        return cls(
            server=ServerSettings.from_env(),
            database=DatabaseSettings.from_env(),
            auth=AuthSettings.from_env(),
            storage=StorageSettings.from_env(),
            broker=BrokerSettings.from_env(),
            argo=ArgoSettings.from_env(),
            mcp=MCPSettings.from_env(),
        )


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    return AppSettings.from_env()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
