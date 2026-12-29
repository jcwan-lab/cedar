from fastapi import APIRouter

from apps.api.routers.access import router as access_router
from apps.api.routers.datasets import router as datasets_router
from apps.api.routers.dialogue import router as dialogue_router
from apps.api.routers.evaluations import router as evaluations_router
from apps.api.routers.jobs import router as jobs_router
from apps.api.routers.navigator import router as navigator_router
from apps.api.routers.projects import router as projects_router
from apps.api.routers.storage import router as storage_router
from apps.api.routers.system import router as system_router
from apps.api.routers.templates import router as templates_router

api_router = APIRouter(prefix="/api")
api_router.include_router(system_router)
api_router.include_router(access_router)
api_router.include_router(templates_router)
api_router.include_router(projects_router)
api_router.include_router(dialogue_router)
api_router.include_router(datasets_router)
api_router.include_router(evaluations_router)
api_router.include_router(storage_router)
api_router.include_router(jobs_router)
api_router.include_router(navigator_router)
