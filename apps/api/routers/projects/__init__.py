from fastapi import APIRouter

from apps.api.routers.projects.projects import router as projects_router

router = APIRouter()
router.include_router(projects_router)
