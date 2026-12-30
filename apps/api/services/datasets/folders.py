"""Dataset folder tree and inherited membership authorization (A2)."""

from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError, DatasetError, TemplateError
from apps.api.db.models.access import WorkspaceMember
from apps.api.db.models.datasets import DatasetFolder, DatasetFolderMember
from apps.api.db.models.templates import Template
from apps.api.enums.access import AccessErrorCode
from apps.api.enums.datasets import DatasetErrorCode
from apps.api.enums.templates import TemplateErrorCode, TemplateOwnership
from apps.api.schemas.datasets import DatasetFolderResponse


def _folder_ancestors(db: Session, workspace_id: UUID, folder: DatasetFolder) -> list[DatasetFolder]:
    """Return ancestor folders from root down to immediate parent."""
    ancestors: list[DatasetFolder] = []
    curr_parent_id = folder.parent_id
    visited: set[UUID] = {folder.id}
    while curr_parent_id is not None:
        if curr_parent_id in visited:
            break
        visited.add(curr_parent_id)
        parent = db.scalar(
            select(DatasetFolder).where(
                DatasetFolder.id == curr_parent_id,
                DatasetFolder.workspace_id == workspace_id,
            )
        )
        if parent is None:
            break
        ancestors.append(parent)
        curr_parent_id = parent.parent_id
    ancestors.reverse()
    return ancestors


def _folder_descendant_ids(db: Session, workspace_id: UUID, root_folder_id: UUID) -> set[UUID]:
    all_folders = list(
        db.execute(
            select(DatasetFolder.id, DatasetFolder.parent_id).where(DatasetFolder.workspace_id == workspace_id)
        ).all()
    )
    children_map: dict[UUID | None, list[UUID]] = {}
    for fid, pid in all_folders:
        children_map.setdefault(pid, []).append(fid)

    result: set[UUID] = set()
    stack = [root_folder_id]
    while stack:
        curr = stack.pop()
        for child_id in children_map.get(curr, ()):
            if child_id not in result:
                result.add(child_id)
                stack.append(child_id)
    return result


def _to_folder_response(
    db: Session,
    folder: DatasetFolder,
    auto_granted: list[UUID] | None = None,
) -> DatasetFolderResponse:
    members = list(
        db.scalars(
            select(DatasetFolderMember.user_id).where(DatasetFolderMember.folder_id == folder.id)
        ).all()
    )
    return DatasetFolderResponse(
        display_id=folder.display_id,
        id=folder.id,
        workspace_id=folder.workspace_id,
        parent_id=folder.parent_id,
        name=folder.name,
        description=folder.description,
        template_id=folder.template_id,
        member_user_ids=members,
        auto_granted_ancestor_ids=auto_granted or [],
    )


def _validate_folder_template(db: Session, workspace_id: UUID, template_id: UUID | None) -> UUID | None:
    if template_id is None:
        return None
    tpl = db.scalar(
        select(Template).where(
            Template.id == template_id,
            or_(Template.workspace_id == workspace_id, Template.ownership == TemplateOwnership.SYSTEM.value),
        )
    )
    if tpl is None:
        raise TemplateError(404, TemplateErrorCode.TEMPLATE_NOT_FOUND, "Template not found")
    return tpl.id


def create_folder(
    db: Session,
    workspace_id: UUID,
    name: str,
    parent_id: UUID | None = None,
    description: str = "",
    template_id: UUID | None = None,
) -> DatasetFolderResponse:
    parent: DatasetFolder | None = None
    if parent_id is not None:
        parent = db.scalar(
            select(DatasetFolder).where(
                DatasetFolder.id == parent_id,
                DatasetFolder.workspace_id == workspace_id,
            )
        )
        if parent is None:
            raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Parent folder not found")

    effective_template_id = template_id
    if effective_template_id is None and parent is not None and parent.template_id is not None:
        effective_template_id = parent.template_id
    if effective_template_id is None:
        fallback_tpl = db.scalar(
            select(Template.id)
            .where((Template.workspace_id == workspace_id) | (Template.workspace_id.is_(None)))
            .order_by(Template.workspace_id.is_(None).asc(), Template.created_at.asc())
            .limit(1)
        )
        effective_template_id = fallback_tpl

    validated_tpl = _validate_folder_template(db, workspace_id, effective_template_id)

    # New child folder starts with empty explicit members (access.md)
    folder = DatasetFolder(
        workspace_id=workspace_id,
        parent_id=parent_id,
        name=name.strip(),
        description=description.strip(),
        template_id=validated_tpl,
    )
    db.add(folder)
    db.commit()
    return _to_folder_response(db, folder)


def update_folder(
    db: Session,
    *,
    workspace_id: UUID,
    folder_id: UUID,
    name: str | None = None,
    description: str | None = None,
    template_id: UUID | None = None,
    clear_template: bool = False,
) -> DatasetFolderResponse:
    folder = db.scalar(
        select(DatasetFolder).where(
            DatasetFolder.id == folder_id,
            DatasetFolder.workspace_id == workspace_id,
        )
    )
    if folder is None:
        raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Dataset folder not found")

    if name is not None:
        folder.name = name.strip()
    if description is not None:
        folder.description = description.strip()
    if clear_template:
        folder.template_id = None
    elif template_id is not None:
        folder.template_id = _validate_folder_template(db, workspace_id, template_id)

    db.commit()
    return _to_folder_response(db, folder)


def grant_folder_member(
    db: Session,
    *,
    workspace_id: UUID,
    folder_id: UUID,
    target_user_id: UUID,
    actor_user_id: UUID,
) -> DatasetFolderResponse:
    """Grant folder access and atomically grant any missing ancestor folders."""
    folder = db.scalar(
        select(DatasetFolder).where(
            DatasetFolder.id == folder_id,
            DatasetFolder.workspace_id == workspace_id,
        )
    )
    if folder is None:
        raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Dataset folder not found")

    ws_member = db.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if ws_member is None:
        raise AccessError(404, AccessErrorCode.MEMBER_NOT_FOUND, "User is not a workspace member")

    ancestors = _folder_ancestors(db, workspace_id, folder)
    existing_fids = set(
        db.scalars(
            select(DatasetFolderMember.folder_id).where(
                DatasetFolderMember.workspace_id == workspace_id,
                DatasetFolderMember.user_id == target_user_id,
                DatasetFolderMember.folder_id.in_([a.id for a in ancestors] + [folder.id]),
            )
        ).all()
    )

    auto_granted: list[UUID] = []
    for anc in ancestors:
        if anc.id not in existing_fids:
            db.add(
                DatasetFolderMember(
                    workspace_id=workspace_id,
                    folder_id=anc.id,
                    user_id=target_user_id,
                    granted_by=actor_user_id,
                )
            )
            auto_granted.append(anc.id)

    if folder.id not in existing_fids:
        db.add(
            DatasetFolderMember(
                workspace_id=workspace_id,
                folder_id=folder.id,
                user_id=target_user_id,
                granted_by=actor_user_id,
            )
        )

    db.commit()
    return _to_folder_response(db, folder, auto_granted=auto_granted)


def revoke_folder_member(
    db: Session,
    *,
    workspace_id: UUID,
    folder_id: UUID,
    target_user_id: UUID,
) -> DatasetFolderResponse:
    """Remove member from folder and atomically revoke all descendant folder memberships."""
    folder = db.scalar(
        select(DatasetFolder).where(
            DatasetFolder.id == folder_id,
            DatasetFolder.workspace_id == workspace_id,
        )
    )
    if folder is None:
        raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Dataset folder not found")

    target_fids = _folder_descendant_ids(db, workspace_id, folder.id) | {folder.id}
    db.execute(
        delete(DatasetFolderMember).where(
            DatasetFolderMember.workspace_id == workspace_id,
            DatasetFolderMember.user_id == target_user_id,
            DatasetFolderMember.folder_id.in_(target_fids),
        )
    )
    db.commit()
    return _to_folder_response(db, folder)


def move_folder(
    db: Session,
    *,
    workspace_id: UUID,
    folder_id: UUID,
    new_parent_id: UUID | None,
) -> DatasetFolderResponse:
    folder = db.scalar(
        select(DatasetFolder).where(
            DatasetFolder.id == folder_id,
            DatasetFolder.workspace_id == workspace_id,
        )
    )
    if folder is None:
        raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Dataset folder not found")

    if new_parent_id is not None:
        if new_parent_id == folder.id or new_parent_id in _folder_descendant_ids(db, workspace_id, folder.id):
            raise DatasetError(409, DatasetErrorCode.FOLDER_CYCLE, "Cannot move folder into itself or a descendant")
        new_parent = db.scalar(
            select(DatasetFolder).where(
                DatasetFolder.id == new_parent_id,
                DatasetFolder.workspace_id == workspace_id,
            )
        )
        if new_parent is None:
            raise DatasetError(404, DatasetErrorCode.FOLDER_NOT_FOUND, "Target parent folder not found")

    folder.parent_id = new_parent_id
    db.commit()
    return _to_folder_response(db, folder)


def get_accessible_folder_ids(db: Session, workspace_id: UUID, user_id: UUID) -> set[UUID]:
    """Return folder IDs visible to user (requires membership on folder and every ancestor; admins see all)."""
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        return set()
    all_rows = list(
        db.execute(
            select(DatasetFolder.id, DatasetFolder.parent_id).where(DatasetFolder.workspace_id == workspace_id)
        ).all()
    )
    if member.is_workspace_admin:
        return {fid for fid, _ in all_rows}

    explicit_ids = set(
        db.scalars(
            select(DatasetFolderMember.folder_id).where(
                DatasetFolderMember.workspace_id == workspace_id,
                DatasetFolderMember.user_id == user_id,
            )
        ).all()
    )
    parent_map: dict[UUID, UUID | None] = {fid: pid for fid, pid in all_rows}

    accessible: set[UUID] = set()
    for fid in explicit_ids:
        curr: UUID | None = fid
        ok = True
        seen: set[UUID] = set()
        while curr is not None:
            if curr in seen or curr not in explicit_ids:
                ok = False
                break
            seen.add(curr)
            curr = parent_map.get(curr)
        if ok:
            accessible.add(fid)
    return accessible


def assert_folder_access(db: Session, workspace_id: UUID, user_id: UUID, folder_id: UUID) -> None:
    if folder_id not in get_accessible_folder_ids(db, workspace_id, user_id):
        raise DatasetError(404, DatasetErrorCode.DATASET_NOT_FOUND, "Dataset resource not found")


def list_accessible_folders(db: Session, workspace_id: UUID, user_id: UUID) -> list[DatasetFolderResponse]:
    visible_ids = get_accessible_folder_ids(db, workspace_id, user_id)
    if not visible_ids:
        return []
    folders = list(
        db.scalars(
            select(DatasetFolder)
            .where(DatasetFolder.id.in_(visible_ids))
            .order_by(DatasetFolder.created_at.asc())
        ).all()
    )
    return [_to_folder_response(db, f) for f in folders]
