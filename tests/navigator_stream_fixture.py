"""Local Gemini transport fixture. No generation request can reach a network."""

import json
from collections.abc import Iterator
from time import sleep

import httpx2
import pytest
from navigator_script import Provider

from apps.api.core.settings import NavigatorSettings
from apps.api.services.navigator import gateway, gemini_stream
from apps.api.services.navigator.accounting import route_for


class Chunks(httpx2.SyncByteStream):
    def __init__(self, data: gateway.Payload, delay: float) -> None:
        self.data = data
        self.delay = delay

    def __iter__(self) -> Iterator[bytes]:
        model = self.data["modelVersion"]
        choice = self.data["candidates"][0]
        raw = choice["content"]["parts"][0]["text"]
        raw = json.dumps(json.loads(raw), ensure_ascii=False)
        mark = "**你好！**"
        cut = raw.index(mark) + len(mark) if mark in raw else len(raw) // 2
        for final, text in ((False, raw[:cut]), (True, raw[cut:])):
            if final and mark in raw:
                sleep(self.delay)
            packet = dict(
                modelVersion=model,
                candidates=[dict(content=dict(parts=[dict(text=text)]))],
            )
            if final:
                packet["candidates"][0]["finishReason"] = choice.get(
                    "finishReason", "STOP"
                )
                packet["usageMetadata"] = self.data["usageMetadata"]
            else:
                packet["candidates"][0]["content"]["parts"].insert(
                    0, dict(thought=True, text="never display")
                )
            data = (
                "data: " + json.dumps(packet, ensure_ascii=False) + "\r\n\r\n"
            ).encode()
            yield from (data[i : i + 7] for i in range(0, len(data), 7))


def install_stream(
    monkeypatch: pytest.MonkeyPatch,
    settings: NavigatorSettings,
    provider: Provider,
    *,
    delay: float = 0,
) -> None:
    route = route_for(settings)

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.method == "POST"
        assert request.url.path.endswith(f"/{settings.model}:streamGenerateContent")
        assert request.url.params["alt"] == "sse"
        assert request.headers["accept"] == "text/event-stream"
        data = provider(
            route,
            "streamGenerateContent",
            request.headers["x-goog-api-key"],
            json.loads(request.content),
            5,
        )
        return httpx2.Response(
            200,
            stream=Chunks(data, delay),
            headers={"Content-Type": "text/event-stream; charset=utf-8"},
        )

    def client(
        *, timeout: float, trust_env: bool, follow_redirects: bool
    ) -> httpx2.Client:
        assert not trust_env and not follow_redirects
        return httpx2.Client(
            transport=httpx2.MockTransport(handle), timeout=timeout, trust_env=False
        )

    monkeypatch.setattr(gateway, "post", provider)
    monkeypatch.setattr(gemini_stream, "StreamClient", client)
