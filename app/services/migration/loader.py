import asyncio

from app.services.bitrix.service import BitrixService
from app.core.db import AsyncSessionLocal
from app.models.db.raw_company import RawCompany
from app.models.db.raw_contact import RawContact


async def load_companies():
    service = BitrixService()

    async with AsyncSessionLocal() as session:
        async for company in service.iter_companies():
            obj = RawCompany(
                bitrix_id=int(company["ID"]),
                data=company
            )
            session.add(obj)

        await session.commit()


async def load_contacts():
    service = BitrixService()

    async with AsyncSessionLocal() as session:
        async for contact in service.iter_contacts():
            obj = RawContact(
                bitrix_id=int(contact["ID"]),
                data=contact
            )
            session.add(obj)

        await session.commit()


async def main():
    print("🔄 Загружаем компании...")
    await load_companies()
    print("✅ Компании загружены")

    print("🔄 Загружаем контакты...")
    await load_contacts()
    print("✅ Контакты загружены")


if __name__ == "__main__":
    asyncio.run(main())