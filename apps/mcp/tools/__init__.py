"""Default tools and explicit read-only selections for local OAuth."""

from apps.mcp.registry import RegisteredTool
from apps.mcp.tools.datasets import DATASET_TOOLS
from apps.mcp.tools.evaluations import EVALUATION_TOOLS, INSPECT, REPORT_TOOLS
from apps.mcp.tools.workflows import WORKFLOW_TOOLS
from apps.mcp.tools.workspaces import WORKSPACE_TOOLS

READ_ONLY_TOOLS: tuple[RegisteredTool, ...] = (
    *EVALUATION_TOOLS,
    *WORKSPACE_TOOLS,
    *WORKFLOW_TOOLS,
    *REPORT_TOOLS,
    *DATASET_TOOLS,
)
WRITE_TOOLS: tuple[RegisteredTool, ...] = ()
ADMIN_TOOLS: tuple[RegisteredTool, ...] = ()

# Adding a tool to a category must not expose it automatically.
ENABLED_TOOLS: tuple[RegisteredTool, ...] = (INSPECT,)


def oauth_tools(names: tuple[str, ...]) -> tuple[RegisteredTool, ...]:
    if not names:
        return tuple(tool for tool in ENABLED_TOOLS if tool in READ_ONLY_TOOLS)
    catalog = {tool.definition.name: tool for tool in READ_ONLY_TOOLS}
    if len(set(names)) != len(names) or not set(names).issubset(catalog):
        raise ValueError("CEDAR_MCP_OAUTH_TOOLS requires unique, known read-only tools")
    return tuple(catalog[name] for name in names)
