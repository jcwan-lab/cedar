from apps.api.schemas.agent_tools import PageInput, WorkspaceList
from apps.api.services.agent_tools.discovery import list_workspaces
from apps.mcp.registry import read_tool

WORKSPACE_TOOLS = (
    read_tool(
        "list_workspaces",
        "Find workspaces and modules available to the authenticated user. Page using next_offset. "
        "If names match multiple workspaces, ask the user to choose by slug.",
        PageInput, WorkspaceList, list_workspaces,
    ),
)
