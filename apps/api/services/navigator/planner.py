"""Capability decisions are independent of the language used for rendering."""

from apps.api.enums.navigator import Destination
from apps.api.schemas.navigator import Ask, Evidence, Operation
from apps.api.schemas.navigator_tools import Decision, ToolData, ToolResult
from apps.api.services.navigator.catalog import (
    get_feature_guide,
)
from apps.api.services.navigator import web_forms
from apps.api.services.navigator.registry import WRITES, ISOLATED, FORMS
from apps.api.services.navigator.scope import Scope
from apps.api.services.navigator.tools import Result

FEATURES: dict[str, Operation] = {
    "projects.configure": "configure_batch_steps",
    "projects.step": "update_batch_step",
    "projects.samples": "import_batch_samples",
    "projects.preannotations": "import_preannotations",
    "projects.dialogues": "import_dialogue_package",
    "projects.assign": "assign_attempt",
    "projects.cancel": "cancel_work_item",
    "projects.export": "create_project_export",
    "projects.migrate": "migrate_project_data",
    "tasks.claim": "claim_task",
    "tasks.open": "open_reserved",
    "tasks.release": "release_claims",
    "tasks.save": "save_attempt_draft",
    "tasks.skip": "skip_attempt",
    "templates.create": "create_template",
    "templates.derive": "create_template_version",
    "templates.edit": "update_template_version",
    "datasets.folder": "create_folder",
    "datasets.rename": "update_folder",
    "datasets.move": "move_folder",
    "datasets.edit": "update_dataset",
    "datasets.derive": "derive_dataset_draft",
    "datasets.review": "review_dataset_draft",
    "datasets.save": "save_item_draft",
    "exports.create": "create_export",
    "runners.derive": "create_runner_version",
    "runners.update": "update_runner_version",
    "runners.version": "create_model_version",
    "templates.publish": "publish_template",
    "runners.publish": "publish_runner",
    "datasets.freeze": "freeze_dataset",
    "tasks.submit": "submit_annotation",
    "tasks.review": "submit_review",
    "evaluations.trigger": "trigger_evaluation",
    "evaluations.rerun": "rerun_evaluation",
    "evaluations.cancel": "cancel_evaluation",
    "evaluations.retry": "retry_node",
    "projects.create": "create_project",
    "projects.edit": "update_project",
    "projects.newbatch": "create_batch",
    "runners.edit": "update_runner",
    "runners.create": "create_runner",
    "runners.model": "create_model",
    "datasets.create": "create_dataset",
    "evaluations.create": "create_evaluation_run",
}
MANUAL = {
    "tasks.claim",
    "templates.publish",
    "templates.create",
    "projects.batch",
    "datasets.freeze",
    "datasets.draft",
    "runners.publish",
    "exports.create",
    "exports.download",
    "acl.modules",
    "acl.members",
}


MESSAGES = {
    Decision.READY: ("The requested capability is available.", "该功能可用。"),
    Decision.MISSING: (
        "Complete the required fields to preview this action.",
        "请补充必要参数，再查看操作预览。",
    ),
    Decision.AMBIGUOUS: ("Choose one target first.", "请先选择一个目标。"),
    Decision.WEB_ONLY: (
        "This operation is available on the linked Web page only.",
        "对话暂未接入这项操作，请前往下方页面完成。",
    ),
    Decision.FORBIDDEN: ("Access is restricted.", "当前账号没有操作权限。"),
    Decision.UNKNOWN: (
        "I could not verify this capability. Specify a module or task.",
        "暂时无法确认这项能力，请补充模块或任务。",
    ),
    Decision.UNSUPPORTED: (
        "CEDAR does not support this operation.",
        "CEDAR 暂不支持此操作。",
    ),
    Decision.UNAVAILABLE: (
        "This tool is temporarily unavailable.",
        "工具暂时不可用，请稍后再试。",
    ),
    Decision.OUTCOME_UNKNOWN: (
        "Check the existing receipt before proceeding.",
        "提交结果待核对，请勿重复创建。",
    ),
}


def envelope(code: Decision, data: ToolData) -> ToolResult:
    return ToolResult(code=code, message=MESSAGES[code][0], data=data)


def projection(result: Result) -> ToolResult:
    """No raw display text, object ids, names, exceptions or localized labels cross this boundary."""
    ev = result.evidence
    count = len(ev.features) + len(ev.evaluations) + len(ev.resources)
    code = (
        Decision(ev.decision)
        if ev.decision
        else Decision.AMBIGUOUS
        if ev.pending
        else Decision.UNKNOWN
        if result.tool == "search_features" and not count
        else Decision.READY
    )
    return envelope(
        code,
        ToolData(
            tool=result.tool,
            counts=ev.counts,
            count=count,
            refs=[f"item_{i+1}" for i in range(count)],
        ),
    )


def search_capabilities(scope: Scope, feature_id: str) -> ToolResult:
    data = ToolData(tool="search_capabilities")
    if feature_id in ("external.purchase", "external.email"):
        data.product_supported = False
        return envelope(Decision.UNSUPPORTED, data)
    if not get_feature_guide(set(Destination), "en", feature_id):
        return envelope(Decision.UNKNOWN, data)
    if not get_feature_guide(scope.allowed, "en", feature_id):
        data.permission_granted = False
        return envelope(Decision.FORBIDDEN, data)
    data.feature_id = feature_id
    data.permission_granted = data.product_supported = True
    operation = FEATURES.get(feature_id)
    if (
        operation
        and operation in FORMS
        and scope.settings.isolated_actions
        and not web_forms.permitted(scope, operation)
    ):
        data.permission_granted = False
        return envelope(Decision.FORBIDDEN, data)
    if (
        operation
        and scope.settings.writes_enabled
        and (operation not in ISOLATED or scope.settings.isolated_actions)
    ):
        data.tool = operation
        data.confirmation_required = True
        data.navigator_supported = True
        data.missing_parameters = {
            **{name: ["target_id", "params"] for name in FORMS},
            "publish_template": ["target_id"],
            "publish_runner": ["target_id"],
            "freeze_dataset": ["target_id", "purpose"],
            "submit_annotation": ["target_id"],
            "submit_review": ["target_id", "decision"],
            "trigger_evaluation": ["target_id"],
            "rerun_evaluation": ["target_id"],
            "cancel_evaluation": ["target_id"],
            "retry_node": ["target_id", "node"],
            "create_project": ["name"],
            "create_runner": ["name"],
            "update_project": ["project_id", "name", "description"],
            "update_runner": ["runner_id", "name", "description"],
            "create_batch": ["project_id", "name", "template_version_id"],
            "create_model": ["name"],
            "create_dataset": ["name", "folder_id"],
            "create_evaluation_run": [
                "dataset_version_id",
                "model_version_id",
                "runner_version_id",
            ],
        }[operation]
        return envelope(Decision.MISSING, data)
    data.navigator_supported = not (operation or feature_id in MANUAL)
    return envelope(
        Decision.READY if data.navigator_supported else Decision.WEB_ONLY, data
    )


def capability_evidence(scope: Scope, ask: Ask, decision: ToolResult) -> Evidence:
    """Only the server can issue cards or bind a proposed operation."""
    value = decision.data
    ev = Evidence(
        decision=decision.code.value,
        page=ask.page if value.confirmation_required else None,
    )
    if value.feature_id:
        guide = get_feature_guide(scope.allowed, ask.language, value.feature_id)
        if guide:
            ev.features = [guide]
            ev.requires = [guide.destination]
            if decision.code == Decision.MISSING:
                ev.operation = FEATURES.get(guide.id)
    return ev


def present(
    scope: Scope, ask: Ask, decision: ToolResult, *, tool: str = "search_capabilities"
) -> Result:
    """Local presentation for explicit shortcuts only."""
    ev = capability_evidence(scope, ask, decision)
    return Result(MESSAGES[decision.code][int(ask.language == "zh-CN")], ev, tool)


def preview(scope: Scope, ask: Ask) -> Result:
    if ask.draft is None:
        raise ValueError("Expected a structured draft")
    operation = ask.draft.tool
    if (
        operation not in WRITES
        or not scope.settings.writes_enabled
        or WRITES[operation] not in scope.allowed
    ):
        from apps.api.services.navigator.scope import missing

        raise missing()
    return Result(
        "请核对操作内容，确认后才会执行。"
        if ask.language == "zh-CN"
        else "Review the details before confirming.",
        Evidence(operation=operation, decision="READY", requires=[WRITES[operation]]),
        operation,
    )
