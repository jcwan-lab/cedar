from fastapi import APIRouter

from apps.api.routers.jobs.jobs import router as jobs_router

router = APIRouter()
router.include_router(jobs_router)
