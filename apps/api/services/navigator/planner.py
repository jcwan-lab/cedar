"""Capability decisions are independent of the language used for rendering."""

from typing import Literal

from apps.api.enums.navigator import Destination
from apps.api.schemas.navigator import Ask, Evidence, Operation
from apps.api.schemas.navigator_tools import Decision, ToolData, ToolResult
from apps.api.services.navigator.catalog import (
    documents,
    get_feature_guide,
    normalize,
)
from apps.api.services.navigator.registry import WRITES
from apps.api.services.navigator.scope import Scope
from apps.api.services.navigator.tools import Result

FEATURES: dict[str, Operation] = {
    "projects.create": "create_project",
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
    "runners.create",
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
            tool=result.tool, count=count, refs=[f"item_{i+1}" for i in range(count)]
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
    if operation and scope.settings.writes_enabled:
        data.tool = operation
        data.confirmation_required = True
        data.navigator_supported = True
        data.missing_parameters = {
            "create_project": ["name"],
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


def present(
    scope: Scope, ask: Ask, decision: ToolResult, *, tool: str = "search_capabilities"
) -> Result:
    value = decision.data
    ev = Evidence(decision=decision.code.value)
    if value.feature_id:
        guide = get_feature_guide(scope.allowed, ask.language, value.feature_id)
        if guide:
            ev.features = [guide]
            ev.requires = [guide.destination]
            if decision.code == Decision.MISSING:
                ev.operation = FEATURES.get(guide.id)
    return Result(MESSAGES[decision.code][int(ask.language == "zh-CN")], ev, tool)


WEB_ACTIONS = {
    "evaluations.home": (
        "重跑评估",
        "重新评估",
        "取消评估",
        "rerun evaluation",
        "cancel evaluation",
    ),
    "evaluations.pipeline": (
        "重试节点",
        "重试失败节点",
        "retry node",
        "retry failed node",
    ),
    "evaluations.report": ("下载报告", "导出报告", "download report", "export report"),
    "projects.batch": ("创建批次", "新建批次", "create batch", "create a batch"),
    "datasets.draft": ("修改草稿", "编辑草稿", "edit draft"),
    "datasets.freeze": (
        "冻结数据集",
        "发布数据集",
        "freeze dataset",
        "freeze the dataset",
    ),
    "tasks.claim": ("领取任务", "claim a task", "claim task"),
    "acl.members": ("添加成员", "移除成员", "add member", "remove member"),
}


def direct_command(text: str) -> str | None:
    """Offline fallback accepts complete catalog commands, never infers a verb from a substring."""
    value = text.strip(" ，,。!！").removeprefix("先").removeprefix("帮我")
    if "?" in value or "？" in value or value.startswith("how "):
        return None
    query = normalize(value)
    return next(
        (doc.feature.id for doc in documents("en") if query in doc.aliases), None
    )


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
        "请核对操作内容，确认后才会创建。"
        if ask.language == "zh-CN"
        else "Review the details before confirming creation.",
        Evidence(operation=operation, decision="READY", requires=[WRITES[operation]]),
        operation,
    )


def local_route(scope: Scope, ask: Ask) -> Result | None:
    query = ask.text.casefold()
    if not ask.ignore_memory:
        forget = any(word in query for word in ("忘记", "忘掉", "forget"))
        remember = any(
            word in query
            for word in ("请记住", "以后", "我习惯", "remember", "i prefer", "usually")
        )
        if forget or remember:
            name: Literal["propose_memory", "forget_memory"] = (
                "forget_memory" if forget else "propose_memory"
            )
            text = (
                (
                    "请选择要移除的偏好。"
                    if forget
                    else "请核对这条长期偏好，只有确认后才会保存。"
                )
                if ask.language == "zh-CN"
                else (
                    "Select a preference to forget."
                    if forget
                    else "Review this preference before saving it."
                )
            )
            return Result(text, Evidence(memory_action=name), name)
    # A requested side effect may only be offered if the product actually exposes it.
    for feature, aliases in WEB_ACTIONS.items():
        if query.removeprefix("帮我").strip(" 。!") in aliases:
            value = search_capabilities(scope, feature)
            if value.data.permission_granted:
                value.data.navigator_supported = False
                value = envelope(Decision.WEB_ONLY, value.data)
            return present(scope, ask, value)
    if any(word in query for word in ("删除", "delete ", "remove all", "清空所有")):
        return present(scope, ask, search_capabilities(scope, "unknown"))
    if any(word in query for word in ("发邮件", "send email", "send an email")):
        return present(scope, ask, search_capabilities(scope, "external.email"))
    # These are offline catalog shortcuts. The online planner receives the question, not a label.
    chunks = [query]
    for separator in ("然后", "并创建", "再创建", "接着", "再发起", " and ", " then "):
        chunks = [
            part
            for chunk in chunks
            for part in chunk.replace(
                separator,
                "|"
                + (
                    separator[1:] if separator in ("并创建", "再创建", "再发起") else ""
                ),
            ).split("|")
        ]
    order = [direct_command(chunk) for chunk in chunks]
    if not order or not order[0]:
        return None
    first = order[0]
    if len(order) == 1 and (first in FEATURES or first in MANUAL):
        return present(scope, ask, search_capabilities(scope, first))
    if (
        scope.settings.writes_enabled
        and 1 < len(order) <= 3
        and len(set(order)) == len(order)
        and all(item and item in FEATURES for item in order)
    ):
        res = present(scope, ask, search_capabilities(scope, first))
        if res.evidence.operation:
            res.evidence.remaining = [FEATURES[item] for item in order[1:] if item]
        return res
    return None
