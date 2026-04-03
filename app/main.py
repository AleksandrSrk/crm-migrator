from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import settings

app = FastAPI(
    title="CRM Migrator API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

print("CONFIG:", settings.APP_NAME, settings.DEBUG)

app.include_router(api_router)


@app.get("/")
def root():
    return {"service": "crm-migrator", "status": "running"}
