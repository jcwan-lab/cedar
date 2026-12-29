from pathlib import Path
import re
import subprocess
import sys

import pytest

from apps.api.core.settings import clear_settings_cache, get_settings
from apps.api.enums.access import AccessErrorCode, ClientType, ModuleKey
from apps.api.enums.datasets import (
    DatasetErrorCode,
    DatasetPurpose,
    ExportFormat,
    ExportStatus,
    ProjectExportMode,
)
from apps.api.enums.evaluation import (
    EvaluationErrorCode,
    EvaluationRunStatus,
    MetricDirection,
    ModelSourceType,
    RunnerVersionStatus,
)
from apps.api.enums.oauth import ConsentDecision
from apps.api.enums.runner import WorkflowTaskType
from apps.api.enums.jobs import BackgroundJobStatus, JobErrorCode, JobEventLevel, OutboxStatus
from apps.api.enums.templates import (
    TemplateErrorCode,
    TemplateOwnership,
    TemplateRendererKey,
    TemplateVersionStatus,
)
from apps.api.enums.workflow import (
    ActivitySignalType,
    ClaimMode,
    DraftModule,
    ProjectRole,
    StepAttemptStatus,
    StepKind,
    WorkItemLifecycle,
    WorkflowErrorCode,
)
from apps.cli.build_bundle import build_cli_zipapp

ROOT = Path(__file__).resolve().parents[1]
WEB_ACCESS_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "access.ts"
WEB_TEMPLATE_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "templates.ts"
WEB_JOB_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "jobs.ts"
WEB_WORKFLOW_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "workflow.ts"
WEB_DATASET_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "datasets.ts"
WEB_EVALUATION_ENUMS = ROOT / "apps" / "web" / "src" / "core" / "enums" / "evaluation.ts"


def _extract_ts_object_values(source: str, const_name: str) -> set[str]:
    match = re.search(rf"export const {const_name}\s*=\s*\{{(.*?)\}}\s*as const;", source, re.S)
    assert match is not None, f"Could not find {const_name} in {WEB_ACCESS_ENUMS}"
    return set(re.findall(r':\s*"([^"]+)"', match.group(1)))


def _extract_ts_array_values(source: str, const_name: str) -> set[str]:
    match = re.search(rf"export const {const_name}\s*=\s*\[(.*?)\]\s*as const;", source, re.S)
    assert match is not None, f"Could not find {const_name} in {WEB_ACCESS_ENUMS}"
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def test_access_enums_stay_in_sync_between_api_and_web() -> None:
    oauth = WEB_ACCESS_ENUMS.with_name("oauth.ts").read_text(encoding="utf-8")
    assert _extract_ts_object_values(oauth, "CONSENT_DECISIONS") == {item.value for item in ConsentDecision}
    ts_source = WEB_ACCESS_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_array_values(ts_source, "MODULE_KEYS") == {m.value for m in ModuleKey}
    assert _extract_ts_object_values(ts_source, "CLIENT_TYPES") == {c.value for c in ClientType}
    assert _extract_ts_object_values(ts_source, "ACCESS_ERROR_CODES") == {e.value for e in AccessErrorCode}


def test_template_enums_stay_in_sync_between_api_and_web() -> None:
    ts_source = WEB_TEMPLATE_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_object_values(ts_source, "TEMPLATE_OWNERSHIPS") == {v.value for v in TemplateOwnership}
    assert _extract_ts_object_values(ts_source, "TEMPLATE_VERSION_STATUSES") == {v.value for v in TemplateVersionStatus}
    assert _extract_ts_object_values(ts_source, "TEMPLATE_RENDERER_KEYS") == {v.value for v in TemplateRendererKey}
    assert _extract_ts_object_values(ts_source, "TEMPLATE_ERROR_CODES") == {v.value for v in TemplateErrorCode}


def test_job_enums_stay_in_sync_between_api_and_web() -> None:
    ts_source = WEB_JOB_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_object_values(ts_source, "BACKGROUND_JOB_STATUSES") == {v.value for v in BackgroundJobStatus}
    assert _extract_ts_object_values(ts_source, "OUTBOX_STATUSES") == {v.value for v in OutboxStatus}
    assert _extract_ts_object_values(ts_source, "JOB_EVENT_LEVELS") == {v.value for v in JobEventLevel}
    assert _extract_ts_object_values(ts_source, "JOB_ERROR_CODES") == {v.value for v in JobErrorCode}


def test_workflow_enums_stay_in_sync_between_api_and_web() -> None:
    ts_source = WEB_WORKFLOW_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_object_values(ts_source, "PROJECT_ROLES") == {v.value for v in ProjectRole}
    assert _extract_ts_object_values(ts_source, "STEP_KINDS") == {v.value for v in StepKind}
    assert _extract_ts_object_values(ts_source, "CLAIM_MODES") == {v.value for v in ClaimMode}
    assert _extract_ts_object_values(ts_source, "WORK_ITEM_LIFECYCLES") == {v.value for v in WorkItemLifecycle}
    assert _extract_ts_object_values(ts_source, "STEP_ATTEMPT_STATUSES") == {v.value for v in StepAttemptStatus}
    assert _extract_ts_object_values(ts_source, "DRAFT_MODULES") == {v.value for v in DraftModule}
    assert _extract_ts_object_values(ts_source, "ACTIVITY_SIGNAL_TYPES") == {v.value for v in ActivitySignalType}
    assert _extract_ts_object_values(ts_source, "WORKFLOW_ERROR_CODES") == {v.value for v in WorkflowErrorCode}


def test_dataset_enums_stay_in_sync_between_api_and_web() -> None:
    ts_source = WEB_DATASET_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_object_values(ts_source, "DATASET_PURPOSES") == {v.value for v in DatasetPurpose}
    assert _extract_ts_object_values(ts_source, "EXPORT_FORMATS") == {v.value for v in ExportFormat}
    assert _extract_ts_object_values(ts_source, "EXPORT_STATUSES") == {v.value for v in ExportStatus}
    assert _extract_ts_object_values(ts_source, "PROJECT_EXPORT_MODES") == {v.value for v in ProjectExportMode}
    assert _extract_ts_object_values(ts_source, "DATASET_ERROR_CODES") == {v.value for v in DatasetErrorCode}


def test_workflow_task_types_stay_in_sync_between_api_and_web() -> None:
    source = (WEB_EVALUATION_ENUMS.parent / "runner.ts").read_text(encoding="utf-8")
    assert _extract_ts_object_values(source, "WORKFLOW_TASK_TYPES") == {item.value for item in WorkflowTaskType}


def test_evaluation_enums_stay_in_sync_between_api_and_web() -> None:
    ts_source = WEB_EVALUATION_ENUMS.read_text(encoding="utf-8")

    assert _extract_ts_object_values(ts_source, "RUNNER_VERSION_STATUSES") == {v.value for v in RunnerVersionStatus}
    assert _extract_ts_object_values(ts_source, "MODEL_SOURCE_TYPES") == {v.value for v in ModelSourceType}
    assert _extract_ts_object_values(ts_source, "EVALUATION_RUN_STATUSES") == {v.value for v in EvaluationRunStatus}
    assert _extract_ts_object_values(ts_source, "METRIC_DIRECTIONS") == {v.value for v in MetricDirection}
    assert _extract_ts_object_values(ts_source, "EVALUATION_ERROR_CODES") == {v.value for v in EvaluationErrorCode}


def test_modular_settings_reads_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEDAR_DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/custom")
    monkeypatch.setenv("CEDAR_WEB_SESSION_TTL_HOURS", "24")
    monkeypatch.setenv("CEDAR_CLI_SESSION_TTL_DAYS", "14")
    monkeypatch.setenv("CEDAR_LOGIN_RATE_LIMIT_ATTEMPTS", "9")
    monkeypatch.setenv("CEDAR_S3_ENDPOINT_URL", "http://127.0.0.1:9000")
    monkeypatch.setenv("CEDAR_S3_BUCKET", "cedar-dev")
    monkeypatch.setenv("CEDAR_S3_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("CEDAR_S3_SECRET_ACCESS_KEY", "sk")
    clear_settings_cache()

    try:
        settings = get_settings()
        assert settings.database.url == "postgresql+psycopg://u:p@localhost:5432/custom"
        assert settings.auth.web_session_ttl_hours == 24
        assert settings.auth.cli_session_ttl_days == 14
        assert settings.auth.login_rate_limit_attempts == 9
        assert settings.storage.is_configured is True
        assert settings.storage.bucket == "cedar-dev"
    finally:
        clear_settings_cache()


def test_cli_zipapp_runs_standalone_outside_repo(tmp_path: Path) -> None:
    bundle = build_cli_zipapp(tmp_path / "cedar-cli.pyz")
    assert bundle.exists()

    proc = subprocess.run(
        [sys.executable, str(bundle), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    for cmd in ("health", "login", "whoami", "workspace", "logout", "template", "task", "dialogue", "dataset", "eval"):
        assert cmd in proc.stdout


def test_navigator_enums_stay_in_sync_between_api_and_web() -> None:
    from apps.api.enums.navigator import Destination, Feedback, Preference, RunState

    source = (WEB_ACCESS_ENUMS.parent / "navigator.ts").read_text()
    for name, enum_type in (
        ("NAV_DESTINATIONS", Destination), ("NAV_RUN_STATES", RunState),
        ("NAV_PREFERENCES", Preference), ("NAV_FEEDBACK", Feedback),
    ):
        assert _extract_ts_array_values(source, name) == {item.value for item in enum_type}
