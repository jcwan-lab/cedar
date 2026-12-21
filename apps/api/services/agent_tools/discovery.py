from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.api.db.models.datasets import DatasetVersion, VersionMember
from apps.api.db.models.templates import Batch, Project
from apps.api.db.models.workflow import AnnotationRevision, SourceItem
from apps.api.enums.access import ModuleKey
from apps.api.enums.datasets import DatasetPurpose
from apps.api.schemas.agent_tools import (
    PageInput, SourceReference, TraceVersionInput, VersionTrace, VisibleWorkspace, WorkspaceList,
)
from apps.api.services.access import assert_workspace_module_access, list_user_workspaces
from apps.api.services.agent_tools.permissions import has_module
from apps.api.services.datasets.lineage import load_visible_version


def list_workspaces(db: Session, *, user_id: UUID, request: PageInput) -> WorkspaceList:
    rows = list_user_workspaces(db, user_id, limit=request.limit + 1, offset=request.offset)
    return WorkspaceList(
        items=[
            VisibleWorkspace(workspace_id=w.id, name=w.name, slug=w.slug, modules=w.modules)
            for w in rows[:request.limit]
        ],
        next_offset=request.offset + request.limit if len(rows) > request.limit else None,
    )


def trace_version(db: Session, *, user_id: UUID, request: TraceVersionInput) -> VersionTrace:
    ws = request.workspace_id
    assert_workspace_module_access(db, user_id, ws, ModuleKey.DATASETS)
    version, dataset = load_visible_version(db, workspace_id=ws, user_id=user_id, version_id=request.version_id)
    parent = None
    if version.parent_version_id:
        parent = db.scalar(select(DatasetVersion.id).where(
            DatasetVersion.id == version.parent_version_id,
            DatasetVersion.workspace_id == ws, DatasetVersion.dataset_id == dataset.id,
        ))
    members = VersionMember.version_id == version.id
    count = db.scalar(select(func.count(VersionMember.id)).where(members)) or 0
    sources = None
    if has_module(db, user_id, ws, ModuleKey.PROJECTS):
        rows = db.execute(
            select(Batch.project_id, SourceItem.batch_id, VersionMember.source_item_id, VersionMember.accepted_revision_id)
            .select_from(VersionMember)
            .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
            .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
            .join(Batch, Batch.id == SourceItem.batch_id)
            .join(Project, Project.id == Batch.project_id)
            .where(members, SourceItem.workspace_id == ws, AnnotationRevision.workspace_id == ws,
                   AnnotationRevision.source_item_id == SourceItem.id, Batch.workspace_id == ws, Project.workspace_id == ws)
            .order_by(VersionMember.stable_sample_key).limit(10)
        ).mappings()
        sources = [SourceReference.model_validate(row) for row in rows]
    return VersionTrace(
        dataset_id=dataset.id, dataset_name=dataset.name, version_id=version.id,
        version_number=version.version_number, purpose=DatasetPurpose(version.purpose),
        parent_version_id=parent, member_count=count, sources=sources,
    )
