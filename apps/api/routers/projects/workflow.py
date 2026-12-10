from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.workflow import (
    ActiveTimeSummaryResponse,
    AssignAttemptRequest,
    BatchStepResponse,
    CancelWorkItemRequest,
    ClaimNextRequest,
    ClaimNextResponse,
    ConfigureBatchStepsRequest,
    DraftSnapshotResponse,
    ImportBatchSamplesRequest,
    OpenReservedRequest,
    ReleaseRemainingRequest,
    RenewLeaseRequest,
    ReportActivityRequest,
    ReportActivityResponse,
    ReviewDecisionRequest,
    SaveAttemptDraftRequest,
    SkipAttemptRequest,
    StepAttemptResponse,
    SubmissionResultResponse,
    SubmitAnnotationRequest,
    WorkItemSummaryResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.workflow import (
    assign_attempt,
    cancel_work_item,
    claim_next,
    configure_batch_steps,
    get_attempt_active_time,
    import_batch_samples,
    list_batch_steps,
    open_reserved_attempt,
    release_remaining,
    renew_attempt_lease,
    report_active_time,
    save_attempt_draft,
    skip_attempt,
    submit_annotation,
    submit_review_decision,
)

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["workflow"])


@router.post("/batches/{batch_id}/steps", response_model=list[BatchStepResponse], status_code=status.HTTP_201_CREATED)
def post_batch_steps(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ConfigureBatchStepsRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BatchStepResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return configure_batch_steps(db, workspace_id, batch_id, payload.steps)


@router.get("/batches/{batch_id}/steps", response_model=list[BatchStepResponse])
def get_batch_steps(
    workspace_id: UUID,
    batch_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BatchStepResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return list_batch_steps(db, workspace_id, batch_id)


@router.post(
    "/batches/{batch_id}/samples",
    response_model=list[WorkItemSummaryResponse],
    status_code=status.HTTP_201_CREATED,
)
def post_batch_samples(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ImportBatchSamplesRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WorkItemSummaryResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return import_batch_samples(db, workspace_id, batch_id, payload.samples)


@router.post("/batches/{batch_id}/claims/next", response_model=ClaimNextResponse)
def post_claim_next(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ClaimNextRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ClaimNextResponse | Response:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    result = claim_next(
        db,
        workspace_id=workspace_id,
        batch_id=batch_id,
        step_id=payload.step_id,
        user_id=auth.user.id,
        idempotency_key=payload.idempotency_key,
        count=payload.count,
    )
    if result is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return result


@router.post("/batches/{batch_id}/claims/open-reserved", response_model=StepAttemptResponse)
def post_open_reserved(
    workspace_id: UUID,
    batch_id: UUID,
    payload: OpenReservedRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StepAttemptResponse:
    _ = batch_id
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return open_reserved_attempt(db, workspace_id=workspace_id, attempt_id=payload.attempt_id, user_id=auth.user.id)


@router.post("/batches/{batch_id}/claims/release-remaining")
def post_release_remaining(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ReleaseRemainingRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    released = release_remaining(
        db,
        workspace_id=workspace_id,
        batch_id=batch_id,
        step_id=payload.step_id,
        user_id=auth.user.id,
    )
    return {"released": released}


@router.put("/attempts/{attempt_id}/draft", response_model=DraftSnapshotResponse)
def put_attempt_draft(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: SaveAttemptDraftRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> DraftSnapshotResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return save_attempt_draft(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
        payload=payload.payload,
        expected_version=payload.expected_version,
        request_id=payload.request_id,
    )


@router.post("/attempts/{attempt_id}/renew", response_model=StepAttemptResponse)
def post_renew_lease(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: RenewLeaseRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StepAttemptResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return renew_attempt_lease(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
    )


@router.post("/attempts/{attempt_id}/submit", response_model=SubmissionResultResponse)
def post_submit_annotation(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: SubmitAnnotationRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionResultResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return submit_annotation(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
        payload=payload.payload,
        expected_draft_version=payload.expected_draft_version,
        idempotency_key=payload.idempotency_key,
    )


@router.post("/attempts/{attempt_id}/review", response_model=SubmissionResultResponse)
def post_review_decision(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: ReviewDecisionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionResultResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return submit_review_decision(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
        approved=payload.approved,
        return_to_step_id=payload.return_to_step_id,
        return_reason=payload.return_reason,
        idempotency_key=payload.idempotency_key,
    )


@router.post("/attempts/{attempt_id}/assign", response_model=StepAttemptResponse)
def post_assign_attempt(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: AssignAttemptRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StepAttemptResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return assign_attempt(db, workspace_id=workspace_id, attempt_id=attempt_id, target_user_id=payload.user_id)


@router.post("/attempts/{attempt_id}/skip", response_model=StepAttemptResponse)
def post_skip_attempt(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: SkipAttemptRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StepAttemptResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return skip_attempt(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
        reason=payload.reason,
        cooldown_seconds=payload.cooldown_seconds,
    )


@router.post("/work-items/{work_item_id}/cancel")
def post_cancel_work_item(
    workspace_id: UUID,
    work_item_id: UUID,
    payload: CancelWorkItemRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    lifecycle = cancel_work_item(db, workspace_id=workspace_id, work_item_id=work_item_id, reason=payload.reason)
    return {"lifecycle": lifecycle.value}


@router.post("/attempts/{attempt_id}/activity", response_model=ReportActivityResponse)
def post_report_activity(
    workspace_id: UUID,
    attempt_id: UUID,
    payload: ReportActivityRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportActivityResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return report_active_time(
        db,
        workspace_id=workspace_id,
        attempt_id=attempt_id,
        user_id=auth.user.id,
        lease_generation=payload.lease_generation,
        event_seq=payload.event_seq,
        activity_type=payload.activity_type,
        duration_seconds=payload.duration_seconds,
        active_audio_progress=payload.active_audio_progress,
    )


@router.get("/attempts/{attempt_id}/active-time", response_model=ActiveTimeSummaryResponse)
def get_active_time(
    workspace_id: UUID,
    attempt_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ActiveTimeSummaryResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return get_attempt_active_time(db, workspace_id, attempt_id)
