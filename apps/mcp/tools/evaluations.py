from apps.api.schemas.agent_tools import (
    CompareRunsInput, InspectAttemptInput, InspectAttemptResult, ReportSummary, RunComparison,
)
from apps.api.services.agent_tools.inspect_attempt import inspect_attempt
from apps.api.services.agent_tools.reports import compare_runs, summarize_report
from apps.mcp.registry import read_tool

INSPECT = read_tool(
    "inspect_attempt",
    "Inspect a CEDAR evaluation task for missing predictions. Omit attempt_id for the latest attempt.",
    InspectAttemptInput, InspectAttemptResult, inspect_attempt,
)

EVALUATION_TOOLS = (INSPECT,)
REPORT_TOOLS = (
    read_tool(
        "summarize_report",
        "Summarize an evaluation task's metrics and non-empty prediction coverage. "
        "Use attempt_id for a historical report. Null coverage is unavailable, not zero.",
        InspectAttemptInput, ReportSummary, summarize_report,
    ),
    read_tool(
        "compare_runs",
        "Compare the latest attempts of two distinct evaluation tasks. "
        "Only interpret metric changes when comparable is true.",
        CompareRunsInput, RunComparison, compare_runs,
    ),
)
