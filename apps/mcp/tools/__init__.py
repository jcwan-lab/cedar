"""Keep the first ChatGPT acceptance session scoped to inspection."""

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
