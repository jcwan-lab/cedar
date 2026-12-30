"""Exercise the real chat and storage paths with scripted, local model replies."""

import json
from collections.abc import Iterator
from dataclasses import replace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_evaluations import _setup_asr_eval_fixture, clean_eval_db as clean_eval_db
from test_navigator import login

from apps.api.core.settings import clear_settings_cache
from apps.api.main import create_app
from apps.api.schemas.navigator import Memory, Message
from apps.api.services.navigator import gateway
from apps.api.services.navigator.structured import StructuredTurn


@pytest.fixture
def memory_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("CEDAR_NAVIGATOR_ENABLED", "true")
    clear_settings_cache()
    with TestClient(create_app()) as local:
        yield local
    clear_settings_cache()


def test_suggest_confirm_and_recall(
    memory_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = memory_client
    env = _setup_asr_eval_fixture(client)
    headers = login(client)
    base = f"/api/workspaces/{env['ws_id']}/navigator"
    state = client.app.state
    blocked = False

    def review(member: UUID, cid: UUID, source: str, text: str) -> str | None:
        return None if blocked and source == "history" else text

    config = replace(
        state.settings.navigator,
        allow_model=True,
        key="synthetic-only",
        review_text=review,
        workspace_daily_micros=100000,
        platform_daily_micros=100000,
    )
    monkeypatch.setattr(state, "settings", replace(state.settings, navigator=config))
    planned: dict[str, object] = {}
    requests: list[dict[str, object]] = []

    def complete(turn: StructuredTurn) -> str:
        body = turn.request()
        requests.append(json.loads(body["contents"][0]["parts"][0]["text"])["context"])
        if turn.purpose == "answer":
            return json.dumps(
                dict(source=turn.document["source"], markdown="请核对偏好。")
            )
        props = turn.schema["properties"]
        assert ("remember" in props) == (not turn.ask.ignore_memory)
        assert ("propose_memory" in str(props)) == (not turn.ask.ignore_memory)
        return json.dumps(planned)

    monkeypatch.setattr(StructuredTurn, "complete", complete)

    def ask(
        text: str,
        *,
        quote: str | None = None,
        tool: str = "propose_memory",
        topic: str = "workspace",
        recall: bool = False,
        ignore: bool = False,
    ) -> Message:
        threads = base + "/conversations"
        path = threads + "/" + client.post(threads, headers=headers).json()["id"]
        planned.clear()
        call = dict(tool=tool) if tool else dict(direct_answer="你好。")
        planned.update(call=call, finish=True)
        if quote:
            planned["remember"] = dict(quote=quote, topic=topic)
        if recall:
            planned["recall"] = [topic]
        requests.clear()
        with patch.object(
            gateway, "post", side_effect=AssertionError("Unexpected external request")
        ):
            result = client.post(
                path + "/messages",
                headers=headers,
                json=dict(
                    request_id=str(uuid4()),
                    version=1,
                    text=text,
                    language="en",
                    allow_model=True,
                    ignore_memory=ignore,
                    page={"page": "evaluations"},
                ),
            )
        assert result.is_success, result.text
        assert not result.json()["fallback"], result.text
        return Message.model_validate(result.json()["answer"])

    def decide(answer: Message, confirmed: bool) -> int:
        return client.post(
            f"{base}/memory-proposals/{answer.id}",
            headers=headers,
            json=dict(confirmed=confirmed),
        ).status_code

    def saved() -> list[Memory]:
        return [
            Memory.model_validate(item)
            for item in client.get(base + "/memories").json()
        ]

    assert client.get(base + "/capabilities").json()["memory_enabled"]
    note = "看报告时先列出 WER"
    first = ask(note, quote=note)
    assert (
        first.evidence.memory_proposal and first.evidence.memory_proposal.quote == note
    )
    assert not saved()
    url = f"{base}/memory-proposals/{first.id}"
    for payload in ({}, {"confirmed": "yes"}, {"confirmed": True, "value": "override"}):
        assert client.post(url, headers=headers, json=payload).status_code == 422
    assert decide(first, False) == 204 and decide(first, True) == 409
    assert not saved()
    answer = ask(note, quote=note)
    assert decide(answer, True) == 204 and decide(answer, True) == 409
    original = saved()[0]
    assert (
        original.source_id
        and original.value == note
        and original.category == "confirmed_quote"
    )
    other = "结果请分步骤讲解"
    combined = ask(other + "。你好", quote=other, tool="")
    assert combined.text == "你好。" and decide(combined, True) == 204
    assert len(saved()) == 2
    assert ask("你好", tool="").evidence.memory_ids == []
    assert requests[0]["preferences"] == []
    recalled = ask("请帮我了解这个页面", tool="get_page_context", recall=True)
    assert requests[0]["preferences"] == []
    assert requests[-1]["preferences"] == [
        {"note": m.value, "topic": "workspace"} for m in saved()
    ]
    assert set(recalled.evidence.memory_ids) == {m.id for m in saved()}
    blocked = True
    assert not ask("看看偏好", tool="search_memory").evidence.memory_ids
    assert requests[-1]["preferences"] == []
    blocked = False
    assert not ask("看看偏好", tool="", ignore=True).evidence.memory_ids
    for value, excerpt in [
        (note, note),
        ("这次用 CER", "这次用 CER"),
        ("你好", "无中生有"),
        ("密码内容", "密码内容"),
    ]:
        assert not ask(value, quote=excerpt).evidence.memory_proposal
    assert not ask(other, quote=other, topic="acl.members").evidence.memory_proposal
    candidate = ask("请简洁回答", quote="请简洁回答")
    path = base + "/memory-settings"
    assert client.put(path, headers=headers, json={"enabled": 0}).status_code == 422
    assert client.put(path, headers=headers, json={"enabled": False}).is_success
    assert not client.get(base + "/capabilities").json()["memory_enabled"]
    assert decide(candidate, True) == 409 and len(saved()) == 2
    assert not ask("你好", tool="").evidence.memory_ids
    assert requests[0]["preferences"] == []
    assert client.put(path, headers=headers, json={"enabled": True}).is_success
    assert len(saved()) == 2
    assert decide(candidate, False) == 204
    # The selected topic can differ from the user's current evaluation page.
    quote = "每次列出数据集时按创建日期排序"
    topic = "datasets.create"
    scoped = ask(quote, quote=quote, topic=topic)
    assert scoped.evidence.memory_proposal and decide(scoped, True) == 204
    cross = ask("如何创建数据集", tool="get_page_context", topic=topic, recall=True)
    assert cross.evidence.memory_ids == [saved()[0].id]
    assert requests[-1]["preferences"] == [{"note": quote, "topic": topic}]
    assert decide(cross, True) == 409
    explicit = ask(
        "我对数据集有什么偏好", tool="search_memory", topic=topic, recall=True
    )
    assert explicit.evidence.memory_ids == cross.evidence.memory_ids
    assert requests[-1]["preferences"] == [{"note": quote, "topic": topic}]
