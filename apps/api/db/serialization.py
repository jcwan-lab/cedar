from collections.abc import Sequence
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from apps.api.db.display_ids import MAX_DISPLAY_ID

DisplayId = Annotated[int, Field(strict=True, ge=1, le=MAX_DISPLAY_ID)]

T = TypeVar("T", bound=BaseModel)


class CedarSchema(BaseModel):
    """Base schema for API responses and internal named DTOs."""

    model_config = ConfigDict(from_attributes=True, use_enum_values=False)


class CedarInputSchema(BaseModel):
    """Base schema for HTTP request payloads; rejects unknown fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page(CedarSchema, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


def to_schema(orm_obj: object, schema_cls: type[T]) -> T:
    return schema_cls.model_validate(orm_obj)


def to_schema_list(orm_objs: Sequence[object], schema_cls: type[T]) -> list[T]:
    return [schema_cls.model_validate(obj) for obj in orm_objs]
