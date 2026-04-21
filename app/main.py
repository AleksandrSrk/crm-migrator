import logging
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.db import init_db

app = FastAPI(
    title="CRM Migrator API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Виджет amoCRM вызывает API из браузера (origin *.amocrm.ru).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.on_event("startup")
async def on_startup():
    await init_db()


@app.get("/")
def root():
    return {"service": "crm-migrator", "status": "running"}


@app.head("/")
def root_head():
    # amo/ngrok проверки часто шлют HEAD; 405 ломал бы «зависшую» установку виджета
    return Response(status_code=200)