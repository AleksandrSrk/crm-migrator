from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import text

from app.core.config import settings
from app.models.db.base import Base  # ← ВАЖНО
import app.models.db  # noqa: F401  (register models)

# 🔥 собираем URL
DATABASE_URL = (
    f"postgresql+asyncpg://{settings.DB_USER}:"
    f"{settings.DB_PASSWORD}@{settings.DB_HOST}:"
    f"{settings.DB_PORT}/{settings.DB_NAME}"
)

# 🔧 engine
engine = create_async_engine(
    DATABASE_URL,
    echo=settings.DEBUG,
)

# 📦 сессии
AsyncSessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
)


# 🧱 инициализация БД
async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Lightweight migrations (we don't keep alembic versions in git).
        # Add widget_tasks.is_completed if missing.
        await conn.execute(
            text(
                """
                ALTER TABLE widget_tasks
                ADD COLUMN IF NOT EXISTS is_completed boolean NOT NULL DEFAULT false
                """
            )
        )