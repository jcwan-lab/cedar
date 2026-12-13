"""Bilingual (en / zh-CN) system message catalog and localized static evaluation report renderer (L1-L3).

System UI chrome, statuses, alerts, and report headings are localized via stable translation keys.
User content (project/dataset/model/runner names, transcripts, annotations, notes) is always preserved verbatim.
"""

from typing import Any

SUPPORTED_LOCALES: tuple[str, ...] = ("en", "zh-CN")

SYSTEM_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "system.template.builtin_dialogue": "Built-in Dialogue Graph",
        "eval.status.queued": "Queued",
        "eval.status.submitted": "Submitted",
        "eval.status.running": "Running",
        "eval.status.collecting": "Collecting",
        "eval.status.succeeded": "Succeeded",
        "eval.status.failed": "Failed",
        "eval.status.cancelling": "Cancelling",
        "eval.status.cancelled": "Cancelled",
        "eval.alert.missing_prediction": "Missing prediction for sample {sample_key}.",
        "eval.alert.duplicate_prediction": "Duplicate prediction detected for sample {sample_key}.",
        "eval.alert.unexpected_sample": "Sample {sample_key} is outside the frozen test dataset version.",
        "eval.alert.schema_mismatch": "Outputs manifest schema mismatch: expected {expected}, got {actual}.",
        "eval.alert.artifact_digest_mismatch": "Artifact digest mismatch for {artifact}.",
        "eval.alert.outputs_missing": "Evaluation outputs could not be read: {error}.",
        "eval.alert.metrics_empty": "Evaluation metrics.json contains no metric entries.",
        "eval.alert.metric_malformed": "Evaluation metrics.json contains a malformed metric entry.",
        "eval.alert.metrics_unreadable": "Unable to parse metrics.json: {error}.",
        "eval.alert.prediction_malformed": "Invalid JSON in predictions.jsonl at line {line}: {error}.",
        "eval.alert.prediction_missing_key": "Missing sample_key in predictions.jsonl at line {line}.",
        "eval.alert.row_count_mismatch": "Manifest declared {expected} predictions but found {actual}.",
        "evaluations.access_revoked": "Test dataset folder access was revoked before Argo submission for version {dataset_version_id}.",
        "system.alert.unknown": "System diagnostic alert (code: {code}).",
        "report.title": "CEDAR Evaluation Report",
        "report.section.metadata": "Run Provenance",
        "report.section.metrics": "Summary Metrics",
        "report.section.alerts": "Alerts",
        "report.section.predictions": "Per-Sample Predictions",
        "report.field.locale": "Report Locale",
        "report.field.dataset": "Test Dataset Version",
        "report.field.manifest_digest": "Manifest Digest",
        "report.field.model": "Model Version",
        "report.field.runner": "Runner Version",
        "report.field.status": "Status",
        "report.field.metric_key": "Metric",
        "report.field.metric_value": "Value",
        "report.field.valid_samples": "Valid Samples",
        "report.field.calculator": "Calculator",
        "report.empty.alerts": "No alerts recorded.",
    },
    "zh-CN": {
        "system.template.builtin_dialogue": "内置多分支对话图模板",
        "eval.status.queued": "排队中",
        "eval.status.submitted": "已提交",
        "eval.status.running": "运行中",
        "eval.status.collecting": "产物归档中",
        "eval.status.succeeded": "已完成",
        "eval.status.failed": "已失败",
        "eval.status.cancelling": "取消中",
        "eval.status.cancelled": "已取消",
        "eval.alert.missing_prediction": "测试样本 {sample_key} 缺少预测结果。",
        "eval.alert.duplicate_prediction": "测试样本 {sample_key} 存在重复预测结果。",
        "eval.alert.unexpected_sample": "样本 {sample_key} 不属于当前冻结测试集版本。",
        "eval.alert.schema_mismatch": "输出清单 Schema 版本不匹配：期望 {expected}，实际 {actual}。",
        "eval.alert.artifact_digest_mismatch": "产物 {artifact} 摘要校验失败。",
        "eval.alert.outputs_missing": "无法读取评估产物：{error}。",
        "eval.alert.metrics_empty": "metrics.json 未包含任何指标条目。",
        "eval.alert.metric_malformed": "metrics.json 存在格式错误的指标条目。",
        "eval.alert.metrics_unreadable": "无法解析 metrics.json：{error}。",
        "eval.alert.prediction_malformed": "predictions.jsonl 第 {line} 行 JSON 无效：{error}。",
        "eval.alert.prediction_missing_key": "predictions.jsonl 第 {line} 行缺少 sample_key。",
        "eval.alert.row_count_mismatch": "清单声明 {expected} 条预测，实际找到 {actual} 条。",
        "evaluations.access_revoked": "提交 Argo 前测试集版本 {dataset_version_id} 所在目录权限已被撤回。",
        "system.alert.unknown": "系统诊断告警（错误码：{code}）。",
        "report.title": "CEDAR 模型评估报告",
        "report.section.metadata": "运行溯源信息",
        "report.section.metrics": "汇总指标",
        "report.section.alerts": "告警记录",
        "report.section.predictions": "逐条样本预测",
        "report.field.locale": "报告语言",
        "report.field.dataset": "测试集版本",
        "report.field.manifest_digest": "清单摘要",
        "report.field.model": "模型版本",
        "report.field.runner": "Runner 版本",
        "report.field.status": "运行状态",
        "report.field.metric_key": "指标名称",
        "report.field.metric_value": "数值",
        "report.field.valid_samples": "有效样本数",
        "report.field.calculator": "计算器版本",
        "report.empty.alerts": "无告警。",
    },
}


def normalize_locale(locale: str | None) -> str:
    if locale and locale in SYSTEM_MESSAGES:
        return locale
    return "en"


def translate_key(locale: str, key: str, params: dict[str, Any] | None = None) -> str:
    loc = normalize_locale(locale)
    catalog = SYSTEM_MESSAGES[loc]
    template = catalog.get(key)
    if template is None:
        return catalog["system.alert.unknown"].format(code=key)
    try:
        return template.format(**(params or {}))
    except KeyError:
        return template


def render_localized_alert(alert: dict[str, Any], locale: str) -> dict[str, Any]:
    """Render a stored structured alert into the requested locale while preserving raw code & params."""
    code = str(alert.get("code") or "unknown")
    params = dict(alert.get("params") or {})
    if alert.get("sample_key") and "sample_key" not in params:
        params["sample_key"] = alert["sample_key"]
    return {
        "code": code,
        "sample_key": alert.get("sample_key"),
        "params": params,
        "localized_message": translate_key(locale, code, params),
    }


def render_localized_static_report_markdown(
    *,
    locale: str,
    run_id: str,
    attempt_number: int,
    status: str,
    request_snapshot: dict[str, Any],
    metrics: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
) -> str:
    """Render a deterministic localized Markdown report preserving all user content & numeric values verbatim."""
    loc = normalize_locale(locale)
    t = lambda k, p=None: translate_key(loc, k, p)  # noqa: E731

    ds_name = str(request_snapshot.get("dataset_name") or "")
    ds_ver = request_snapshot.get("dataset_version_number", "")
    manifest_digest = str(request_snapshot.get("manifest_digest") or "")
    model_name = str(request_snapshot.get("model_name") or "")
    model_ver = str(request_snapshot.get("model_version_label") or "")
    runner_name = str(request_snapshot.get("runner_name") or "")
    runner_ver = request_snapshot.get("runner_version", "")
    status_label = t(f"eval.status.{status}")

    lines: list[str] = [
        f"# {t('report.title')}",
        "",
        f"## {t('report.section.metadata')}",
        f"- **{t('report.field.locale')}**: `{loc}`",
        f"- **Run ID**: `{run_id}` (Attempt #{attempt_number})",
        f"- **{t('report.field.status')}**: {status_label} (`{status}`)",
        f"- **{t('report.field.dataset')}**: {ds_name} · v{ds_ver}",
        f"- **{t('report.field.manifest_digest')}**: `{manifest_digest}`",
        f"- **{t('report.field.model')}**: {model_name} ({model_ver})",
        f"- **{t('report.field.runner')}**: {runner_name} v{runner_ver}",
        "",
        f"## {t('report.section.metrics')}",
        f"| {t('report.field.metric_key')} | {t('report.field.metric_value')} | {t('report.field.valid_samples')} | {t('report.field.calculator')} |",
        "| --- | --- | --- | --- |",
    ]
    for m in metrics:
        lines.append(
            f"| `{m['metric_key']}` | {m['value']} {m.get('unit', '')} | {m['valid_sample_count']} | `{m['calculator_version']}` |"
        )

    lines.extend(["", f"## {t('report.section.alerts')}"])
    if not alerts:
        lines.append(t("report.empty.alerts"))
    else:
        for al in alerts:
            loc_al = render_localized_alert(al, loc)
            lines.append(f"- `{loc_al['code']}`: {loc_al['localized_message']}")

    lines.extend(["", f"## {t('report.section.predictions')}"])
    for p in predictions:
        lines.append(
            f"- `{p['stable_sample_key']}` (rev `{p['accepted_revision_id']}`): ref={p['reference_payload']} | pred={p['prediction_payload']} | metrics={p['sample_metrics']}"
        )

    return "\n".join(lines) + "\n"
