from fastapi import APIRouter

from apps.api.routers.evaluations.registry import router as registry_router
from apps.api.routers.evaluations.runs import router as runs_router
from apps.api.routers.evaluations.ws import router as ws_router

router = APIRouter()
router.include_router(registry_router)
router.include_router(runs_router)
router.include_router(ws_router)
