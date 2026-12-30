"""Loopback only. Exercise the real SSE decoder, HTTP handler and cost ledger."""

import json
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from navigator_stream_fixture import install_stream
from sqlalchemy import select
from test_evaluations import TEST_DATABASE_URL, _setup_asr_eval_fixture
from test_evaluations import clean_eval_db as clean_eval_db
from test_navigator import login
from test_navigator_gateway import enabled

from apps.api.core.settings import AppSettings
from apps.api.db.models.navigator import ModelCallRow
from apps.api.db.session import get_session_factory
from apps.api.main import create_app
from apps.api.services.navigator.gateway import Payload, Unavailable
from apps.api.services.navigator.gemini_stream import packets, preview
from apps.api.services.navigator.protocol import ModelRoute


def test_partial_json_never_forwards_private_fields() -> None:
    schema: Payload = {
        "properties": {
            "source": {"enum": ["datasets.create"]},
            "markdown": {},
            "steps": {"minItems": 2},
        }
    }
    prefix = '{"source":"datasets.create","steps":[0,1],"markdown":"'
    assert (
        preview(prefix + "先打开 **数据集**", schema, "answer", True)
        == "先打开 **数据集**"
    )
    assert not preview(prefix + "先打开", schema, "summary", True)
    assert not preview(prefix + "先打开", schema, "plan", True)
    assert not preview(prefix + "查看 https://example.org", schema, "answer", True)
    assert not preview(
        prefix.replace("[0,1]", "[1,0]") + "示例", schema, "answer", True
    )
    assert not preview(
        prefix.replace("datasets", "projects") + "示例", schema, "answer", True
    )
    assert not preview(prefix + "示例", schema, "answer", False)
    assert not preview(
        prefix + "数据",
        {"properties": {"placement": {}, **schema["properties"]}},
        "answer",
        True,
    )
    assert not preview(
        '{"call":{"tool":"search_memory","direct_answer":"内部内容"',
        {"properties": {"call": {"anyOf": [{"required": ["direct_answer"]}]}}},
        "plan",
        True,
    )
    with pytest.raises(Unavailable):
        list(packets(["data: {}"]))
    assert len(list(packets([":event", "data: {", 'data: "candidates":[]}', ""]))) == 1


@pytest.mark.parametrize("mode", ["complete", "blocked", "source", "truncated"])
def test_streamed_guide_with_retry(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    methods: list[str] = []
    body_text = (
        "打开 **模型评估**，选择冻结测试集并核对模型和执行器版本。请在预览中确认所选的数据、模型、工作区和参数是否正确。"
        * 4
    )

    def provider(
        route: ModelRoute, method: str, key: str, body: Payload, timeout: float
    ) -> Payload:
        methods.append(method)
        if method == "countTokens":
            return {"totalTokens": 310}
        assert method == "streamGenerateContent"
        schema = body["generationConfig"]["responseJsonSchema"]
        plan = "call" in schema["properties"]
        source = "evaluations.create"
        if plan:
            data = dict(
                call=dict(tool="get_feature_guide", feature_id=source), finish=True
            )
        else:
            assert schema["required"] == ["source", "steps", "markdown"]
            count = schema["properties"]["steps"]["minItems"]
            data = dict(
                source="forbidden" if mode == "source" else source,
                steps=list(range(count)),
                markdown=body_text,
            )
        return {
            "modelVersion": route.model,
            "usageMetadata": {"promptTokenCount": 310, "totalTokenCount": 360},
            "candidates": [
                {
                    "content": {"parts": [{"text": json.dumps(data)}]},
                    "finishReason": "STOP"
                    if plan
                    else {"blocked": "SAFETY", "truncated": None}.get(mode, "STOP"),
                }
            ],
        }

    cfg = enabled()
    install_stream(monkeypatch, cfg, provider)
    with TestClient(
        create_app(replace(AppSettings.from_env(), navigator=cfg))
    ) as client:
        env = _setup_asr_eval_fixture(client)
        headers = login(client)
        threads = f"/api/workspaces/{env['ws_id']}/navigator/conversations"
        path = (
            threads
            + "/"
            + client.post(threads, headers=headers).json()["id"]
            + "/messages"
        )
        ask = dict(
            request_id=str(uuid4()),
            version=1,
            text="如何发起评估？",
            language="en",
            allow_model=True,
        )
        headers["Accept"] = "text/event-stream"
        reply = client.post(path, headers=headers, json=ask)
        assert reply.status_code == 200 and reply.headers["content-type"].startswith(
            "text/event-stream"
        )
        assert reply.headers["X-Accel-Buffering"] == "no"
        assert "never display" not in reply.text and "forbidden" not in reply.text
        events = [
            json.loads(line[6:])
            for line in reply.text.splitlines()
            if line.startswith("data: ")
        ]
        assert events[0]["stage"] == "registered" and events[-1]["type"] == "result"
        assert all(item["type"] in ("stage", "delta") for item in events[:-1])
        deltas = "".join(e["text"] for e in events if e["type"] == "delta")
        run = events[-1]["run"]
        assert run["request_id"] == ask["request_id"]
        if mode == "complete":
            assert deltas and body_text.startswith(deltas) and deltas != body_text
            assert run["answer"]["text"] == body_text and not run["fallback"]
        else:
            if mode == "source":
                assert not deltas
            assert run["fallback"] and body_text[:8] not in run["answer"]["text"]
        retry = client.post(path, headers=headers, json=ask)
        assert (
            "event: delta" not in retry.text and retry.text.count("event: result") == 1
        )
        assert (
            client.post(
                path, headers=headers, json=dict(ask, text="其他问题")
            ).status_code
            == 409
        )
        history = client.get(path).json()
        assert len(history) == 2 and history[-1]["text"] == run["answer"]["text"]
        assert methods == ["countTokens", "streamGenerateContent"] * 2
        with get_session_factory(TEST_DATABASE_URL)() as db:
            ledger = list(db.scalars(select(ModelCallRow)))
            assert len(ledger) == 2
            assert all(row.interface == "streamGenerateContent" for row in ledger)
            if mode == "truncated":
                assert sum(row.actual_micros is None for row in ledger) == 1
            else:
                assert all(
                    row.input_tokens == 310 and row.output_tokens == 50
                    for row in ledger
                )
