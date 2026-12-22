"""Discovery and dispatch use the same set of explicitly registered tools."""

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from mcp.types import Tool, ToolAnnotations
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from apps.api.db.serialization import CedarInputSchema, CedarSchema
from apps.mcp.dependencies import ResolveUser, tool_context

type Arguments = dict[str, Any]


class ToolInputError(ValueError):
    """A sanitized message that can safely be returned to a client."""


class ToolInvoker(Protocol):
    def __call__(
        self, arguments: Arguments, resolve_user: ResolveUser, sessions: sessionmaker[Session] | None = None
    ) -> CedarSchema: ...


@dataclass(frozen=True)
class RegisteredTool:
    definition: Tool
    invoke: ToolInvoker


class ToolRegistry:
    def __init__(self, *tools: RegisteredTool) -> None:
        self._tools = {tool.definition.name: tool for tool in tools}
        if len(self._tools) != len(tools):
            raise ValueError("Duplicate tool name")

    def definitions(self) -> list[Tool]:
        return [tool.definition for tool in self._tools.values()]

    def lookup(self, name: str) -> RegisteredTool:
        if name not in self._tools:
            raise ValueError("Unknown tool")
        return self._tools[name]


class ReadService[Request: CedarInputSchema, Result: CedarSchema](Protocol):
    def __call__(self, db: Session, *, user_id: UUID, request: Request) -> Result: ...


def read_tool[Request: CedarInputSchema, Result: CedarSchema](
    name: str, description: str, request_model: type[Request], result_model: type[Result],
    service: ReadService[Request, Result],
) -> RegisteredTool:
    def invoke(
        arguments: Arguments, resolve_user: ResolveUser, sessions: sessionmaker[Session] | None = None
    ) -> Result:
        try:
            request = request_model.model_validate(arguments)
        except ValidationError:
            fields = ", ".join(request_model.model_json_schema()["properties"])
            raise ToolInputError(f"Expected {fields} according to the tool schema") from None
        with tool_context(resolve_user, sessions) as context:
            return service(context.db, user_id=context.user_id, request=request)

    return RegisteredTool(
        definition=Tool(
            name=name, description=description,
            inputSchema=request_model.model_json_schema(),
            outputSchema=result_model.model_json_schema(),
            annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
        ),
        invoke=invoke,
    )
