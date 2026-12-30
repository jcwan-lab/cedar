"""A single registered turn owns one bounded SSE channel and one database session."""

from collections.abc import AsyncIterator
from concurrent.futures import CancelledError
from dataclasses import replace
from uuid import UUID

import anyio
from sqlalchemy.orm import Session, sessionmaker

from apps.api.core.errors import CedarError
from apps.api.schemas.navigator import (
    Ask,
    ChatEvent,
    Run,
    StreamError,
    StreamResult,
    StreamStage,
)
from apps.api.services.navigator import chat
from apps.api.services.navigator.scope import Scope


def frame(event: ChatEvent) -> str:
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"


async def events(
    sessions: sessionmaker[Session],
    scope: Scope,
    cid: UUID,
    ask: Ask,
    existing: Run | None,
) -> AsyncIterator[str]:
    if existing is not None:
        yield frame(StreamResult(run=existing))
        return

    sender, receiver = anyio.create_memory_object_stream[ChatEvent](4)
    last_stage = ""
    cancellation = anyio.get_cancelled_exc_class()

    def emit(event: ChatEvent) -> None:
        nonlocal last_stage
        if isinstance(event, StreamStage):
            if last_stage == event.stage:
                return
            last_stage = event.stage
        try:
            if isinstance(event, StreamStage):
                # Stage reports can be emitted during a transaction. Never wait
                # for a slow browser while holding a conversation lock.
                anyio.from_thread.run_sync(sender.send_nowait, event)
            else:
                anyio.from_thread.run(sender.send, event)
        except anyio.WouldBlock:
            pass
        except (
            anyio.BrokenResourceError,
            anyio.ClosedResourceError,
            CancelledError,
            cancellation,
        ):
            # A disconnected client can restore this run by its original ID.
            # Explicit cancellation still uses the existing transactional endpoint.
            pass

    def produce() -> None:
        try:
            with sessions() as db:
                worker = replace(scope, db=db, emit=emit)
                run = chat.run_registered(worker, cid, ask)
            emit(StreamResult(run=run))
        except CedarError as exc:
            emit(StreamError(status=exc.status_code))
        except Exception:
            # Do not disclose provider errors or exception payloads over SSE.
            emit(StreamError(status=500))

    async def worker() -> None:
        async with sender:
            await anyio.to_thread.run_sync(produce)

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(worker)
        async with receiver:
            yield frame(StreamStage(stage="registered"))
            async for event in receiver:
                yield frame(event)
