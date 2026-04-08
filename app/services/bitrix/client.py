import logging
import asyncio
from typing import Any, Dict, Optional, AsyncGenerator

from app.core.http_client import BaseHTTPClient
from app.core.config import settings

logger = logging.getLogger(__name__)


class BitrixClient:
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

        url = f"/{method}.json"
        # print(f"🌐 CALL {method} | params={params}")

        for attempt in range(5):
            try:
                response = await self.http.request(
                
                    method="POST",
                    url=url,
                    data=params or {},
                )
                # print(f"📥 RESPONSE {method} | keys={list(response.keys())}")

                if "error" in response:
                    if response.get("error") == "QUERY_LIMIT_EXCEEDED":
                        logger.warning(f"RATE LIMIT {method}")
                        print(f"🚫 RATE LIMIT {method}")
                        await asyncio.sleep(3)
                        continue

                    raise RuntimeError(f"Bitrix API error: {response}")
                # print(f"✅ SUCCESS {method}")

                return response

            except Exception as e:
                print(f"❌ ERROR {method}: {e}")
                logger.error(f"request error {method}: {e}")
                await asyncio.sleep(2)

        return {"result": []}

    async def iter_tasks(self):
        start = 0

        while True:
            params = {
                "start": start,
                "select[]": ["*", "UF_*"]
            }

            data = await self._call("tasks.task.list", params)
            tasks = data.get("result", {}).get("tasks", [])

            if not tasks:
                break

            for task in tasks:
                yield task

            if "next" not in data:
                break

            start = data["next"]

    async def get_task_comments(self, task_id: int):
        for attempt in range(5):
            resp = await self._call(
                "task.commentitem.getlist",
                params={"TASKID": task_id}
            )

            if resp and "result" in resp:
                return resp

            await asyncio.sleep(0.3)

        return {"result": []}
    
    # async def get_task(self, task_id: int):
    #     return await self._call(
    #         "tasks.task.get",
    #         params={
    #             "taskId": task_id,
    #             "select[]": ["*", "UF_*"]
    #         }
    #     )
    async def get_task(self, task_id: int):
        print("DEBUG PARAMS:", {
            "taskId": task_id,
            "select[]": ["*", "UF_*"]
        })
        
        return await self._call(
            "tasks.task.get",
            params={
                "taskId": task_id,
                "select[]": ["*", "UF_*"]
            }
        )
    

    async def iter_activities(self):
        start = 0

        while True:
            params = {
                "start": start,
                "filter": {
                    "PROVIDER_ID": "CRM_TASKS_TASK"
                },
                "select[]": ["*"]
            }

            data = await self._call("crm.activity.list", params)

            items = data.get("result", [])

            if not items:
                break

            for item in items:
                yield item

            # ⚠️ ВАЖНО: используем next, а не руками считаем
            if "next" in data:
                start = data["next"]
            else:
                break

    async def iter_deals(self):
        start = 0

        while True:
            params = {
                "start": start,
                "select[]": ["*"]
            }

            data = await self._call("crm.deal.list", params)

            items = data.get("result", [])

            if not items:
                break

            for item in items:
                yield item

            if "next" in data:
                start = data["next"]
            else:
                break

    # =========================
# CONTACTS
# =========================

    async def iter_contacts(self):
        start = 0

        while True:
            params = {
                "start": start,
                "select[]": ["*"]
            }

            data = await self._call("crm.contact.list", params)
            items = data.get("result", [])

            if not items:
                break

            for item in items:
                yield item

            if "next" in data:
                start = data["next"]
            else:
                break


    async def get_contact(self, contact_id: int):
        return await self._call(
            "crm.contact.get",
            params={"id": contact_id}
        )


    # =========================
    # COMPANIES
    # =========================

    async def iter_companies(self):
        start = 0
        seen_starts = set()

        while True:
            print(f"➡️ REQUEST companies start={start}")

            params = {
                "start": start,
                "select[]": ["*"]
            }

            data = await self._call("crm.company.list", params)

            items = data.get("result", [])
            next_start = data.get("next")

            print(f"⬅️ RESPONSE count={len(items)} next={next_start}")

            if not items:
                print("⛔ NO ITEMS → STOP")
                break

            for item in items:
                yield item

            if not next_start:
                print("⛔ NO NEXT → STOP")
                break

            if next_start in seen_starts:
                print(f"🚫 LOOP DETECTED: {next_start}")
                break

            seen_starts.add(next_start)
            start = next_start


    async def get_company(self, company_id: int):
        return await self._call(
            "crm.company.get",
            params={"id": company_id}
        )


    # =========================
    # REQUISITES
    # =========================

    
    async def get_bank_details(self, company_id: int):
        return await self._call(
            "crm.requisite.bankdetail.list",
            params={
                "filter[ENTITY_ID]": company_id
            }
        )
    

    async def get_requisites(self, company_id: int):
        return await self._call(
            "crm.requisite.list",
            params={
                "filter[ENTITY_TYPE_ID]": 4,
                "filter[ENTITY_ID]": company_id
            }
        )
    
    async def get_company_contacts(self, company_id: int):
        return await self._call(
            "crm.company.contact.items.get",
            params={"id": company_id}
        )
    async def get_task(self, task_id: int):
        return await self._call(
            "tasks.task.get",
            params={"taskId": task_id}
        )