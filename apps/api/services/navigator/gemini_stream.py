"""Gemini SSE transport. Only checked display text can leave the current turn."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from time import monotonic

import httpx2
from httpx2 import Client as StreamClient
from pydantic import Field
from pydantic_core import from_json

from apps.api.db.serialization import CedarSchema
from apps.api.schemas.navigator import StreamDelta
from apps.api.services.navigator.gateway import (
    DIRECT_ANSWER_LIMIT,
    Payload,
    Turn,
    Unavailable,
    checked_markdown,
)


class Part(CedarSchema):
    text: str = Field(default="", strict=True, repr=False)
    thought: bool = Field(default=False, strict=True)
    functionCall: Payload | None = None


class Content(CedarSchema):
    parts: list[Part] = Field(default_factory=list, max_length=20)


class Choice(CedarSchema):
    index: int = Field(default=0, ge=0, le=0, strict=True)
    content: Content | None = None
    finishReason: str | None = None


class Packet(CedarSchema):
    modelVersion: str | None = None
    candidates: list[Choice] = Field(default_factory=list, max_length=1)
    usageMetadata: Payload | None = None
    error: Payload | None = None
    promptFeedback: Payload | None = None


def packets(lines: Iterable[str]) -> Iterator[Packet]:
    fields: list[str] = []
    size = 0
    for line in lines:
        size += len(line) + 1
        if size > 2_000_000:
            raise Unavailable("invalid_reply")
        if line.startswith("data:"):
            fields.append(line[5:].removeprefix(" "))
        elif not line and fields:
            yield Packet.model_validate_json("\n".join(fields), strict=True)
            fields.clear()
    if fields:
        raise Unavailable("invalid_reply")


def preview(raw: str, schema: Payload, purpose: str, chinese: bool) -> str:
    """Decode only a partial string at a known display path, never arbitrary JSON."""
    try:
        doc = from_json(raw, allow_partial="trailing-strings")
        fields = schema.get("properties")
        if not isinstance(doc, dict) or not isinstance(fields, dict):
            return ""
        if purpose == "plan":
            spec = fields.get("call")
            if not isinstance(spec, dict) or not any(
                isinstance(option, dict) and option.get("required") == ["direct_answer"]
                for option in spec.get("anyOf", [])
            ):
                return ""
            call = doc.get("call")
            if (
                not isinstance(call, dict)
                or set(call) != {"direct_answer"}
                or doc.get("finish", True) is not True
            ):
                return ""
            value = call["direct_answer"]
            if (
                not isinstance(value, str)
                or len(value) > DIRECT_ANSWER_LIMIT
                or any(ch.isdigit() for ch in value)
            ):
                return ""
        elif purpose == "answer" and "placement" not in fields:
            source = fields.get("source")
            if not isinstance(source, dict) or doc.get("source") not in source.get(
                "enum", []
            ):
                return ""
            if "steps" in fields:
                steps = fields["steps"]
                if not isinstance(steps, dict) or doc.get("steps") != list(
                    range(steps["minItems"])
                ):
                    return ""
            value = doc.get("markdown")
            if not isinstance(value, str) or len(value) > 4000:
                return ""
        else:
            return ""
        return checked_markdown(value, chinese=chinese)
    except (ValueError, Unavailable):
        # Split JSON escapes, partial UTF-16 pairs and incomplete fields are not displayable.
        return ""


@dataclass
class Display:
    turn: Turn
    schema: Payload
    shown: str = ""
    last_check: float = 0

    def push(self, text: str) -> None:
        if self.turn.purpose == "summary" or not self.turn.scope.emit:
            return
        now = monotonic()
        if self.last_check and now - self.last_check < 0.08:
            return
        value = preview(
            text, self.schema, self.turn.purpose, self.turn.ask.language == "zh-CN"
        )
        if not value.startswith(self.shown) or value == self.shown:
            return
        # Every preview must still belong to a live authorized run. Never wait on
        # a network write with the conversation row locked.
        self.turn.validate("generating")
        self.turn.scope.db.commit()
        self.last_check = now
        self.turn.scope.emit(
            StreamDelta(text=value[len(self.shown) :], language=self.turn.ask.language)
        )
        self.shown = value


def collect(
    turn: Turn, body: Payload, lines: Iterable[str], deadline: float
) -> Payload:
    config = body.get("generationConfig")
    schema = config.get("responseJsonSchema") if isinstance(config, dict) else None
    if not isinstance(schema, dict):
        raise Unavailable("invalid_reply")
    display = Display(turn, schema)
    output = ""
    version = finish = usage = None
    for item in packets(lines):
        if monotonic() > deadline:
            raise Unavailable("timeout")
        if item.error or (item.promptFeedback or {}).get("blockReason"):
            raise Unavailable("provider")
        if item.modelVersion:
            if item.modelVersion != turn.route.model:
                raise Unavailable("model_version")
            version = item.modelVersion
        if not item.candidates:
            if finish and item.usageMetadata is not None:
                usage = item.usageMetadata
            continue
        choice = item.candidates[0]
        if finish:
            raise Unavailable("invalid_reply")
        finish = choice.finishReason
        if finish:
            usage = item.usageMetadata
        for part in choice.content.parts if choice.content else ():
            if part.functionCall is not None:
                raise Unavailable("invalid_tool")
            if not part.thought:
                output += part.text
        if len(output) > 65536:
            raise Unavailable("invalid_reply")
        if version and not finish:
            display.push(output)
    # A truncated stream may already have interim token counts. Without a
    # terminal usage receipt leave the original reservation in place.
    if not finish or usage is None:
        raise Unavailable("invalid_reply")
    # One accounting record for the complete stream. Usage is cumulative.
    return {
        "modelVersion": version,
        "usageMetadata": usage,
        "blocked": finish != "STOP" or not output,
        "candidates": [{"content": {"parts": [{"text": output}]}}],
    }


def generate(turn: Turn, body: Payload, timeout: float) -> Payload:
    if turn.route.provider != "gemini" or turn.route.interface != "generateContent":
        raise Unavailable("protocol")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{turn.route.model}:streamGenerateContent?alt=sse"
    deadline = monotonic() + timeout
    try:
        with StreamClient(
            timeout=timeout, trust_env=False, follow_redirects=False
        ) as client:
            with client.stream(
                "POST",
                url,
                json=body,
                headers={
                    "x-goog-api-key": turn.scope.settings.key,
                    "Accept": "text/event-stream",
                },
            ) as response:
                if response.status_code == 404:
                    raise Unavailable("model_unavailable")
                if response.status_code != 200:
                    raise Unavailable(
                        "rate_limited" if response.status_code == 429 else "provider"
                    )
                if (
                    response.headers.get("content-type", "")
                    .split(";")[0]
                    .strip()
                    .lower()
                    != "text/event-stream"
                ):
                    raise Unavailable("provider")
                return collect(turn, body, response.iter_lines(), deadline)
    except httpx2.TimeoutException:
        raise Unavailable("timeout") from None
    except (httpx2.HTTPError, ValueError, TypeError, UnicodeError):
        raise Unavailable("provider") from None
