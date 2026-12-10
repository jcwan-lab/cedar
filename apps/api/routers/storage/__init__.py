from fastapi import APIRouter

from apps.api.routers.storage.storage import router as storage_router

router = APIRouter()
router.include_router(storage_router)
