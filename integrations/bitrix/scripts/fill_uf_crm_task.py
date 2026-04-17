import asyncio
import httpx
import asyncpg
import os
from dotenv import load_dotenv

load_dotenv()

BITRIX_BASE_URL = os.getenv("BITRIX_BASE_URL")
BITRIX_WEBHOOK = os.getenv("BITRIX_WEBHOOK")

DB_DSN = f"postgresql://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}@" \
         f"{os.getenv('DB_HOST')}:{os.getenv('DB_PORT')}/{os.getenv('DB_NAME')}"

BITRIX_URL = f"{BITRIX_BASE_URL}/{BITRIX_WEBHOOK}/tasks.task.get.json"


async def fetch_task(client, task_id):
    try:
        resp = await client.get(
            BITRIX_URL,
            params={
                "taskId": task_id,
                "select[]": "UF_CRM_TASK"
            },
            timeout=10
        )

        data = resp.json()
        task = data.get("result", {}).get("task")

        if not task:
            return task_id, None

        return task_id, task.get("ufCrmTask")

    except Exception as e:
        print(f"Ошибка {task_id}: {e}")
        return task_id, None


async def main():
    conn = await asyncpg.connect(DB_DSN)

    rows = await conn.fetch("SELECT bitrix_id FROM raw_tasks")

    async with httpx.AsyncClient() as client:
        for i in range(0, len(rows), 5):
            batch = rows[i:i+5]

            tasks = [
                fetch_task(client, row["bitrix_id"])
                for row in batch
            ]

            results = await asyncio.gather(*tasks)

            for task_id, uf in results:
                if uf:
                    await conn.execute(
                        """
                        UPDATE raw_tasks
                        SET uf_crm_task = $1
                        WHERE bitrix_id = $2
                        """,
                        uf,
                        task_id
                    )

            print(f"Обработано: {i + len(batch)} / {len(rows)}")

            await asyncio.sleep(1)

    await conn.close()


if __name__ == "__main__":
    asyncio.run(main())