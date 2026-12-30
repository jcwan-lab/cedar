"""Ephemeral tool exchange framing. Never persist native parts."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from apps.api.services.navigator.context import Unit


class Signatures(StrEnum):
    REQUIRED = "required"
    OPTIONAL = "optional"
    SDK = "sdk"


@dataclass(frozen=True)
class ModelRoute:
    provider: str
    model: str
    interface: str
    signatures: Signatures | None = None


class Exchange(Protocol):
    def protect(self, key: str, tokens: int) -> Unit: ...


class NativePart(BaseModel):
    model_config = ConfigDict(extra="allow", hide_input_in_errors=True)
    functionCall: dict[str, JsonValue] | None = Field(None, repr=False)
    functionResponse: dict[str, JsonValue] | None = Field(None, repr=False)
    thoughtSignature: str | None = Field(None, repr=False)


class GeminiExchange:
    """Keep untouched parts with their paired responses for this turn only."""

    def __init__(self, mode: Signatures) -> None:
        self._mode = mode
        self._steps: list[tuple[list[NativePart], list[NativePart]]] = []
        self._calls = 0
        self._ids: set[str] = set()

    def append(self, model: Sequence[object], responses: Sequence[object]) -> None:
        try:
            parts = [NativePart.model_validate(raw).model_copy(deep=True) for raw in model]
            results = [NativePart.model_validate(raw).model_copy(deep=True) for raw in responses]
        except ValidationError:
            raise ValueError("Malformed native exchange") from None
        calls = [p for p in parts if p.functionCall is not None]
        if not calls or len(calls) != len(results) or any(p.functionResponse is not None for p in parts):
            raise ValueError("Incomplete tool exchange")
        if self._mode == Signatures.REQUIRED and not calls[0].thoughtSignature:
            raise ValueError("Missing function call signature")
        if len(self._steps) >= 3 or self._calls + len(calls) > 5:
            raise ValueError("Turn limit reached")
        ids: set[str] = set()
        for part, result in zip(calls, results, strict=True):
            call, response = part.functionCall, result.functionResponse
            if (
                not call
                or not response
                or not isinstance(call.get("name"), str)
                or not call["name"]
                or response.get("name") != call["name"]
                or response.get("id") != call.get("id")
                or result.functionCall is not None
                or result.thoughtSignature is not None
            ):
                raise ValueError("Mismatched tool response")
            if "id" in call:
                key = call["id"]
                if not isinstance(key, str) or not key or key in ids or key in self._ids:
                    raise ValueError("Invalid or duplicate native call id")
                ids.add(key)
        self._ids.update(ids)
        self._steps.append((parts, results))
        self._calls += len(calls)

    def replay(self) -> list[dict[str, JsonValue]]:
        if self._mode == Signatures.SDK:
            return []
        return [
            {"role": role, "parts": [part.model_dump(mode="json", exclude_unset=True) for part in parts]}
            for step in self._steps
            for role, parts in zip(("model", "user"), step, strict=True)
        ]

    def protect(self, key: str, tokens: int) -> Unit:
        return Unit(key, tokens, protected=True)


def exchange_for(route: ModelRoute, *, other: Exchange | None = None) -> Exchange:
    if route.provider != "gemini":
        if other is None:
            raise ValueError("No provider adapter")
        return other
    if (
        route.interface != "generateContent"
        or route.signatures is None
        or route.model not in {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite"}
    ):
        raise ValueError("Unverified Gemini route")
    return GeminiExchange(route.signatures)
