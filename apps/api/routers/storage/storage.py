from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.core.errors import CedarError
from apps.api.core.storage import get_object_storage
from apps.api.db.session import get_db
from apps.api.services.access import AuthenticatedContext, assert_workspace_member

router = APIRouter(tags=["storage"])


@router.put("/workspaces/{workspace_id}/storage/objects/{object_key:path}")
async def put_workspace_object(
    workspace_id: UUID,
    object_key: str,
    request: Request,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    assert_workspace_member(db, auth.user.id, workspace_id)
    storage = get_object_storage()
    scoped_key = f"workspaces/{workspace_id}/{object_key.lstrip('/')}"
    raw_bytes = await request.body()
    content_type = request.headers.get("Content-Type", "application/octet-stream")
    meta = storage.put_object(scoped_key, raw_bytes, content_type=content_type)
    presigned = storage.presign_download(meta.key)
    return {
        "bucket": meta.bucket,
        "storage_key": meta.key,
        "sha256": meta.sha256,
        "size": meta.size,
        "content_type": meta.content_type,
        "download_url": presigned.url,
        "expires_at": presigned.expires_at.isoformat(),
    }


@router.get("/storage/signed/{bucket}/{object_key:path}")
def get_signed_object(
    bucket: str,
    object_key: str,
    exp: Annotated[int, Query()],
    sig: Annotated[str, Query()],
    download: bool = Query(default=False),
) -> Response:
    storage = get_object_storage()
    if bucket != storage.bucket or not storage.verify_presigned(bucket, object_key, exp, sig):
        raise CedarError(403, "storage.signature_invalid", "Signed URL is invalid or expired")
    data, meta = storage.get_object(object_key, bucket=bucket)
    headers: dict[str, str] = {}
    if download:
        safe_name = Path(object_key).name.replace('"', "") or "download"
        headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    return Response(content=data, media_type=meta.content_type, headers=headers)
