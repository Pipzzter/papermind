from fastapi import APIRouter

from .auth import router as auth_router
from .chat import router as chat_router
from .documents import router as documents_router
from .folders import router as folders_router
from .health import router as health_router
from .invites import router as invites_router
from .study import router as study_router
from .subjects import router as subjects_router
from .user import router as user_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(user_router, prefix="/users", tags=["users"])
api_router.include_router(subjects_router, prefix="/subjects", tags=["subjects"])
api_router.include_router(invites_router, prefix="", tags=["invites"])
api_router.include_router(documents_router, prefix="", tags=["documents"])
api_router.include_router(folders_router, prefix="", tags=["folders"])
api_router.include_router(chat_router, prefix="/chat", tags=["chat"])
api_router.include_router(study_router, prefix="/study", tags=["study"])
