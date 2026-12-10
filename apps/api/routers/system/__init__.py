from fastapi import APIRouter

from apps.api.routers.system.health import router as health_router

router = APIRouter()
router.include_router(health_router)
