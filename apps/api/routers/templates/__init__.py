from fastapi import APIRouter

from apps.api.routers.templates.templates import router as templates_router

router = APIRouter()
router.include_router(templates_router)
