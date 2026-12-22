"""Validate MCP HTTP configuration before registering any routes."""

from ipaddress import ip_address
import re

from cryptography.exceptions import UnsupportedAlgorithm
from pydantic import AnyHttpUrl

from apps.api.core.settings import AppSettings
from apps.api.core.signing_key import load_signing_key
from apps.api.enums.mcp import MCPHttpMode

_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _validate_origin(origin: str) -> None:
    try:
        url = AnyHttpUrl(origin)
    except ValueError:
        raise ValueError("Expected a valid HTTPS origin") from None
    host = url.host or ""
    labels = host.split(".")
    if (
        url.scheme != "https"
        or len(host) > 253
        or len(labels) < 2
        or labels[-1] == "localhost"
        or labels[-1].isdigit()
        or not all(_DNS_LABEL.fullmatch(label) for label in labels)
        or origin != f"https://{host}" + (f":{url.port}" if url.port != 443 else "")
        or not url.port
    ):
        raise ValueError("Expected a canonical HTTPS DNS origin without path, credentials or trailing slash")


def _validate_proxies(proxies: tuple[str, ...]) -> None:
    try:
        addresses = {ip_address(value) for value in proxies}
    except ValueError:
        raise ValueError("CEDAR_MCP_TRUSTED_PROXIES requires individual proxy IP addresses") from None
    if not addresses or len(addresses) != len(proxies) or any(
        ip.is_unspecified or ip.is_multicast or "%" in str(ip) for ip in addresses
    ):
        raise ValueError("CEDAR_MCP_TRUSTED_PROXIES requires distinct unicast proxy addresses")


def validate_mcp_http(settings: AppSettings) -> None:
    mcp = settings.mcp
    if mcp.builtin_issuer and (not mcp.http_enabled or mcp.oauth_config):
        raise ValueError("CEDAR_OAUTH_ISSUER requires MCP HTTP and excludes CEDAR_MCP_OAUTH_CONFIG")
    if mcp.oauth_tools and not (mcp.http_enabled and mcp.builtin_issuer and mcp.http_mode is MCPHttpMode.LOCAL):
        raise ValueError("CEDAR_MCP_OAUTH_TOOLS requires local HTTP with the built-in issuer")
    if mcp.http_mode is MCPHttpMode.LOCAL:
        if mcp.trusted_proxies or mcp.allowed_origins:
            raise ValueError("MCP proxy and origin lists require remote mode")
        return
    if mcp.http_mode is not MCPHttpMode.REMOTE:
        raise ValueError("Invalid CEDAR_MCP_HTTP_MODE")
    if not mcp.http_enabled or not mcp.builtin_issuer:
        raise ValueError("Remote mode requires CEDAR_MCP_HTTP_ENABLED and CEDAR_OAUTH_ISSUER")
    if mcp.session_token:
        raise ValueError("Unset CEDAR_MCP_SESSION_TOKEN for remote HTTP")
    if settings.auth.cookie_secure is not True:
        raise ValueError("Remote mode requires CEDAR_COOKIE_SECURE=true")
    _validate_origin(mcp.builtin_issuer)
    _validate_proxies(mcp.trusted_proxies)
    if mcp.builtin_issuer not in mcp.allowed_origins or len(set(mcp.allowed_origins)) != len(mcp.allowed_origins):
        raise ValueError("CEDAR_MCP_ALLOWED_ORIGINS must include the issuer and contain no duplicates")
    for origin in mcp.allowed_origins:
        _validate_origin(origin)
    if not mcp.signing_key_file:
        raise ValueError("Remote mode requires CEDAR_OAUTH_SIGNING_KEY_FILE")
    try:
        load_signing_key(mcp.signing_key_file)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        raise ValueError("CEDAR_OAUTH_SIGNING_KEY_FILE requires a readable RSA PEM key (2048+ bits)") from None
