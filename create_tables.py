import asyncio

from app.core.db import engine
from app.models.db.base import Base

# ВАЖНО: импорт модели, иначе таблица не создастся
from app.models.db.raw_company import RawCompany
from app.models.db.raw_contact import RawContact


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


if __name__ == "__main__":
    asyncio.run(main())