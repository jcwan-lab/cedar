"""Cross-module & dataset-version derivation lineage service (Project -> Batch -> Revision -> DatasetVersion -> Export/Eval)."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError
from apps.api.core.storage import get_object_storage
from apps.api.db.models.datasets import (
    Dataset,
    DatasetFolder,
    DatasetVersion,
    ExportRecord,
    VersionMember,
)
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.runner import WorkflowAttempt
from apps.api.db.models.evaluation import (
    EvaluationMetric,
    EvaluationTask,
)
from apps.api.db.models.templates import Batch, Project
from apps.api.db.models.workflow import AnnotationRevision, SourceItem
from apps.api.enums.datasets import DatasetErrorCode, DatasetPurpose, ExportFormat, ExportStatus, MemberDiffStatus
from apps.api.schemas.datasets import (
    DatasetItemLineageResponse,
    DatasetVersionLineageResponse,
    DatasetVersionMembersPageResponse,
    ItemDatasetUsageEntry,
    ItemMembershipHistoryEntry,
    ItemProjectSourceEntry,
    LineageDownstreamEvaluation,
    LineageDownstreamExport,
    LineageUpstreamSample,
    LineageVersionNode,
    VersionMemberCountsResponse,
    VersionMemberDiffItemResponse,
)
from apps.api.services.datasets.folders import assert_folder_access, get_accessible_folder_ids


def _build_folder_path(db: Session, workspace_id: UUID, folder_id: UUID) -> str:
    parts: list[str] = []
    curr: UUID | None = folder_id
    seen: set[UUID] = set()
    while curr is not None and curr not in seen:
        seen.add(curr)
        folder = db.scalar(
            select(DatasetFolder).where(DatasetFolder.id == curr, DatasetFolder.workspace_id == workspace_id)
        )
        if folder is None:
            break
        parts.append(folder.name)
        curr = folder.parent_id
    parts.reverse()
    return " / ".join(parts)


def _trace_revision_chain(db: Session, revision_id: UUID) -> list[UUID]:
    chain: list[UUID] = []
    curr: UUID | None = revision_id
    seen: set[UUID] = set()
    while curr is not None and curr not in seen:
        seen.add(curr)
        rev = db.get(AnnotationRevision, curr)
        if rev is None:
            break
        chain.append(rev.id)
        curr = rev.previous_revision_id
    chain.reverse()
    return chain


def find_dataset_version(db: Session, dataset: Dataset, version_id: UUID | None) -> DatasetVersion | None:
    """Resolve a parent within the already authorized dataset, including for legacy rows."""
    if version_id is None:
        return None
    return db.scalar(select(DatasetVersion).where(
        DatasetVersion.id == version_id,
        DatasetVersion.dataset_id == dataset.id,
        DatasetVersion.workspace_id == dataset.workspace_id,
    ))


def load_visible_version(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    version_id: UUID,
) -> tuple[DatasetVersion, Dataset]:
    row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == version_id, DatasetVersion.workspace_id == workspace_id,
               Dataset.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    return version, ds


def get_dataset_version_lineage(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    version_id: UUID,
) -> DatasetVersionLineageResponse:
    """Assemble complete upstream (Project/Batch/Revision), derivation (v1->v2), and downstream (Export/Eval) lineage."""
    version, ds = load_visible_version(db, workspace_id=workspace_id, user_id=user_id, version_id=version_id)
    folder_path = _build_folder_path(db, workspace_id, ds.folder_id)

    # 1. Dataset version derivation chain (all versions in this dataset ordered by version_number)
    all_versions = list(
        db.scalars(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == ds.id, DatasetVersion.workspace_id == workspace_id)
            .order_by(DatasetVersion.version_number.asc())
        ).all()
    )
    version_ids = {v.id for v in all_versions}
    derivation_chain: list[LineageVersionNode] = []
    for v in all_versions:
        cnt = db.scalar(select(func.count(VersionMember.id)).where(VersionMember.version_id == v.id)) or 0
        derivation_chain.append(
            LineageVersionNode(
                id=v.id,
                version_number=v.version_number,
                version_label=f"v{v.version_number}",
                purpose=DatasetPurpose(v.purpose),
                parent_version_id=v.parent_version_id if v.parent_version_id in version_ids else None,
                split_batch_id=v.split_batch_id,
                manifest_digest=v.manifest_digest,
                member_count=cnt,
                is_current=(v.id == version.id),
                created_at=v.created_at,
            )
        )

    # 2. Cross-module upstream provenance: Project -> Batch -> SourceItem -> Revision Chain -> VersionMember
    member_rows = db.execute(
        select(VersionMember, SourceItem, Batch, Project)
        .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
        .join(Batch, Batch.id == SourceItem.batch_id)
        .join(Project, Project.id == Batch.project_id)
        .where(VersionMember.version_id == version.id)
        .order_by(VersionMember.stable_sample_key.asc())
    ).all()
    upstream_sources = [
        LineageUpstreamSample(
            stable_sample_key=vm.stable_sample_key,
            project_id=proj.id,
            project_name=proj.name,
            batch_id=batch.id,
            batch_name=batch.name,
            source_item_id=src.id,
            accepted_revision_id=vm.accepted_revision_id,
            revision_chain=_trace_revision_chain(db, vm.accepted_revision_id),
            sample_digest=vm.sample_digest,
        )
        for vm, src, batch, proj in member_rows
    ]

    # 3. Downstream training exports
    storage = get_object_storage()
    exp_rows = list(
        db.scalars(
            select(ExportRecord)
            .where(
                ExportRecord.dataset_version_id == version.id,
                ExportRecord.workspace_id == workspace_id,
            )
            .order_by(ExportRecord.created_at.desc())
        ).all()
    )
    downstream_exports = [
        LineageDownstreamExport(
            id=e.id,
            recipe_name=e.recipe_name,
            export_format=ExportFormat(e.export_format),
            status=ExportStatus(e.status),
            artifact_digest=e.artifact_digest,
            download_url=(
                storage.presign_download(e.artifact_storage_key).url
                if e.artifact_storage_key and e.status == ExportStatus.READY.value
                else None
            ),
            created_at=e.created_at,
        )
        for e in exp_rows
    ]

    # 4. Downstream Argo evaluation runs
    eval_runs = list(
        db.scalars(
            select(EvaluationTask)
            .where(
                EvaluationTask.dataset_version_id == version.id,
                EvaluationTask.workspace_id == workspace_id,
            )
            .order_by(EvaluationTask.created_at.desc())
        ).all()
    )
    downstream_evaluations: list[LineageDownstreamEvaluation] = []
    for er in eval_runs:
        snap = er.request_snapshot or {}
        attempt = db.get(WorkflowAttempt, er.latest_attempt_id) if er.latest_attempt_id else None
        metrics: list[dict[str, Any]] = []
        if attempt is not None:
            m_rows = list(
                db.scalars(
                    select(EvaluationMetric)
                    .where(EvaluationMetric.attempt_id == attempt.id)
                    .order_by(EvaluationMetric.metric_key.asc())
                ).all()
            )
            metrics = [{"metric_key": m.metric_key, "value": m.value, "unit": m.unit} for m in m_rows]
        downstream_evaluations.append(
            LineageDownstreamEvaluation(
                run_id=er.id,
                status=er.status,
                model_label=f"{snap.get('model_name', 'Model')} · {snap.get('model_version_label', '')}",
                runner_label=f"{snap.get('runner_name', 'Runner')} v{snap.get('runner_version', 1)}",
                argo_workflow_name=attempt.argo_workflow_name if attempt else None,
                metrics=metrics,
                created_at=er.created_at,
            )
        )

    return DatasetVersionLineageResponse(
        version_id=version.id,
        dataset_id=ds.id,
        dataset_name=ds.name,
        folder_path=folder_path,
        version_label=f"v{version.version_number}",
        purpose=DatasetPurpose(version.purpose),
        manifest_digest=version.manifest_digest,
        split_batch_id=version.split_batch_id,
        parent_version_id=version.parent_version_id if version.parent_version_id in version_ids else None,
        derivation_chain=derivation_chain,
        upstream_sources=upstream_sources,
        downstream_exports=downstream_exports,
        downstream_evaluations=downstream_evaluations,
    )


def list_dataset_version_members_with_diff(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    version_id: UUID,
    search: str | None = None,
    diff_status: MemberDiffStatus | None = None,
    limit: int = 20,
    offset: int = 0,
) -> DatasetVersionMembersPageResponse:
    """List paginated members of a frozen dataset version with diff status computed against its base version."""
    row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == version_id, DatasetVersion.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    base_version = find_dataset_version(db, ds, version.parent_version_id)
    if base_version is None:
        base_version = db.scalar(
            select(DatasetVersion)
            .where(
                DatasetVersion.dataset_id == ds.id,
                DatasetVersion.workspace_id == workspace_id,
                DatasetVersion.version_number < version.version_number,
            )
            .order_by(DatasetVersion.version_number.desc())
            .limit(1)
        )

    base_digests: dict[UUID, str] = {}
    if base_version is not None:
        for bm in db.scalars(select(VersionMember).where(VersionMember.version_id == base_version.id)).all():
            base_digests[bm.source_item_id] = bm.sample_digest

    current_members = list(
        db.execute(
            select(VersionMember, SourceItem.display_id)
            .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
            .where(VersionMember.version_id == version.id)
            .order_by(VersionMember.stable_sample_key.asc())
        ).all()
    )

    enriched: list[VersionMemberDiffItemResponse] = []
    cnt_unchanged = 0
    cnt_modified = 0
    cnt_added = 0

    for vm, source_number in current_members:
        base_digest = base_digests.get(vm.source_item_id)
        if base_digest is None:
            status_val = MemberDiffStatus.ADDED
            cnt_added += 1
        elif base_digest != vm.sample_digest:
            status_val = MemberDiffStatus.MODIFIED
            cnt_modified += 1
        else:
            status_val = MemberDiffStatus.UNCHANGED
            cnt_unchanged += 1

        enriched.append(
            VersionMemberDiffItemResponse(
                display_id=source_number,
                membership_display_id=vm.display_id,
                membership_id=vm.id,
                source_item_id=vm.source_item_id,
                stable_sample_key=vm.stable_sample_key,
                accepted_revision_id=vm.accepted_revision_id,
                sample_digest=vm.sample_digest,
                input_artifact_digest=vm.input_artifact_digest,
                diff_status=status_val,
                base_sample_digest=base_digest,
                created_at=vm.created_at,
            )
        )

    filtered = enriched
    if diff_status is not None:
        filtered = [item for item in filtered if item.diff_status == diff_status]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            item
            for item in filtered
            if q.removeprefix("#") in (str(item.display_id), str(item.membership_display_id))
            or q in item.stable_sample_key.lower()
            or q in str(item.source_item_id).lower()
            or q in str(item.membership_id).lower()
        ]

    page_items = filtered[offset : offset + limit]
    return DatasetVersionMembersPageResponse(
        version_id=version.id,
        dataset_id=ds.id,
        dataset_name=ds.name,
        version_number=version.version_number,
        version_label=f"v{version.version_number}",
        purpose=DatasetPurpose(version.purpose),
        manifest_digest=version.manifest_digest,
        base_version_id=base_version.id if base_version else None,
        base_version_label=f"v{base_version.version_number}" if base_version else None,
        created_at=version.created_at,
        counts=VersionMemberCountsResponse(
            all=len(enriched),
            unchanged=cnt_unchanged,
            modified=cnt_modified,
            added=cnt_added,
        ),
        total=len(filtered),
        items=page_items,
    )


def get_dataset_item_lineage(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    source_item_id: UUID,
) -> DatasetItemLineageResponse:
    """Return cross-version membership history, payloads for comparison, dataset usage, and project provenance for one item."""
    ds = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id))
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    src = db.get(SourceItem, source_item_id)
    if src is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Source item not found")

    rows = db.execute(
        select(VersionMember, DatasetVersion, AnnotationRevision)
        .join(DatasetVersion, DatasetVersion.id == VersionMember.version_id)
        .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
        .where(
            DatasetVersion.dataset_id == ds.id,
            VersionMember.source_item_id == source_item_id,
        )
        .order_by(DatasetVersion.version_number.asc())
    ).all()

    rev_ids = [vm.accepted_revision_id for vm, _dv, _rev in rows]
    graph_map: dict[UUID, dict[str, Any]] = (
        {
            g.revision_id: {"graph": dict(g.graph_snapshot)}
            for g in db.scalars(select(GraphRevision).where(GraphRevision.revision_id.in_(rev_ids))).all()
        }
        if rev_ids
        else {}
    )

    memberships: list[ItemMembershipHistoryEntry] = []
    prev_digest: str | None = None
    for vm, dv, rev in rows:
        if prev_digest is None:
            status_val = MemberDiffStatus.ADDED
        elif prev_digest != vm.sample_digest:
            status_val = MemberDiffStatus.MODIFIED
        else:
            status_val = MemberDiffStatus.UNCHANGED
        prev_digest = vm.sample_digest
        ann_payload = graph_map[rev.id] if rev.id in graph_map else dict(rev.payload or {})
        memberships.append(
            ItemMembershipHistoryEntry(
                membership_display_id=vm.display_id,
                version_id=dv.id,
                version_number=dv.version_number,
                version_label=f"v{dv.version_number}",
                purpose=DatasetPurpose(dv.purpose),
                membership_id=vm.id,
                accepted_revision_id=vm.accepted_revision_id,
                sample_digest=vm.sample_digest,
                input_artifact_digest=vm.input_artifact_digest,
                diff_status=status_val,
                annotation_payload=ann_payload,
                created_at=vm.created_at,
            )
        )

    # Cross-dataset usage in this workspace (strictly filtered by caller's accessible folders)
    accessible_folders = get_accessible_folder_ids(db, workspace_id, user_id)
    usage_rows = (
        db.execute(
            select(Dataset.id, Dataset.name, DatasetVersion.version_number)
            .join(DatasetVersion, DatasetVersion.dataset_id == Dataset.id)
            .join(VersionMember, VersionMember.version_id == DatasetVersion.id)
            .where(
                Dataset.workspace_id == workspace_id,
                Dataset.folder_id.in_(accessible_folders),
                VersionMember.source_item_id == source_item_id,
            )
            .order_by(Dataset.name.asc(), DatasetVersion.version_number.asc())
        ).all()
        if accessible_folders
        else []
    )
    usage_map: dict[UUID, tuple[str, list[str]]] = {}
    for u_ds_id, u_ds_name, u_ver_num in usage_rows:
        if u_ds_id not in usage_map:
            usage_map[u_ds_id] = (u_ds_name, [])
        label = f"v{u_ver_num}"
        if label not in usage_map[u_ds_id][1]:
            usage_map[u_ds_id][1].append(label)
    dataset_usages = [
        ItemDatasetUsageEntry(dataset_id=u_id, dataset_name=u_name, version_labels=u_labels)
        for u_id, (u_name, u_labels) in usage_map.items()
    ]

    # Project / Batch source provenance
    project_sources: list[ItemProjectSourceEntry] = []
    batch = db.get(Batch, src.batch_id)
    project = db.get(Project, batch.project_id) if batch is not None else None
    if batch is not None and project is not None and memberships:
        latest_rev_id = memberships[-1].accepted_revision_id
        project_sources.append(
            ItemProjectSourceEntry(
                project_id=project.id,
                project_name=project.name,
                batch_id=batch.id,
                batch_name=batch.name,
                revision_id=latest_rev_id,
                revision_chain=_trace_revision_chain(db, latest_rev_id),
            )
        )

    return DatasetItemLineageResponse(
        dataset_id=ds.id,
        dataset_name=ds.name,
        source_item_id=src.id,
        stable_sample_key=src.stable_sample_key,
        input_payload=dict(src.input_payload or {}),
        memberships=memberships,
        dataset_usages=dataset_usages,
        project_sources=project_sources,
    )
