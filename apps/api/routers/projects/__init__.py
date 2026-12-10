from fastapi import APIRouter

from apps.api.routers.projects.projects import router as projects_router
from apps.api.routers.projects.roles import router as roles_router
from apps.api.routers.projects.workflow import router as workflow_router

router = APIRouter()
router.include_router(projects_router)
router.include_router(roles_router)
router.include_router(workflow_router)
