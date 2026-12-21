from apps.api.schemas.agent_tools import ListWorkflowTasksInput, ListWorkflowTasksResult
from apps.api.services.agent_tools.list_workflow_tasks import list_workflow_tasks
from apps.mcp.registry import read_tool

LIST_WORKFLOW_TASKS = read_tool(
    "list_workflow_tasks",
    "Find accessible workflow tasks by current status, creation time and runner or model name. "
    "Only type=evaluation is supported. Use task_id and latest_attempt_id as attempt_id "
    "for inspect_attempt or summarize_report. Continue with next_offset when present.",
    ListWorkflowTasksInput, ListWorkflowTasksResult, list_workflow_tasks,
)

WORKFLOW_TOOLS = (LIST_WORKFLOW_TASKS,)
