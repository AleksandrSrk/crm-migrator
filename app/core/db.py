from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.core.config import settings
from app.models.db.base import Base  # ← ВАЖНО

# 🔥 собираем URL
DATABASE_URL = (
    f"postgresql+asyncpg://{settings.DB_USER}:"
    f"{settings.DB_PASSWORD}@{settings.DB_HOST}:"
    f"{settings.DB_PORT}/{settings.DB_NAME}"
)

print("🚀 DB CONNECT:", DATABASE_URL)

# 🔧 engine
engine = create_async_engine(
    DATABASE_URL,
    echo=True,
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