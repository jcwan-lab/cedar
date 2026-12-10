from fastapi import APIRouter

from apps.api.routers.dialogue.dialogue import router as dialogue_router

router = APIRouter()
router.include_router(dialogue_router)
