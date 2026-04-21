from typing import AsyncIterator, Dict, Any

from integrations.bitrix.client.client import BitrixClient


class BitrixService:
    """
    Бизнес-логика работы с Bitrix24.
    """

    def __init__(self):
        self.client = BitrixClient()

    async def iter_deals(self, limit: int = 100) -> AsyncIterator[Dict[str, Any]]:
        """
        Итерация по сделкам Bitrix.
        """
        count = 0

        async for deal in self.client.iter_deals():
            yield deal
            count += 1

            if count >= limit:
                break

    async def iter_companies(self):
        async for item in self.client.iter_companies():
            yield item

    async def iter_contacts(self):
        async for item in self.client.iter_contacts():
            yield item
