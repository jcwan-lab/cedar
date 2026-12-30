"""Read-only export selection. Only the user's Web client receives download URLs."""

from sqlalchemy import func, select

from apps.api.db.base import utcnow
from apps.api.db.display_ids import number_or_name
from apps.api.db.models.datasets import Dataset, DatasetVersion, ExportRecord
from apps.api.enums.datasets import ExportStatus
from apps.api.enums.navigator import Destination as D
from apps.api.schemas.navigator import Ask, Evidence, Resource
from apps.api.schemas.navigator_views import ExportsFocus
from apps.api.services.datasets.folders import get_accessible_folder_ids
from apps.api.services.navigator.scope import Scope
from apps.api.services.navigator.tools import Result


def dataset_exports(
    scope: Scope, ask: Ask, ev: Evidence, keyword: str | None
) -> Result:
    db, ws, zh = scope.db, scope.workspace_id, ask.language == "zh-CN"
    focus = ask.page.focus if ask.page else None
    folders = get_accessible_folder_ids(db, ws, scope.user_id)
    target = None
    ev.export_panel = "dataset"
    if (
        keyword
        or (focus and focus.view == "dataset")
        or (ask.page and ask.page.version_id)
    ):
        query = select(Dataset).where(
            Dataset.workspace_id == ws, Dataset.folder_id.in_(folders)
        )
        if keyword:
            # An explicit cross-page target takes precedence over the browser selection.
            ev.page = None
            query = query.where(
                number_or_name(
                    keyword,
                    Dataset.display_id,
                    func.lower(Dataset.name) == keyword.lower(),
                )
            )
        elif focus and focus.view == "dataset":
            query = query.where(Dataset.id == focus.object_id)
        elif ask.page:
            query = query.join(
                DatasetVersion, DatasetVersion.dataset_id == Dataset.id
            ).where(
                DatasetVersion.workspace_id == ws,
                DatasetVersion.id == ask.page.version_id,
            )
        found = db.scalars(query.limit(2)).all()
        if not found:
            ev.export_panel = None
            return Result(
                "未找到可访问的数据集。" if zh else "No accessible dataset found.",
                ev,
                "list_exports",
                False,
            )
        if len(found) > 1:
            return Result(
                "请选择要导出的数据集。" if zh else "Choose a dataset to export.",
                ev,
                "list_exports",
            )
        target = found[0]
        ev.folder_ids = [target.folder_id]
        ev.resources = [
            Resource(
                kind="dataset",
                id=target.id,
                display_id=target.display_id,
                label=target.name,
                observed_at=utcnow(),
            )
        ]
    elif isinstance(focus, ExportsFocus) and focus.folder_id:
        folders = {focus.folder_id} & set(folders)
    elif focus and focus.view == "folder":
        folders = {focus.object_id} & set(folders)

    labels: list[str] = []
    records_export = db.execute(
        select(
            Dataset.folder_id,
            Dataset.name,
            DatasetVersion.version_number,
            ExportRecord.status,
            ExportRecord.export_format,
            ExportRecord.recipe_name,
            ExportRecord.include_attachments,
            ExportRecord.attachment_count,
            func.length(ExportRecord.artifact_storage_key) > 0,
        )
        .select_from(ExportRecord)
        .join(DatasetVersion, DatasetVersion.id == ExportRecord.dataset_version_id)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            ExportRecord.workspace_id == ws,
            DatasetVersion.workspace_id == ws,
            Dataset.workspace_id == ws,
            Dataset.folder_id.in_(folders),
            *([Dataset.id == target.id] if target else []),
        )
        .order_by(ExportRecord.created_at.desc(), ExportRecord.id)
        .limit(10)
    )
    text = "最近的导出" if zh else "Recent exports"
    for (
        folder,
        label,
        number,
        state,
        fmt,
        recipe,
        attachments,
        count,
        has_artifact,
    ) in records_export:
        if folder not in ev.folder_ids:
            ev.folder_ids.append(folder)
        details = (
            (f"附件 {count} 个" if zh else f"{count} attachments")
            if attachments
            else ("不含附件" if zh else "No attachments")
        )
        if state == ExportStatus.READY and has_artifact:
            action = "可在下方下载" if zh else "Download below"
        elif state == ExportStatus.FAILED:
            action = "导出失败，查看作业" if zh else "Export failed. Check the job."
        else:
            action = "文件尚未就绪" if zh else "File not ready"
        labels.append(
            f"{label} · v{number} · {recipe} · {fmt} · {state} · {details} · {action}"
        )
    if not labels:
        text = (
            "暂无导出记录，请选择冻结版本生成 ZIP。"
            if zh
            else "No exports yet. Choose a frozen version to generate a ZIP."
        )
    return Result("\n".join([text, *labels]), ev, "list_exports")


def attach_export_panel(scope: Scope, ask: Ask, ev: Evidence) -> None:
    """A verified feature can host a manual Web picker. Never parse the user's text."""
    if ev.operation or ev.export_panel or len(ev.features) != 1:
        return
    feature = ev.features[0].id
    if feature in ("exports.home", "exports.create", "exports.download") and {
        D.DATASETS,
        D.EXPORTS,
    }.issubset(scope.allowed):
        ev.export_panel = "dataset"
        ev.requires = list(dict.fromkeys([*ev.requires, D.DATASETS, D.EXPORTS]))
    elif feature == "projects.export" and D.PROJECTS in scope.allowed:
        ev.export_panel = "project"
    elif feature == "evaluations.report" and D.EVALUATIONS in scope.allowed:
        ev.page = ask.page
    if ev.export_panel:
        ev.page = ask.page
