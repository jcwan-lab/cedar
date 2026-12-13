from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from apps.api.core.deps import get_current_auth
from apps.api.db.session import get_db
from apps.api.enums.access import ModuleKey
from apps.api.schemas.evaluation import (
    CreateEvaluationRunRequest,
    EvaluationCompareResponse,
    EvaluationReportResponse,
    EvaluationRunResponse,
)
from apps.api.services.access import AuthenticatedContext, assert_workspace_module_access
from apps.api.services.evaluation import (
    cancel_evaluation_run,
    compare_evaluation_runs,
    create_evaluation_run,
    export_localized_evaluation_report,
    get_evaluation_report,
    get_evaluation_run,
    list_evaluation_runs,
    rerun_evaluation,
)

router = APIRouter(prefix="/workspaces/{workspace_id}/evaluations", tags=["evaluations"])


@router.get("", response_model=list[EvaluationRunResponse])
def get_runs(
    workspace_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[EvaluationRunResponse]:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return list_evaluation_runs(db, workspace_id=workspace_id, user_id=auth.user.id)


@router.post("", response_model=EvaluationRunResponse, status_code=status.HTTP_201_CREATED)
def post_create_run(
    workspace_id: UUID,
    payload: CreateEvaluationRunRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationRunResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return create_evaluation_run(
        db,
        workspace_id=workspace_id,
        actor_user_id=auth.user.id,
        dataset_version_id=payload.dataset_version_id,
        model_version_id=payload.model_version_id,
        runner_version_id=payload.runner_version_id,
        inputs=payload.inputs,
    )


@router.get("/compare", response_model=EvaluationCompareResponse)
def get_compare_runs(
    workspace_id: UUID,
    left_run_id: Annotated[UUID, Query()],
    right_run_id: Annotated[UUID, Query()],
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationCompareResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return compare_evaluation_runs(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        left_run_id=left_run_id,
        right_run_id=right_run_id,
    )


@router.get("/{run_id}", response_model=EvaluationRunResponse)
def get_run_detail(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationRunResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return get_evaluation_run(db, workspace_id=workspace_id, user_id=auth.user.id, run_id=run_id)


@router.post("/{run_id}/rerun", response_model=EvaluationRunResponse)
def post_rerun(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationRunResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return rerun_evaluation(db, workspace_id=workspace_id, actor_user_id=auth.user.id, run_id=run_id)


@router.post("/{run_id}/cancel", response_model=EvaluationRunResponse)
def post_cancel(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> EvaluationRunResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return cancel_evaluation_run(db, workspace_id=workspace_id, actor_user_id=auth.user.id, run_id=run_id)


@router.get("/{run_id}/report", response_model=EvaluationReportResponse)
def get_run_report(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    attempt_id: UUID | None = None,
) -> EvaluationReportResponse:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    return get_evaluation_report(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        run_id=run_id,
        attempt_id=attempt_id,
    )


@router.get("/{run_id}/report/export")
def get_localized_report_export(
    workspace_id: UUID,
    run_id: UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    locale: str = Query(default="en"),
    format: Literal["json", "markdown"] = Query(default="json"),
    attempt_id: UUID | None = None,
) -> Any:
    assert_workspace_module_access(db, auth.user.id, workspace_id, ModuleKey.EVALUATIONS)
    exported = export_localized_evaluation_report(
        db,
        workspace_id=workspace_id,
        user_id=auth.user.id,
        run_id=run_id,
        locale=locale,
        export_format=format,
        attempt_id=attempt_id,
    )
    if format == "markdown":
        return Response(
            content=exported["markdown"],
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="cedar-eval-{run_id}-{exported["locale"]}.md"'
            },
        )
    return exported
