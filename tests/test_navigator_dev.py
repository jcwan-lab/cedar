"""Dev-only Gemini configuration and public request boundaries."""

from dataclasses import replace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from apps.api.core.settings import AppSettings
from apps.api.services.navigator.parameters import Creation
from dev.navigator_api import dev_settings, review_dev_text


def test_dev_chat_is_local_and_respects_kill_switches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CEDAR_NAVIGATOR_ENABLED", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-provider-only")
    monkeypatch.setenv(
        "CEDAR_DATABASE_URL", "postgresql+psycopg:///demo?host=/tmp/test"
    )
    for key in ("ALLOW_MODEL", "WORKSPACE_DAILY_MICROS", "PLATFORM_DAILY_MICROS"):
        monkeypatch.delenv("CEDAR_NAVIGATOR_" + key, raising=False)
    base = AppSettings.from_env()
    assert base.navigator.enabled
    assert not base.navigator.model_enabled and not base.navigator.review_text
    settings = dev_settings(base).navigator
    assert settings.model_enabled and settings.review_text is review_dev_text
    assert settings.generated_history_only
    assert settings.workspace_daily_micros == settings.platform_daily_micros == 100_000
    for url in (
        "postgresql://example.invalid/db",
        "postgresql://localhost/db?host=example.invalid",
        "postgresql:///demo?host=/tmp/test,example.invalid",
        "postgresql://localhost/db?hostaddr=192.0.2.1",
    ):
        remote = replace(base, database=replace(base.database, url=url))
        assert dev_settings(remote).navigator.review_text is None
    for name, value in (
        ("CEDAR_NAVIGATOR_ENABLED", "false"),
        ("CEDAR_NAVIGATOR_ALLOW_MODEL", "false"),
        ("CEDAR_NAVIGATOR_PLATFORM_DAILY_MICROS", "0"),
        ("CEDAR_NAVIGATOR_WORKSPACE_DAILY_MICROS", "0"),
        ("GEMINI_API_KEY", ""),
    ):
        with monkeypatch.context() as env:
            env.setenv(name, value)
            assert not dev_settings(AppSettings.from_env()).navigator.model_enabled


def test_sensitive_messages_are_not_approved() -> None:
    user, thread = uuid4(), uuid4()
    for text in (
        "password=synthetic",
        "test@example.org",
        "Bearer synthetic",
        "密钥：synthetic",
    ):
        assert review_dev_text(user, thread, "current", text) is None
        assert review_dev_text(user, thread, "history", text) is None
    assert "MemberName" not in (
        review_dev_text(user, thread, "reply", "MemberName") or ""
    )
    assert (
        review_dev_text(user, thread, "current", "当前有多少用户") == "当前有多少用户"
    )


@pytest.mark.parametrize(
    "following",
    [
        ["projects.create"],
        ["datasets.create", "datasets.create"],
        ["admin.delete"],
        ["datasets.create", "runners.create", "evaluations.create"],
    ],
)
def test_invalid_following_actions(following: list[str]) -> None:
    with pytest.raises(ValidationError):
        Creation(
            feature_id="projects.create",
            request_quote="Create a project",
            following=following,
        )
