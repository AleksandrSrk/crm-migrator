import logging
from typing import Any, Dict, Optional, AsyncGenerator, List

from app.core.http_client import BaseHTTPClient
from app.core.config import settings

logger = logging.getLogger(__name__)


class BitrixClient:
    """
    Клиент для работы с Bitrix24 REST API через webhook.
    Документация: https://training.bitrix24.com/rest_help/
    """

    def __init__(self):
        self.base_url = settings.BITRIX_BASE_URL.rstrip("/")
        self.webhook = settings.BITRIX_WEBHOOK.strip("/")

        self.http = BaseHTTPClient(
    base_url=f"{self.base_url}/{self.webhook}".rstrip("/")
    )

    async def close(self):
        await self.http.close()

    async def _call(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Универсальный вызов Bitrix API.
        method: crm.deal.list, crm.contact.list, user.get и т.д.
        """

        url = f"/{method}.json"

        logger.debug("Bitrix API call: %s params=%s", method, params)

        response = await self.http.request(
            method="GET",
            url=url,
            params=params or {},
        )

        if "error" in response:
            logger.error("Bitrix API error: %s", response)
            raise RuntimeError(f"Bitrix API error: {response}")

        return response

    async def _iter_list(
        self,
        method: str,
        select: Optional[List[str]] = None,
        filter: Optional[Dict[str, Any]] = None,
        batch_size: int = 50,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Универсальный итератор для всех list-методов Bitrix.
        """

        start = 0

        while True:
            payload = {
                "order[ID]": "ASC",
                "select[]": "*",
                # "filter": filter or {},
                "start": start,
            }

            data = await self._call(method, payload)
            result = data.get("result", [])

            if not result:
                break

            for item in result:
                yield item

            if "next" not in data:
                break

            start = data["next"]

    # ======================
    # PUBLIC ENTITY METHODS
    # ======================

    async def iter_deals(self, batch_size: int = 50):
        """
        Потоковая выгрузка всех сделок.
        """
        async for deal in self._iter_list(
            method="crm.deal.list",
            batch_size=batch_size,
        ):
            yield deal

    async def iter_contacts(self, batch_size: int = 50):
        """
        Потоковая выгрузка всех контактов.
        """
        async for contact in self._iter_list(
            method="crm.contact.list",
            batch_size=batch_size,
        ):
            yield contact

    async def iter_companies(self, batch_size: int = 50):
        """
        Потоковая выгрузка всех компаний.
        """
        async for company in self._iter_list(
            method="crm.company.list",
            batch_size=batch_size,
        ):
            yield company

    async def iter_users(self):
        """
        Выгрузка всех пользователей (без пагинации).
        """
        data = await self._call("user.get", {})
        for user in data.get("result", []):
            yield user
