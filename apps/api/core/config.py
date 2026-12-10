from apps.api.core.settings import (
    AppSettings,
    AuthSettings,
    BrokerSettings,
    DEFAULT_DATABASE_URL,
    DatabaseSettings,
    ServerSettings,
    StorageSettings,
    clear_settings_cache,
    get_settings,
)


def get_database_url() -> str:
    return get_settings().database.url


def get_cookie_secure_override() -> bool | None:
    return get_settings().auth.cookie_secure


__all__ = [
    "AppSettings",
    "AuthSettings",
    "BrokerSettings",
    "DEFAULT_DATABASE_URL",
    "DatabaseSettings",
    "StorageSettings",
    "clear_settings_cache",
    "get_cookie_secure_override",
    "get_database_url",
    "get_settings",
]
