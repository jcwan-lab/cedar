from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.workflow import (
    WorkflowOptions,
    StepAssignment,
    ActiveTimeSummaryResponse,
    AssignAttemptRequest,
    BatchStepResponse,
    CancelWorkItemRequest,
    ClaimNextRequest,
    ClaimNextResponse,
    ConfigureBatchStepsRequest,
    DraftSnapshotResponse,
    ImportBatchSamplesRequest,
    MyClaimedTaskResponse,
    MyTaskProjectResponse,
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
    UpdateBatchStepRequest,
    WorkItemSummaryResponse,
)
from apps.api.services.access import (
    AuthenticatedContext,
    assert_workspace_admin,
    assert_workspace_member,
    assert_workspace_module_access,
)
from apps.api.services.templates import workflow_options
from apps.api.services.workflow.setup import set_batch_reviewers
from apps.api.services.workflow import (
    assign_attempt,
    cancel_work_item,
    claim_next,
    configure_batch_steps,
    export_batch_accepted_jsonl,
    get_attempt_active_time,
    import_batch_samples,
    list_batch_steps,
    list_my_claimed_tasks,
    list_my_task_projects,
    open_reserved_attempt,
    release_remaining,
    renew_attempt_lease,
    report_active_time,
    save_attempt_draft,
    skip_attempt,
    submit_annotation,
    submit_review_decision,
    update_batch_step,
)

from apps.api.services.workflow.management import (
    export_batch_source_data_zip,
    export_project_source_data_zip,
)

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["workflow"])


@router.get("/workflow/options", response_model=WorkflowOptions)
def get_workflow_options(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WorkflowOptions:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return workflow_options(db, workspace_id)


@router.put("/batches/{batch_id}/dataset-reviewers", status_code=status.HTTP_204_NO_CONTENT)
def put_batch_reviewers(
    workspace_id: UUID,
    batch_id: UUID,
    payload: StepAssignment,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    assert_workspace_admin(db, auth.user.id, workspace_id)
    set_batch_reviewers(db, workspace_id, batch_id, payload)


@router.get("/tasks/projects", response_model=list[MyTaskProjectResponse])
def get_my_task_projects(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MyTaskProjectResponse]:
    """Default member capability: list projects this member participates in for annotating/reviewing."""
    assert_workspace_member(db, auth.user.id, workspace_id)
    return list_my_task_projects(db, workspace_id=workspace_id, user_id=auth.user.id)


@router.get("/tasks/claimed", response_model=list[MyClaimedTaskResponse])
def get_my_claimed_tasks(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MyClaimedTaskResponse]:
    """List all active in-progress leases and unexpired reservations currently held by this member."""
    assert_workspace_member(db, auth.user.id, workspace_id)
    return list_my_claimed_tasks(db, workspace_id=workspace_id, user_id=auth.user.id)


@router.get("/batches/{batch_id}/export-accepted")
def get_batch_accepted_export(
    workspace_id: UUID,
    batch_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    filename, content = export_batch_accepted_jsonl(db, workspace_id=workspace_id, batch_id=batch_id)
    return Response(
        content=content,
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/source-data")
def get_project_source_data_download(
    workspace_id: UUID,
    project_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    filename, zip_bytes = export_project_source_data_zip(db, workspace_id=workspace_id, project_id=project_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/batches/{batch_id}/source-data")
def get_batch_source_data_download(
    workspace_id: UUID,
    batch_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    filename, zip_bytes = export_batch_source_data_zip(db, workspace_id=workspace_id, batch_id=batch_id)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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


@router.patch("/batches/{batch_id}/steps/{step_id}", response_model=BatchStepResponse)
def patch_batch_step(
    workspace_id: UUID,
    batch_id: UUID,
    step_id: UUID,
    payload: UpdateBatchStepRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BatchStepResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.PROJECTS)
    return update_batch_step(
        db,
        workspace_id=workspace_id,
        batch_id=batch_id,
        step_id=step_id,
        assignment=payload.assignment,
        claim_mode=payload.claim_mode,
        max_reserved_per_user=payload.max_reserved_per_user,
        lease_seconds=payload.lease_seconds,
        reservation_seconds=payload.reservation_seconds,
        allow_self_review=payload.allow_self_review,
    )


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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
    return open_reserved_attempt(db, workspace_id=workspace_id, attempt_id=payload.attempt_id, user_id=auth.user.id)


@router.post("/batches/{batch_id}/claims/release-remaining")
def post_release_remaining(
    workspace_id: UUID,
    batch_id: UUID,
    payload: ReleaseRemainingRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int]:
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
    assert_workspace_member(db, auth.user.id, workspace_id)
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
