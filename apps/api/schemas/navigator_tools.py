"""English tool output contract. Private labels and localized prose stay in the presentation layer."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from apps.api.db.serialization import CedarSchema
from apps.api.schemas.navigator_views import Counts


class Decision(StrEnum):
    READY = "READY"
    MISSING = "MISSING_INPUT"
    AMBIGUOUS = "AMBIGUOUS"
    WEB_ONLY = "WEB_ONLY"
    FORBIDDEN = "FORBIDDEN"
    UNKNOWN = "UNKNOWN"
    UNSUPPORTED = "UNSUPPORTED"
    UNAVAILABLE = "UNAVAILABLE"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"


class ToolData(CedarSchema):
    readers: list[str] = Field(default_factory=list)
    counts: Counts | None = None
    tool: str
    feature_id: str | None = None
    product_supported: bool | None = None
    navigator_supported: bool | None = None
    permission_granted: bool | None = None
    confirmation_required: bool = False
    missing_parameters: list[str] = Field(default_factory=list)
    count: int = 0
    refs: list[str] = Field(default_factory=list)


class ToolResult(CedarSchema):
    code: Decision
    message: str
    data: ToolData

    @model_validator(mode="after")
    def english_projection(self) -> Self:
        if not self.message.isascii() or not self.data.model_dump_json().isascii():
            raise ValueError(
                "Use fixed English tool descriptions and opaque references"
            )
        return self
