"""Contracts for explicitly registered confidential clients and pending consent."""

from datetime import datetime
from typing import Literal, Self
from urllib.parse import parse_qsl
from uuid import UUID

from pydantic import AnyHttpUrl, ConfigDict, Field, field_validator, model_validator

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.api.enums.oauth import ConsentDecision

READ_SCOPE = "cedar.read"
LOOPBACK = {"localhost", "127.0.0.1", "[::1]"}


def checked_url(value: str) -> AnyHttpUrl:
    url = AnyHttpUrl(value)
    # Reject spellings the SDK would silently normalize before comparing callbacks.
    if (
        str(url) != value
        or url.username is not None
        or url.password is not None
        or url.fragment is not None
        or "*" in value
        or (url.scheme != "https" and url.host not in LOOPBACK)
    ):
        raise ValueError("Expected an exact HTTPS URL or HTTP loopback URL")
    return url


class ClientRegistration(CedarInputSchema):
    model_config = ConfigDict(str_strip_whitespace=False)
    client_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")
    name: str = Field(min_length=1, max_length=128, pattern=r"^[^\x00-\x1f\x7f]+$")
    redirect_uris: list[str] = Field(min_length=1, max_length=16)
    scope: Literal["cedar.read"] = READ_SCOPE

    @field_validator("name")
    @classmethod
    def validate_name(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("Missing client name")
        return name.strip()

    @field_validator("redirect_uris")
    @classmethod
    def validate_callbacks(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("Duplicate redirect URI")
        for value in values:
            if len(value) > 2048:
                raise ValueError("Redirect URI too long")
            url = checked_url(value)
            if any(
                key in {"code", "state", "error", "error_description", "iss"}
                for key, _ in parse_qsl(url.query or "", keep_blank_values=True)
            ):
                raise ValueError("Callback contains OAuth response parameters")
        return values


class LocalIssuer(CedarInputSchema):
    model_config = ConfigDict(str_strip_whitespace=False, frozen=True)
    origin: str = Field(max_length=500)

    @model_validator(mode="after")
    def validate_origin(self) -> Self:
        url = checked_url(self.origin + "/")
        if url.host not in LOOPBACK or url.path != "/" or url.query is not None:
            raise ValueError("Expected a loopback origin without a path")
        return self

    @property
    def resource(self) -> str:
        return self.origin + "/mcp"


class PendingConsent(CedarSchema):
    request_id: UUID
    expires_at: datetime
    status: Literal["pending"] = "pending"


class ConsentDetails(PendingConsent):
    grant_days: int
    client_id: str
    client_name: str
    redirect_uri: str
    resource: str
    scope: Literal["cedar.read"]
    user_id: UUID
    username: str


class ConsentSubmission(CedarInputSchema):
    decision: ConsentDecision
    # Compare the account on screen with the session at submission time.
    user_id: UUID


class ConsentResult(CedarSchema):
    redirect_uri: str


class CodeBinding(CedarInputSchema):
    model_config = ConfigDict(str_strip_whitespace=False)
    redirect_uri: str = Field(min_length=1, max_length=2048)
    code_verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$", repr=False)


class GrantSummary(CedarSchema):
    id: UUID
    client_id: str
    client_name: str
    resource: str
    scope: Literal["cedar.read"]
    created_at: datetime
    expires_at: datetime
    client_enabled: bool


class GrantList(CedarSchema):
    user_id: UUID
    items: list[GrantSummary]
    next_offset: int | None


class GrantQuery(CedarInputSchema):
    offset: int = Field(default=0, ge=0, le=2147483647)
