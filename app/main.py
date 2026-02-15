from fastapi import FastAPI
from app.api.health import router as health_router
from app.api.router import api_router


app = FastAPI(
    title="CRM Migrator API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.include_router(health_router)
app.include_router(api_router)


@app.get("/")
def root():
    return {"service": "crm-migrator", "status": "running"}
