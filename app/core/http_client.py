import logging
from typing import Any, Optional, Dict

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class BaseHTTPClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            limits=httpx.Limits(
                max_connections=10,
                max_keepalive_connections=5,
            ),
        )

    async def close(self):
        await self.client.aclose()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def request(
        self,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """
        ВАЖНО:
        - Bitrix API требует form-data (data=), а не json=
        - params используем только для query
        """

        try:
            response = await self.client.request(
                method=method,
                url=url,
                params=params,
                data=data,  # 🔥 КЛЮЧЕВОЕ ИЗМЕНЕНИЕ
                headers=headers,
            )

            logger.debug(
                "HTTP %s %s -> %s",
                method,
                response.request.url,
                response.status_code,
            )

            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as exc:
            logger.error(
                "HTTP error %s %s -> %s | %s",
                method,
                exc.request.url,
                exc.response.status_code,
                exc.response.text,
            )
            raise

        except httpx.RequestError as exc:
            logger.error(
                "Request error %s %s -> %s",
                method,
                exc.request.url,
                str(exc),
            )
            raise