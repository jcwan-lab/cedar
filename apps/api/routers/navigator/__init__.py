from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.navigator import Destination
from apps.api.schemas.navigator import (
    ActionView,
    Ask,
    Capabilities,
    ChangeMemory,
    ClearMemories,
    Confirmation,
    ConfirmMemory,
    Conversation,
    Feature,
    Language,
    Memory,
    Message,
    Operation,
    Options,
    Rate,
    Rename,
    Run,
)
from apps.api.services.access import AuthenticatedContext
from apps.api.services.navigator import actions, chat, memory
from apps.api.services.navigator.scope import Scope, authorize

router = APIRouter(prefix="/workspaces/{workspace_id}/navigator", tags=["navigator"])


def get_scope(
    request: Request,
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Scope:
    return authorize(db, workspace_id, auth, request.app.state.settings.navigator)


Context = Annotated[Scope, Depends(get_scope)]
Limit = Annotated[int, Query(ge=1, le=100)]
Thread = "/conversations/{cid}"
RequestPath = Thread + "/requests/{request_id}"


@router.get("/capabilities")
def capabilities(
    scope: Context, language: Language = "zh-CN", page: Destination | None = None
) -> Capabilities:
    return chat.capabilities(scope, language, page)


@router.get("/features")
def search(
    scope: Context,
    q: Annotated[str, Query(max_length=256)] = "",
    language: Language = "zh-CN",
    page: Destination | None = None,
) -> list[Feature]:
    return chat.features(scope, language, page, q)


@router.get("/conversations")
def recent(
    scope: Context, limit: Limit = 30, offset: Annotated[int, Query(ge=0)] = 0
) -> list[Conversation]:
    return chat.recent(scope, limit, offset)


@router.post("/conversations")
def create(scope: Context) -> Conversation:
    return chat.create(scope)


@router.get(Thread)
def restore(scope: Context, cid: UUID) -> Conversation:
    return chat.describe(scope, chat.owned(scope, cid))


@router.patch(Thread)
def rename(scope: Context, cid: UUID, data: Rename) -> Conversation:
    return chat.rename(scope, cid, data)


@router.delete(Thread, status_code=204)
def delete(scope: Context, cid: UUID) -> None:
    chat.delete(scope, cid)


@router.get(Thread + "/messages")
def messages(
    scope: Context,
    cid: UUID,
    limit: Limit = 50,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> list[Message]:
    return chat.history(scope, cid, before, limit)


@router.post(Thread + "/messages")
def submit(scope: Context, cid: UUID, data: Ask) -> Run:
    return chat.submit(scope, cid, data)


@router.get(RequestPath)
def status(scope: Context, cid: UUID, request_id: UUID) -> Run:
    return chat.status(scope, cid, request_id)


@router.post(RequestPath + "/cancel")
def cancel(scope: Context, cid: UUID, request_id: UUID) -> Run:
    return chat.status(scope, cid, request_id, cancel=True)


@router.put(RequestPath + "/feedback")
def feedback(scope: Context, cid: UUID, request_id: UUID, data: Rate) -> Run:
    return chat.status(scope, cid, request_id, rating=data)


@router.get("/memories")
def memories(scope: Context) -> list[Memory]:
    return memory.memories(scope)


@router.post("/memories")
def save(scope: Context, data: ConfirmMemory) -> Memory:
    return memory.create_memory(scope, data)


@router.post("/memories/clear", status_code=204)
def clear(scope: Context, data: ClearMemories) -> None:
    memory.clear(scope, data)


@router.patch("/memories/{memory_id}")
def update(scope: Context, memory_id: UUID, data: ChangeMemory) -> Memory:
    return memory.update_memory(scope, memory_id, data)


@router.delete("/memories/{memory_id}", status_code=204)
def remove(
    scope: Context, memory_id: UUID, version: Annotated[int, Query(ge=1)]
) -> None:
    memory.delete_memory(scope, memory_id, version)


ActionPath = Thread + "/actions/{aid}"


@router.get("/options")
def options(
    scope: Context,
    tool: Operation,
    offset: Annotated[int, Query(ge=0)] = 0,
    dataset: UUID | None = None,
) -> Options:
    return actions.options(scope, tool, offset, dataset)


@router.get(ActionPath)
def action_status(scope: Context, cid: UUID, aid: UUID) -> ActionView:
    return actions.review(scope, cid, aid)


@router.post(ActionPath + "/cancel")
def cancel_action(scope: Context, cid: UUID, aid: UUID) -> ActionView:
    return actions.review(scope, cid, aid, cancel=True)


@router.post(ActionPath + "/confirm")
def confirm_action(
    scope: Context, cid: UUID, aid: UUID, data: Confirmation
) -> ActionView:
    return actions.review(scope, cid, aid, data)
