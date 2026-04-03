from fastapi import APIRouter

from app.services.bitrix import BitrixService

router = APIRouter(prefix="/test/bitrix", tags=["test-bitrix"])


@router.get("/deals")
async def test_get_deals():
    service = BitrixService()
    deals = []

    async for deal in service.iter_deals(limit=1):
        deals.append(deal)
        break

    return {
        "count": len(deals),
        "data": deals,
    }
