import asyncio
import sys
from datetime import UTC, datetime
from uuid import UUID

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from apps.api.enums.evaluation import EvaluationErrorCode, EvaluationRunStatus
from apps.api.enums.runner import WorkflowTaskType
from apps.api.schemas.agent_tools import InspectAttemptInput, InspectAttemptResult
from apps.api.schemas.evaluation import EvaluationAlertResponse, EvaluationAttemptResponse
from apps.api.services.agent_tools.inspect_attempt import MISSING_PREDICTION, diagnose
from apps.mcp.registry import Arguments, ToolInputError, ToolRegistry
from apps.mcp.tools import ADMIN_TOOLS, ENABLED_TOOLS, READ_ONLY_TOOLS, WRITE_TOOLS
from apps.mcp.tools.evaluations import EVALUATION_TOOLS, INSPECT
from apps.mcp.tools.workflows import LIST_WORKFLOW_TASKS, WORKFLOW_TOOLS


def test_registry_only_dispatches_discovered_tools() -> None:
    assert INSPECT in EVALUATION_TOOLS
    assert ENABLED_TOOLS == (INSPECT,)
    assert INSPECT in READ_ONLY_TOOLS
    assert WRITE_TOOLS == ADMIN_TOOLS == ()
    assert {tool.definition.name for tool in READ_ONLY_TOOLS} == {
        "inspect_attempt", "list_workspaces", "list_workflow_tasks",
        "summarize_report", "trace_version", "compare_runs",
    }
    registry = ToolRegistry(*ENABLED_TOOLS)
    assert registry.definitions() == [tool.definition for tool in ENABLED_TOOLS]
    for tool in ENABLED_TOOLS:
        assert registry.lookup(tool.definition.name) is tool
    with pytest.raises(ValueError, match="Unknown tool"):
        registry.lookup("rerun")
    with pytest.raises(ValueError, match="Unknown tool"):
        registry.lookup("list_workflow_tasks")
    with pytest.raises(ValueError, match="Duplicate tool name"):
        ToolRegistry(*ENABLED_TOOLS, INSPECT)


def test_diagnose_only_reports_explicit_evidence() -> None:
    attempt = EvaluationAttemptResponse(
        id=UUID(int=3), run_id=UUID(int=2), attempt_number=1,
        status=EvaluationRunStatus.FAILED, argo_phase="Succeeded",
        argo_namespace="test", argo_workflow_name="test", argo_workflow_uid=None,
        outputs_manifest_digest=None, error_code=EvaluationErrorCode.OUTPUTS_INVALID,
        error_message="private", created_at=datetime.now(UTC), started_at=None, finished_at=None,
    )
    assert diagnose(attempt).insufficient_evidence
    assert diagnose(attempt).missing_sample_keys == []

    attempt.alerts = [
        EvaluationAlertResponse(code=MISSING_PREDICTION, sample_key=f"utt-{n}", message="private")
        for n in range(1000)
    ]
    attempt.alerts.append(attempt.alerts[0])
    before = attempt.model_copy(deep=True)
    result = diagnose(attempt)
    assert result.type == WorkflowTaskType.EVALUATION
    for invalid in (WorkflowTaskType.GENERAL, "unknown", None):
        with pytest.raises(ValidationError):
            InspectAttemptResult.model_validate({**result.model_dump(), "type": invalid})
    assert result.alert_count == 1001
    assert result.missing_prediction_count == 1000
    assert result.missing_sample_keys == [f"utt-{n}" for n in range(10)]
    assert "private" not in result.model_dump_json()
    assert attempt == before


@pytest.mark.parametrize("field", ["workspace_id", "run_id", "attempt_id"])
def test_tool_rejects_malformed_ids(field: str) -> None:
    ids = {"workspace_id": str(UUID(int=1)), "run_id": str(UUID(int=2)), field: "invalid"}
    with pytest.raises(ValidationError) as error:
        InspectAttemptInput.model_validate(ids)
    assert error.value.errors()[0]["loc"] == (field,)


def test_stdio_discovery_and_denied_calls() -> None:
    asyncio.run(asyncio.wait_for(exercise_client(), timeout=30))


async def exercise_client() -> None:
    command = StdioServerParameters(
        command=sys.executable, args=["-m", "apps.mcp"], env={"CEDAR_MCP_SESSION_TOKEN": ""}
    )
    async with stdio_client(command) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            listing = await client.list_tools()
            assert listing.tools == [entry.definition for entry in ENABLED_TOOLS]
            assert [tool.name for tool in listing.tools] == ["inspect_attempt"]
            tool = listing.tools[0]
            assert tool.inputSchema["additionalProperties"] is False
            assert tool.annotations and tool.annotations.readOnlyHint
            assert tool.outputSchema

            ids = {"workspace_id": str(UUID(int=1)), "run_id": str(UUID(int=2))}
            for invalid in ({}, ids | {"user_id": "private"}, ids | {"type": "general"}, ids | {"attempt_id": "bad"}):
                error = await client.call_tool(tool.name, invalid)
                assert error.isError and "private" not in str(error.content)
                assert "Expected workspace_id" in str(error.content)
            assert (await client.call_tool("rerun", ids)).isError
            denied = await client.call_tool(tool.name, ids)
            assert denied.isError and "Authentication required" in str(denied.content)
            assert denied.structuredContent is None


def test_workflow_group_is_ready_but_not_exposed() -> None:
    assert LIST_WORKFLOW_TASKS not in ENABLED_TOOLS
    tool = ToolRegistry(*WORKFLOW_TOOLS).lookup("list_workflow_tasks")
    assert tool.definition.annotations and tool.definition.annotations.readOnlyHint
    assert set(tool.definition.inputSchema["required"]) == {"workspace_id", "type"}
    with pytest.raises(ToolInputError):
        tool.invoke({"workspace_id": str(UUID(int=1))}, lambda _: pytest.fail("unexpected authentication"))


@pytest.mark.parametrize("invalid", [
    {"type": "general"}, {"type": None}, {"type": "bogus"}, {"status": "bogus"},
    {"user_id": str(UUID(int=2))}, {"offset": -1}, {"limit": 101}, {"limit": True},
    {"query": "   "}, {"created_from": "2026-01-01T00:00:00"},
    {"created_from": "2026-01-01T00:00:00Z", "created_before": "2026-01-01T00:00:00Z"},
])
def test_invalid_task_filters_rejected_before_authentication(invalid: Arguments) -> None:
    args = {"workspace_id": str(UUID(int=1)), "type": "evaluation", **invalid}
    with pytest.raises(ToolInputError):
        LIST_WORKFLOW_TASKS.invoke(args, lambda _: pytest.fail("unexpected authentication"))


def test_catalog_rejects_impersonation_and_conflicting_task_ids() -> None:
    catalog = ToolRegistry(*READ_ONLY_TOOLS)
    for tool in READ_ONLY_TOOLS:
        assert tool.definition.annotations and tool.definition.annotations.readOnlyHint
        assert tool.definition.inputSchema["additionalProperties"] is False
        assert tool.definition.outputSchema
        with pytest.raises(ToolInputError):
            tool.invoke({"user_id": str(UUID(int=1))}, lambda _: pytest.fail("unexpected authentication"))
    task = str(UUID(int=2))
    ws = str(UUID(int=1))
    for name in ("inspect_attempt", "summarize_report"):
        with pytest.raises(ToolInputError):
            catalog.lookup(name).invoke(
                {"workspace_id": ws, "task_id": task, "run_id": task}, lambda _: pytest.fail("ambiguous input"),
            )
    with pytest.raises(ToolInputError):
        catalog.lookup("compare_runs").invoke(
            {"workspace_id": ws, "baseline_task_id": task, "candidate_task_id": task},
            lambda _: pytest.fail("same task"),
        )
