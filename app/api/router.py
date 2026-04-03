from fastapi import APIRouter

from app.api.health import router as health_router
# from .test_http import router as test_router
# from app.api.test_bitrix import router as test_bitrix_router


api_router = APIRouter()

api_router.include_router(health_router)
# api_router.include_router(test_router)
# api_router.include_router(test_bitrix_router)

