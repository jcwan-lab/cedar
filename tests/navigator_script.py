"""Supply explicit synthetic Gemini calls in integration tests, never infer them from text."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from apps.api.services.navigator import chat, gateway
from apps.api.services.navigator.structured import StructuredTurn
from apps.api.services.navigator.gateway import Payload
from apps.api.services.navigator.protocol import ModelRoute


def synthetic_prose(source: str, chinese: bool, private: bool, code: str) -> str:
    text = "你好！我是 CEDAR Navigator。" if chinese else "Hello from CEDAR Navigator."
    if code == "MISSING_INPUT":
        text = "请填写参数。" if chinese else "Complete the required fields."
    if code == "WEB_ONLY":
        text = "请前往网页操作。" if chinese else "Continue in the Web UI."
    if private:
        return json.dumps(dict(source=source, markdown="", placement="after"))
    return json.dumps(dict(source=source, markdown=text))


type Provider = Callable[[ModelRoute, str, str, Payload, float], Payload]


def with_answers(provider: Provider) -> Provider:
    """Extend a scripted planner with a deterministic, billed final generation."""

    def respond(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        request = body.get("generateContentRequest", body)
        schema = request["generationConfig"].get("responseJsonSchema", {})
        if (
            schema.get("required", [])[:2] != ["source", "markdown"]
            or "steps" in schema["required"]
        ):
            return provider(route, method, key, body, timeout)
        if method == "countTokens":
            return {"totalTokens": 300}
        data = json.loads(request["contents"][0]["parts"][0]["text"])
        context = data["context"]
        reply = synthetic_prose(
            context["source"],
            context["language"] == "zh-CN",
            "placement" in schema["required"],
            data["observations"][-1]["code"],
        )
        return dict(
            modelVersion=route.model,
            usageMetadata=dict(promptTokenCount=300, totalTokenCount=350),
            candidates=[dict(content=dict(parts=[dict(text=reply)]))],
        )

    return respond


def approve_fixture(member: UUID, cid: UUID, source: str, text: str) -> str:
    return text


@contextmanager
def scripted(client: TestClient, *calls: dict[str, object]) -> Iterator[None]:
    """Scope the provider double to a single request, including any discovery calls."""
    if not calls:
        yield
        return
    state = client.app.state
    settings = state.settings
    config = replace(
        settings.navigator,
        allow_model=True,
        key="synthetic-test-provider-only",
        review_text=approve_fixture,
        workspace_daily_micros=100000,
        platform_daily_micros=100000,
    )
    responses = [
        json.dumps(dict(call=call, finish=i == len(calls)))
        for i, call in enumerate(calls, 1)
    ]

    def complete_turn(turn: StructuredTurn) -> str:
        if turn.purpose == "answer":
            return synthetic_prose(
                turn.document["source"],
                turn.ask.language == "zh-CN",
                "placement" in turn.schema["required"],
                turn.observations[-1].code.value,
            )
        return responses.pop(0)

    with (
        patch.object(state, "settings", replace(settings, navigator=config)),
        patch.object(
            gateway, "post", side_effect=AssertionError("Unexpected network call")
        ),
        patch.object(chat, "roll", return_value=None),
        patch.object(StructuredTurn, "complete", complete_turn),
    ):
        yield
        assert not responses
