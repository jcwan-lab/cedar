from collections.abc import Callable
from typing import Literal
from uuid import UUID
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
import os

from apps.api.core.navigator_policy import review_screened_text
from apps.api.enums.mcp import MCPHttpMode

CEDAR_VERSION = "1.0.3"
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
class ContextPolicy:
    total: int = 32_000
    system: int = 1_600
    history: int = 3_200
    working: int = 11_200
    memory: int = 1_600
    business: int = 4_800
    tool: int = 4_800
    reserved: int = 4_800
    working_parts: tuple[int, int, int, int] = (2400, 6400, 1600, 800)
    local_high: int = 80
    local_target: int = 50
    urgent: int = 10_080
    global_high: int = 25_600
    global_target: int = 19_200
    borrow_percent: int = 150

    @property
    def valid(self) -> bool:
        budgets = (self.system, self.history, self.working, self.memory, self.business, self.tool, self.reserved)
        return (
            min(*budgets, *self.working_parts) > 0
            and sum(budgets) == self.total == 32_000 and self.reserved == 4_800
            and sum(self.working_parts) == self.working
            and 0 < self.local_target < self.local_high < 100
            and self.working * self.local_high < self.urgent * 100 < self.working * 100
            and 0 < self.global_target < self.global_high < self.total - self.reserved
            and 100 <= self.borrow_percent <= 150
        )


@dataclass(frozen=True)
class RedactedText:
    """Reviewed text with exact, server-only placeholder bindings for search."""
    text: str = field(repr=False)
    bindings: tuple[tuple[str, str], ...] = field(repr=False)


@dataclass(frozen=True)
class NavigatorSettings:
    # Explicitly injected by isolated acceptance fixtures, never read from a client or environment.
    isolated_actions: bool = False
    context: ContextPolicy = field(default_factory=ContextPolicy)
    enabled: bool = True
    request_timeout_seconds: int = 60
    queries_per_minute: int = 30
    concurrent_per_user: int = 2
    generation_timeout_seconds: int = 30
    workspace_daily_micros: int = 0
    platform_daily_micros: int = 0
    accounting_days: int = 90
    model: str = "gemini-3.5-flash-lite"
    key: str = field(default="", repr=False)
    writes_enabled: bool = False
    allow_model: bool = False
    generated_history_only: bool = False
    requires_external_consent: bool = False
    # Only an explicitly selected server policy can approve a text source.
    review_text: Callable[
        [UUID, UUID, Literal["current", "history", "reply"], str], str | RedactedText | None
    ] | None = field(default=None, repr=False)

    @property
    def model_enabled(self) -> bool:
        return bool(self.enabled and self.allow_model and self.key and self.context.valid
            and self.model in {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"}
            and min(self.workspace_daily_micros, self.platform_daily_micros) > 0)

    @classmethod
    def from_env(cls) -> "NavigatorSettings":
        def amount(name: str) -> int:
            try:
                return max(0, _env_int("CEDAR_NAVIGATOR_" + name, 0))
            except ValueError:
                return 0

        screened = os.getenv("CEDAR_NAVIGATOR_TEXT_POLICY") == "screened-v1"
        return cls(
            review_text=review_screened_text if screened else None,
            requires_external_consent=screened,
            generated_history_only=screened,
            enabled=bool(_env_bool("CEDAR_NAVIGATOR_ENABLED", cls.enabled)),
            writes_enabled=bool(_env_bool("CEDAR_NAVIGATOR_WRITES_ENABLED", False)),
            allow_model=bool(_env_bool("CEDAR_NAVIGATOR_ALLOW_MODEL", False)),
            key=os.getenv("GEMINI_API_KEY", "").strip(),
            model=os.getenv("CEDAR_NAVIGATOR_MODEL", "gemini-3.5-flash-lite"),
            workspace_daily_micros=amount("WORKSPACE_DAILY_MICROS"),
            platform_daily_micros=amount("PLATFORM_DAILY_MICROS"),
            queries_per_minute=amount("QUERIES_PER_MINUTE") or 30,
            concurrent_per_user=amount("CONCURRENT_PER_USER") or 2,
            accounting_days=max(1,amount("ACCOUNTING_DAYS") or 90),
        )


@dataclass(frozen=True)
class AppSettings:
    navigator: NavigatorSettings = field(default_factory=NavigatorSettings, kw_only=True)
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
            navigator=NavigatorSettings.from_env(),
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
