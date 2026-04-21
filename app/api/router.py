from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.amocrm_oauth import router as amocrm_oauth_router
from app.api.amocrm_webhook import router as amocrm_webhook_router
from app.api.widget import router as widget_router
# from .test_http import router as test_router
# from app.api.test_bitrix import router as test_bitrix_router


api_router = APIRouter()

api_router.include_router(health_router)
api_router.include_router(amocrm_oauth_router)
api_router.include_router(amocrm_webhook_router)
api_router.include_router(widget_router)
# api_router.include_router(test_router)
# api_router.include_router(test_bitrix_router)

