from apps.api.schemas.agent_tools import TraceVersionInput, VersionTrace
from apps.api.services.agent_tools.discovery import trace_version
from apps.mcp.registry import read_tool

DATASET_TOOLS = (
    read_tool(
        "trace_version",
        "Trace a frozen dataset version by version_id. Returns its parent and up to ten authorized "
        "source and revision references. Does not read the current draft.",
        TraceVersionInput, VersionTrace, trace_version,
    ),
)
