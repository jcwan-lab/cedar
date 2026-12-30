"""Dataset creation, idempotent revision regression, frozen version publishing, and split overlap checks (D1-D3)."""

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from apps.api.core.errors import DatasetError, TemplateError, WorkflowError
from apps.api.db.models.datasets import (
    Dataset,
    DatasetFolder,
    DatasetMember,
    DatasetVersion,
    VersionMember,
)
from apps.api.db.models.dialogue import GraphRevision
from apps.api.db.models.templates import Template, TemplateVersion
from apps.api.db.models.workflow import AcceptedItem, DraftHead, DraftVersion, AnnotationRevision, SourceItem
from apps.api.enums.datasets import DatasetErrorCode, DatasetPurpose
from apps.api.enums.templates import TemplateErrorCode, TemplateOwnership, TemplateRendererKey
from apps.api.enums.workflow import DraftModule, WorkflowErrorCode
from apps.api.schemas.datasets import (
    DatasetItemDetailResponse,
    DatasetListResponse,
    DatasetMemberResponse,
    DatasetResponse,
    DatasetVersionListItemResponse,
    DatasetVersionResponse,
    VersionMemberResponse,
)
from apps.api.schemas.workflow import DraftSnapshotResponse
from apps.api.services.datasets.folders import assert_folder_access, get_accessible_folder_ids
from apps.api.services.datasets.lineage import find_dataset_version
from apps.api.services.drafts import DraftKey, load_draft, save_draft
from apps.api.services.datasets.reviews import lock_dataset, require_accepted_answers
from packages.contracts.evaluation import canonical_json_sha256
from packages.contracts.datasets import (
    MANIFEST_HASH_RULE,
    compute_manifest_digest,
    compute_sample_digest,
)


def _dataset_has_draft(db: Session, ds: Dataset) -> bool:
    """Return True if the dataset has no published versions yet OR has an explicitly derived working draft."""
    version_count = db.scalar(select(func.count(DatasetVersion.id)).where(DatasetVersion.dataset_id == ds.id)) or 0
    if version_count == 0:
        return True
    open_draft = db.scalar(
        select(DraftHead.id)
        .where(
            DraftHead.workspace_id == ds.workspace_id,
            DraftHead.module == DraftModule.DATASET.value,
            DraftHead.entity_id == f"{ds.id}:__working_draft__",
            DraftHead.is_closed.is_(False),
        )
        .limit(1)
    )
    return open_draft is not None


def _to_dataset_response(db: Session, ds: Dataset) -> DatasetResponse:
    count = db.scalar(select(func.count(DatasetMember.id)).where(DatasetMember.dataset_id == ds.id)) or 0
    return DatasetResponse(
        display_id=ds.display_id,
        id=ds.id,
        workspace_id=ds.workspace_id,
        folder_id=ds.folder_id,
        template_id=ds.template_id,
        name=ds.name,
        description=ds.description,
        language=ds.language,
        member_count=count,
        has_draft=_dataset_has_draft(db, ds),
        created_at=ds.created_at,
    )


def validate_dataset_target(db: Session, *,workspace_id: UUID,user_id: UUID,folder_id: UUID,template_id: UUID | None) -> Template:
    assert_folder_access(db, workspace_id, user_id, folder_id)
    folder = db.get(DatasetFolder, folder_id)
    effective_template_id = template_id or (folder.template_id if folder is not None else None)
    if effective_template_id is None:
        raise TemplateError(400, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template is required")
    tpl = db.scalar(
        select(Template).where(
            Template.id == effective_template_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    )
    if tpl is None:
        raise TemplateError(404, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template not found")

    return tpl


def create_dataset(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    folder_id: UUID,
    template_id: UUID | None,
    name: str,
    description: str = "",
    language: str = "",
    commit: bool = True,
) -> DatasetResponse:
    tpl = validate_dataset_target(db,workspace_id=workspace_id,user_id=user_id,folder_id=folder_id,template_id=template_id)
    ds = Dataset(
        workspace_id=workspace_id,
        folder_id=folder_id,
        template_id=tpl.id,
        name=name.strip(),
        description=description,
        language=language.strip(),
        created_by=user_id,
    )
    db.add(ds)
    db.flush()
    if commit:
        db.commit()
    return _to_dataset_response(db, ds)


def derive_dataset_draft(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
) -> DatasetResponse:
    """Explicitly open or reuse a Working Draft for a dataset (triggered from Version Management)."""
    ds = lock_dataset(db, workspace_id, user_id, dataset_id)
    if not _dataset_has_draft(db, ds):
        key = DraftKey(
            workspace_id=workspace_id,
            module=DraftModule.DATASET,
            entity_id=f"{ds.id}:__working_draft__",
            baseline_ref="working_draft",
        )
        previous = load_draft(db, key)
        if previous is not None:
            head = db.get(DraftHead, previous.draft_id)
            if head is not None:
                head.is_closed = False
        else:
            save_draft(
                db,
                key=key,
                payload={"derived": True},
                expected_version=0,
                actor_user_id=user_id,
                request_id=f"derive-draft-{ds.id}-v1",
            )
        db.commit()
    return _to_dataset_response(db, ds)


def list_datasets(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    folder_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> DatasetListResponse:
    """Filter by accessible folders BEFORE pagination and count (A2)."""
    visible_folders = get_accessible_folder_ids(db, workspace_id, user_id)
    if folder_id is not None:
        visible_folders = visible_folders & {folder_id}
    if not visible_folders:
        return DatasetListResponse(total=0, items=[])

    base_stmt = select(Dataset).where(
        Dataset.workspace_id == workspace_id,
        Dataset.folder_id.in_(visible_folders),
    )
    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    rows = list(db.scalars(base_stmt.order_by(Dataset.created_at.asc()).limit(limit).offset(offset)).all())
    return DatasetListResponse(total=total, items=[_to_dataset_response(db, r) for r in rows])


def get_dataset(db: Session, workspace_id: UUID, user_id: UUID, dataset_id: UUID) -> DatasetResponse:
    ds = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id))
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)
    return _to_dataset_response(db, ds)


def move_dataset(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    target_folder_id: UUID,
) -> DatasetResponse:
    """Move a dataset to another folder after verifying A2 access on both source and destination folders."""
    ds = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id))
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    target_folder = db.scalar(
        select(DatasetFolder).where(
            DatasetFolder.id == target_folder_id,
            DatasetFolder.workspace_id == workspace_id,
        )
    )
    if target_folder is None:
        raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Target dataset folder not found")
    assert_folder_access(db, workspace_id, user_id, target_folder.id)

    if ds.folder_id != target_folder.id:
        ds.folder_id = target_folder.id
        db.commit()
    return _to_dataset_response(db, ds)


def update_dataset(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    name: str | None = None,
    description: str | None = None,
    language: str | None = None,
    folder_id: UUID | None = None,
) -> DatasetResponse:
    """Update dataset basic metadata (and optionally move folder after verifying A2 access)."""
    ds = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id))
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    if name is not None:
        cleaned = name.strip()
        if not cleaned:
            raise DatasetError(422, DatasetErrorCode.INVALID_STATE, "Dataset name cannot be empty")
        ds.name = cleaned
    if description is not None:
        ds.description = description
    if language is not None:
        ds.language = language.strip()
    if folder_id is not None and folder_id != ds.folder_id:
        target_folder = db.scalar(
            select(DatasetFolder).where(
                DatasetFolder.id == folder_id,
                DatasetFolder.workspace_id == workspace_id,
            )
        )
        if target_folder is None:
            raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Target dataset folder not found")
        assert_folder_access(db, workspace_id, user_id, target_folder.id)
        ds.folder_id = target_folder.id

    db.commit()
    return _to_dataset_response(db, ds)


def _require_unique_sample_keys(items: Iterable[tuple[str, UUID]]) -> None:
    owners: dict[str, UUID] = {}
    conflicts: set[str] = set()
    for key, source_id in items:
        if owners.setdefault(key, source_id) != source_id:
            conflicts.add(key)
    if conflicts:
        raise DatasetError(
            409, DatasetErrorCode.DUPLICATE_SAMPLE_KEY,
            "Different source items share a sample key. Resolve the conflict before publishing.",
            details=[{"stable_sample_key": key} for key in sorted(conflicts)],
        )


def validate_regression(
    db: Session, ds: Dataset, accepted_revision_ids: list[UUID],
) -> list[tuple[SourceItem, AnnotationRevision]]:
    """Check accepted revisions and key collisions against an authorized, locked dataset."""
    workspace_id = ds.workspace_id
    errors: list[dict[str, Any]] = []
    validated: list[tuple[SourceItem, AnnotationRevision]] = []

    for rev_id in dict.fromkeys(accepted_revision_ids):
        rev = db.scalar(
            select(AnnotationRevision).where(
                AnnotationRevision.id == rev_id,
                AnnotationRevision.workspace_id == workspace_id,
            )
        )
        if rev is None:
            errors.append({"revision_id": str(rev_id), "code": DatasetErrorCode.NOT_ACCEPTED.value, "message": "Revision not found"})
            continue

        accepted = db.scalar(
            select(AcceptedItem).where(
                AcceptedItem.workspace_id == workspace_id,
                AcceptedItem.source_item_id == rev.source_item_id,
                AcceptedItem.accepted_revision_id == rev.id,
            )
        )
        if accepted is None:
            errors.append(
                {
                    "revision_id": str(rev_id),
                    "code": DatasetErrorCode.NOT_ACCEPTED.value,
                    "message": "Revision has not passed final review acceptance",
                }
            )
            continue

        tpl_ver = db.get(TemplateVersion, rev.template_version_id)
        if tpl_ver is None or tpl_ver.template_id != ds.template_id:
            errors.append(
                {
                    "revision_id": str(rev_id),
                    "code": DatasetErrorCode.TEMPLATE_MISMATCH.value,
                    "message": "Revision template_id does not match target dataset template_id",
                }
            )
            continue

        src = db.get(SourceItem, rev.source_item_id)
        if src is None:
            errors.append({"revision_id": str(rev_id), "code": DatasetErrorCode.NOT_ACCEPTED.value, "message": "Source item missing"})
            continue

        validated.append((src, rev))

    if errors:
        code = (
            DatasetErrorCode.TEMPLATE_MISMATCH
            if any(e["code"] == DatasetErrorCode.TEMPLATE_MISMATCH.value for e in errors)
            else DatasetErrorCode.NOT_ACCEPTED
        )
        raise DatasetError(422, code, "Regression rejected: one or more revisions are ineligible", details=errors)

    # The dataset lock serializes this check with other regressions and publication.
    incoming = [(src.stable_sample_key, src.id) for src, _ in validated]
    existing_keys = db.execute(
        select(SourceItem.stable_sample_key, SourceItem.id)
        .join(DatasetMember, DatasetMember.source_item_id == SourceItem.id)
        .where(DatasetMember.dataset_id == ds.id, SourceItem.stable_sample_key.in_([key for key, _ in incoming]))
    )
    incoming.extend((key, source_id) for key, source_id in existing_keys)
    _require_unique_sample_keys(incoming)

    return validated


def regress_revisions(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    accepted_revision_ids: list[UUID],
) -> list[DatasetMemberResponse]:
    """Regress accepted revisions into a same-template dataset (D1).

    Rejects whole batch on any cross-template or unaccepted revision.
    Idempotent on identical revision; never rolls back a member to an older revision.
    """
    ds = lock_dataset(db, workspace_id, user_id, dataset_id)

    validated = validate_regression(db, ds, accepted_revision_ids)
    for src, rev in validated:
        existing = db.scalar(
            select(DatasetMember)
            .where(DatasetMember.dataset_id == ds.id, DatasetMember.source_item_id == src.id)
            .with_for_update()
        )
        if existing is None:
            db.add(
                DatasetMember(
                    workspace_id=workspace_id,
                    dataset_id=ds.id,
                    source_item_id=src.id,
                    accepted_revision_id=rev.id,
                    accepted_revision_created_at=rev.created_at,
                    regressed_by=user_id,
                )
            )
        else:
            # Never regress backwards to an older revision
            if rev.id != existing.accepted_revision_id and rev.created_at >= existing.accepted_revision_created_at:
                require_accepted_answers(db, dataset_id, [src.id])
                existing.accepted_revision_id = rev.id
                existing.accepted_revision_created_at = rev.created_at
                existing.regressed_by = user_id

    db.commit()

    rows = db.execute(
        select(DatasetMember, SourceItem)
        .join(SourceItem, SourceItem.id == DatasetMember.source_item_id)
        .where(DatasetMember.dataset_id == ds.id)
        .order_by(SourceItem.stable_sample_key.asc())
    ).all()
    return [
        DatasetMemberResponse(
            dataset_id=m.dataset_id,
            source_item_id=m.source_item_id,
            stable_sample_key=s.stable_sample_key,
            accepted_revision_id=m.accepted_revision_id,
            accepted_revision_created_at=m.accepted_revision_created_at,
        )
        for m, s in rows
    ]


def _load_frozen_annotation_payload(db: Session, rev: AnnotationRevision, tpl_ver: TemplateVersion) -> tuple[dict[str, Any], bool]:
    is_dialogue = tpl_ver.renderer_key == TemplateRendererKey.DIALOGUE_GRAPH.value
    if is_dialogue:
        graph_rev = db.get(GraphRevision, rev.id)
        if graph_rev is not None:
            return {"graph": dict(graph_rev.graph_snapshot)}, True
    return dict(rev.payload), False


def publish_dataset_version(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    purpose: DatasetPurpose,
    parent_version_id: UUID | None = None,
    split_batch_id: str | None = None,
    split_seed: int | None = None,
    selection_criteria: dict[str, Any] | None = None,
    source_item_ids: list[UUID] | None = None,
) -> DatasetVersionResponse:
    """Freeze members, compute 3-layer SHA-256 digests, and check train/test split overlap (D2, D3)."""
    ds = lock_dataset(db, workspace_id, user_id, dataset_id)

    if parent_version_id is not None and find_dataset_version(db, ds, parent_version_id) is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Parent version not found in this dataset")
    stmt = (
        select(DatasetMember, SourceItem, AnnotationRevision, TemplateVersion)
        .join(SourceItem, SourceItem.id == DatasetMember.source_item_id)
        .join(AnnotationRevision, AnnotationRevision.id == DatasetMember.accepted_revision_id)
        .join(TemplateVersion, TemplateVersion.id == AnnotationRevision.template_version_id)
        .where(DatasetMember.dataset_id == ds.id)
    )
    if source_item_ids is not None:
        stmt = stmt.where(DatasetMember.source_item_id.in_(source_item_ids))
    member_rows = list(db.execute(stmt).all())
    if source_item_ids is not None:
        missing = set(source_item_ids) - {src.id for _, src, _, _ in member_rows}
        if missing:
            raise DatasetError(
                422, DatasetErrorCode.MEMBER_NOT_FOUND, "Selection contains items outside this dataset",
                details=[{"source_item_id": str(item_id)} for item_id in sorted(missing)],
            )
    if not member_rows:
        raise DatasetError(422, DatasetErrorCode.EMPTY_MEMBERS, "Cannot publish a dataset version with zero members")

    require_accepted_answers(db, dataset_id, source_item_ids)
    _require_unique_sample_keys((src.stable_sample_key, src.id) for _, src, _, _ in member_rows)

    # D3: check sample key overlap within the same split_batch_id
    candidate_keys = {src.stable_sample_key for _, src, _, _ in member_rows}
    if split_batch_id:
        existing_split_keys = set(
            db.scalars(
                select(VersionMember.stable_sample_key)
                .join(DatasetVersion, DatasetVersion.id == VersionMember.version_id)
                .where(
                    DatasetVersion.workspace_id == workspace_id,
                    DatasetVersion.split_batch_id == split_batch_id,
                )
            ).all()
        )
        overlap = sorted(candidate_keys & existing_split_keys)
        if overlap:
            raise DatasetError(
                409,
                DatasetErrorCode.SPLIT_OVERLAP,
                f"Train/test split overlap detected for split_batch_id '{split_batch_id}'",
                details=[{"stable_sample_key": k} for k in overlap],
            )

    template_version_ids = sorted({str(tv.id) for _, _, _, tv in member_rows})
    template_ver_label = ",".join(str(v) for v in sorted({tv.version for _, _, _, tv in member_rows}))

    computed_members: list[tuple[SourceItem, AnnotationRevision, TemplateVersion, str]] = []
    manifest_pairs: list[tuple[str, str]] = []
    for _dm, src, rev, tv in member_rows:
        ann_payload, is_dialogue = _load_frozen_annotation_payload(db, rev, tv)
        sample_digest = compute_sample_digest(
            input_payload=dict(src.input_payload),
            annotation_payload=ann_payload,
            is_dialogue_graph=is_dialogue,
        )
        computed_members.append((src, rev, tv, sample_digest))
        manifest_pairs.append((src.stable_sample_key, sample_digest))

    manifest_digest = compute_manifest_digest(
        purpose=purpose.value,
        template_id=str(ds.template_id),
        template_version=template_ver_label,
        members=manifest_pairs,
        rule_version=MANIFEST_HASH_RULE,
    )

    max_ver = db.scalar(select(func.max(DatasetVersion.version_number)).where(DatasetVersion.dataset_id == ds.id)) or 0
    version = DatasetVersion(
        workspace_id=workspace_id,
        dataset_id=ds.id,
        version_number=max_ver + 1,
        purpose=purpose.value,
        parent_version_id=parent_version_id,
        split_batch_id=split_batch_id,
        split_seed=split_seed,
        selection_criteria=selection_criteria or {},
        template_id=ds.template_id,
        template_version_ids=template_version_ids,
        manifest_digest=manifest_digest,
        rule_version=MANIFEST_HASH_RULE,
        published_by=user_id,
    )
    db.add(version)
    db.flush()

    member_dtos: list[VersionMemberResponse] = []
    for src, rev, tv, sample_digest in sorted(computed_members, key=lambda x: x[0].stable_sample_key.encode("utf-8")):
        vm = VersionMember(
            version_id=version.id,
            source_item_id=src.id,
            stable_sample_key=src.stable_sample_key,
            accepted_revision_id=rev.id,
            template_version_id=tv.id,
            input_artifact_digest=src.input_artifact_digest,
            sample_digest=sample_digest,
        )
        db.add(vm)
        member_dtos.append(
            VersionMemberResponse(
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                accepted_revision_id=rev.id,
                previous_revision_id=rev.previous_revision_id,
                template_version_id=tv.id,
                input_artifact_digest=src.input_artifact_digest,
                sample_digest=sample_digest,
            )
        )

    # Close the dataset-level working-draft sentinel now that a frozen version is published
    db.execute(
        update(DraftHead)
        .where(
            DraftHead.workspace_id == workspace_id,
            DraftHead.module == DraftModule.DATASET.value,
            DraftHead.entity_id == f"{ds.id}:__working_draft__",
            DraftHead.is_closed.is_(False),
        )
        .values(is_closed=True)
    )

    db.commit()
    return DatasetVersionResponse(
        display_id=version.display_id,
        id=version.id,
        workspace_id=version.workspace_id,
        dataset_id=version.dataset_id,
        version_number=version.version_number,
        purpose=DatasetPurpose(version.purpose),
        parent_version_id=version.parent_version_id,
        split_batch_id=version.split_batch_id,
        split_seed=version.split_seed,
        selection_criteria=dict(version.selection_criteria),
        template_id=version.template_id,
        template_version_ids=list(version.template_version_ids),
        manifest_digest=version.manifest_digest,
        rule_version=version.rule_version,
        member_count=len(member_dtos),
        members=member_dtos,
        created_at=version.created_at,
    )


def list_dataset_versions(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    purpose: DatasetPurpose | None = None,
    dataset_id: UUID | None = None,
) -> list[DatasetVersionListItemResponse]:
    """List accessible frozen DatasetVersions (e.g. v1, v2) filtered by folder access (A2)."""
    visible_folders = get_accessible_folder_ids(db, workspace_id, user_id)
    if not visible_folders:
        return []
    stmt = (
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(
            DatasetVersion.workspace_id == workspace_id,
            Dataset.folder_id.in_(visible_folders),
        )
    )
    if purpose is not None:
        stmt = stmt.where(DatasetVersion.purpose == purpose.value)
    if dataset_id is not None:
        stmt = stmt.where(DatasetVersion.dataset_id == dataset_id)
    rows = list(db.execute(stmt.order_by(DatasetVersion.created_at.desc())).all())
    out: list[DatasetVersionListItemResponse] = []
    for ver, ds in rows:
        count = db.scalar(select(func.count(VersionMember.id)).where(VersionMember.version_id == ver.id)) or 0
        out.append(
            DatasetVersionListItemResponse(
                display_id=ver.display_id,
                id=ver.id,
                dataset_id=ds.id,
                dataset_name=ds.name,
                version_number=ver.version_number,
                version_label=f"v{ver.version_number}",
                purpose=DatasetPurpose(ver.purpose),
                template_id=ver.template_id,
                manifest_digest=ver.manifest_digest,
                member_count=count,
                created_at=ver.created_at,
            )
        )
    return out


def get_dataset_version(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
    version_id: UUID,
) -> DatasetVersionResponse:
    row = db.execute(
        select(DatasetVersion, Dataset)
        .join(Dataset, Dataset.id == DatasetVersion.dataset_id)
        .where(DatasetVersion.id == version_id, DatasetVersion.workspace_id == workspace_id)
    ).one_or_none()
    if row is None:
        raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
    version, ds = row
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    parent = find_dataset_version(db, ds, version.parent_version_id)
    vms = db.execute(
        select(VersionMember, AnnotationRevision)
        .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
        .where(VersionMember.version_id == version.id)
        .order_by(VersionMember.stable_sample_key.asc())
    ).all()
    members = [
        VersionMemberResponse(
            source_item_id=vm.source_item_id,
            stable_sample_key=vm.stable_sample_key,
            accepted_revision_id=vm.accepted_revision_id,
            previous_revision_id=rev.previous_revision_id,
            template_version_id=vm.template_version_id,
            input_artifact_digest=vm.input_artifact_digest,
            sample_digest=vm.sample_digest,
        )
        for vm, rev in vms
    ]
    return DatasetVersionResponse(
        display_id=version.display_id,
        id=version.id,
        workspace_id=version.workspace_id,
        dataset_id=version.dataset_id,
        version_number=version.version_number,
        purpose=DatasetPurpose(version.purpose),
        parent_version_id=parent.id if parent else None,
        split_batch_id=version.split_batch_id,
        split_seed=version.split_seed,
        selection_criteria=dict(version.selection_criteria),
        template_id=version.template_id,
        template_version_ids=list(version.template_version_ids),
        manifest_digest=version.manifest_digest,
        rule_version=version.rule_version,
        member_count=len(members),
        members=members,
        created_at=version.created_at,
    )


def list_dataset_items(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    version_id: UUID | None = None,
    source_item_id: UUID | None = None,
) -> list[DatasetItemDetailResponse]:
    """List items for either the mutable Working Draft (version_id=None) or a frozen Published Version (version_id set)."""
    ds = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id))
    if ds is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset not found")
    assert_folder_access(db, workspace_id, user_id, ds.folder_id)

    # Mode A: Frozen Published Version (whole version is strictly read-only)
    if version_id is not None:
        ver = db.scalar(
            select(DatasetVersion).where(
                DatasetVersion.id == version_id,
                DatasetVersion.dataset_id == ds.id,
                DatasetVersion.workspace_id == workspace_id,
            )
        )
        if ver is None:
            raise DatasetError(404, DatasetErrorCode.VERSION_NOT_FOUND, "Dataset version not found")
        stmt = (
            select(VersionMember, SourceItem, AnnotationRevision)
            .join(SourceItem, SourceItem.id == VersionMember.source_item_id)
            .join(AnnotationRevision, AnnotationRevision.id == VersionMember.accepted_revision_id)
            .where(VersionMember.version_id == ver.id)
            .order_by(VersionMember.stable_sample_key.asc())
        )
        if source_item_id is not None:
            stmt = stmt.where(VersionMember.source_item_id == source_item_id)
        v_rows = db.execute(stmt).all()
        v_rev_ids = [rev.id for _, _, rev in v_rows]
        v_graph_by_rev: dict[UUID, dict[str, Any]] = (
            {
                g.revision_id: {"graph": dict(g.graph_snapshot)}
                for g in db.scalars(select(GraphRevision).where(GraphRevision.revision_id.in_(v_rev_ids))).all()
            }
            if v_rev_ids
            else {}
        )
        v_label = f"v{ver.version_number}"
        return [
            DatasetItemDetailResponse(
                display_id=src.display_id,
                template_version_id=vm.template_version_id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                accepted_revision_id=rev.id,
                status="published",
                published_version_label=v_label,
                input_payload=dict(src.input_payload or {}),
                annotation_payload=v_graph_by_rev.get(rev.id, dict(rev.payload or {})),
                draft_version=0,
                draft_updated_at=None,
            )
            for vm, src, rev in v_rows
        ]

    # Mode B: Working Draft (whole dataset working copy is editable to prepare the next version)
    stmt = (
        select(DatasetMember, SourceItem, AnnotationRevision)
        .join(SourceItem, SourceItem.id == DatasetMember.source_item_id)
        .join(AnnotationRevision, AnnotationRevision.id == DatasetMember.accepted_revision_id)
        .where(DatasetMember.dataset_id == ds.id)
        .order_by(SourceItem.stable_sample_key.asc())
    )
    if source_item_id is not None:
        stmt = stmt.where(DatasetMember.source_item_id == source_item_id)
    rows = db.execute(stmt).all()

    rev_ids = [rev.id for _, _, rev in rows]
    graph_by_rev: dict[UUID, dict[str, Any]] = (
        {
            g.revision_id: {"graph": dict(g.graph_snapshot)}
            for g in db.scalars(select(GraphRevision).where(GraphRevision.revision_id.in_(rev_ids))).all()
        }
        if rev_ids
        else {}
    )

    items: list[DatasetItemDetailResponse] = []
    for _dm, src, rev in rows:
        draft_snap = load_draft(
            db,
            DraftKey(
                workspace_id=workspace_id,
                module=DraftModule.DATASET,
                entity_id=f"{ds.id}:{src.id}",
                baseline_ref=str(rev.id),
            ),
        )
        base_payload = graph_by_rev.get(rev.id, dict(rev.payload or {}))
        effective_payload = (
            dict(draft_snap.payload)
            if (draft_snap is not None and not draft_snap.is_closed)
            else base_payload
        )
        items.append(
            DatasetItemDetailResponse(
                display_id=src.display_id,
                source_item_id=src.id,
                stable_sample_key=src.stable_sample_key,
                accepted_revision_id=rev.id,
                template_version_id=rev.template_version_id,
                status="draft",
                published_version_label=None,
                input_payload=dict(src.input_payload or {}),
                annotation_payload=effective_payload,
                draft_version=draft_snap.version if (draft_snap is not None and not draft_snap.is_closed) else 0,
                draft_updated_at=draft_snap.updated_at if (draft_snap is not None and not draft_snap.is_closed) else None,
            )
        )
    return items


def save_dataset_item_draft(
    db: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    dataset_id: UUID,
    source_item_id: UUID,
    payload: dict[str, Any],
    expected_version: int,
    request_id: str,
    baseline_revision_id: UUID | None = None,
) -> DraftSnapshotResponse:
    """Save an optimistic-locked draft edit in the dataset's Working Draft (FOR UPDATE + expected_version CAS)."""
    ds = lock_dataset(db, workspace_id, user_id, dataset_id)

    dm = db.scalar(
        select(DatasetMember).where(
            DatasetMember.dataset_id == ds.id,
            DatasetMember.source_item_id == source_item_id,
        )
    )
    if dm is None:
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset item not found")

    if baseline_revision_id is not None and baseline_revision_id != dm.accepted_revision_id:
        raise WorkflowError(409, WorkflowErrorCode.DRAFT_VERSION_CONFLICT, "The accepted answer changed. Reload before editing")
    key = DraftKey(workspace_id=workspace_id, module=DraftModule.DATASET,
                   entity_id=f"{ds.id}:{dm.source_item_id}", baseline_ref=str(dm.accepted_revision_id))
    previous = load_draft(db, key)
    if (previous and not previous.is_closed and expected_version == previous.version
            and canonical_json_sha256(previous.payload) == canonical_json_sha256(payload)):
        # An unchanged save keeps the original author and any return decision.
        db.commit()
        return previous
    if previous and previous.is_closed and expected_version == 0:
        # 1.0.0 closed the working draft on publication even when its baseline stayed the same.
        head = db.get(DraftHead, previous.draft_id)
        if head is not None and not db.scalar(select(DraftVersion.id).where(
            DraftVersion.draft_id == head.id, DraftVersion.request_id == request_id,
        )):
            head.is_closed = False
            expected_version = previous.version
    snap = save_draft(
        db, key=key,
        payload=payload,
        expected_version=expected_version,
        actor_user_id=user_id,
        request_id=request_id,
    )
    db.commit()
    return snap
