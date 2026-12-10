from fastapi import APIRouter

from apps.api.routers.access.admin import router as admin_router
from apps.api.routers.access.auth import router as auth_router
from apps.api.routers.access.groups import router as groups_router
from apps.api.routers.access.workspaces import router as workspaces_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(admin_router)
router.include_router(workspaces_router)
router.include_router(groups_router)
