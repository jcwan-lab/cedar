from fastapi import APIRouter

from apps.api.routers.datasets.datasets import router as datasets_router
from apps.api.routers.datasets.exports import router as exports_router
from apps.api.routers.datasets.folders import router as folders_router

router = APIRouter()
router.include_router(folders_router)
router.include_router(datasets_router)
router.include_router(exports_router)
