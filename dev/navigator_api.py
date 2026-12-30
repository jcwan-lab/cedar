"""Loopback development entry point. Production uses apps.api.main:app."""

import os
from dataclasses import replace

from fastapi import FastAPI
from sqlalchemy.engine import make_url

from apps.api.core.navigator_policy import review_screened_text as review_dev_text
from apps.api.core.settings import AppSettings

def dev_settings(base: AppSettings) -> AppSettings:
    nav = base.navigator
    db = make_url(base.database.url)
    socket = db.query.get("host")
    local_socket = (
        not db.host
        and isinstance(socket, str)
        and socket.startswith("/")
        and "," not in socket
    )
    loopback = db.host in ("127.0.0.1", "::1", "localhost") and not socket
    if not (local_socket or loopback) or {"hostaddr", "service"}.intersection(db.query):
        return base

    # A configured zero remains a kill switch. Use a small shared daily cap otherwise.
    def limit(key: str, configured: int) -> int:
        return (
            configured
            if f"CEDAR_NAVIGATOR_{key}_DAILY_MICROS" in os.environ
            else 100_000
        )

    return replace(
        base,
        navigator=replace(
            nav,
            allow_model=nav.allow_model
            if "CEDAR_NAVIGATOR_ALLOW_MODEL" in os.environ
            else bool(nav.key),
            workspace_daily_micros=limit("WORKSPACE", nav.workspace_daily_micros),
            platform_daily_micros=limit("PLATFORM", nav.platform_daily_micros),
            review_text=review_dev_text,
            generated_history_only=True,
        ),
    )


def application() -> FastAPI:
    from apps.api.main import create_app

    return create_app(dev_settings(AppSettings.from_env()))
