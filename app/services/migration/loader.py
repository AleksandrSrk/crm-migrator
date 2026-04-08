import asyncio
import json
import logging

# =========================
# LOGGING
# =========================

# чистим старые логгеры
for handler in logging.root.handlers[:]:
    logging.root.removeHandler(handler)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler("migration.log", encoding="utf-8"),
    ],
)

# 💀 убиваем SQL полностью
sql_logger = logging.getLogger("sqlalchemy.engine")
sql_logger.setLevel(logging.CRITICAL)
sql_logger.handlers = []
sql_logger.propagate = False

logger = logging.getLogger()

# =========================
# IMPORTS
# =========================

from sqlalchemy import text
from app.services.bitrix.client import BitrixClient
from app.core.db import AsyncSessionLocal

# =========================
# MAIN LOGIC
# =========================

async def load_tasks_and_comments():
    logger.info("LOAD TASKS STARTED")

    client = BitrixClient()

    total_tasks = 0
    total_comments = 0

    start_time = asyncio.get_event_loop().time()
    BATCH_SIZE = 5

    async with AsyncSessionLocal() as session:
        print("🚀 Загружаем задачи...")

        batch = []

        async for task in client.iter_tasks():
            batch.append(task)

            if len(batch) >= BATCH_SIZE:
                comments = await process_batch(batch, session, client)

                total_tasks += len(batch)
                total_comments += comments

                print_progress(total_tasks, total_comments, start_time)

                batch = []

        # остаток
        if batch:
            comments = await process_batch(batch, session, client)

            total_tasks += len(batch)
            total_comments += comments

            print_progress(total_tasks, total_comments, start_time)

        await session.commit()

    print("\n✅ ГОТОВО")
    print(f"Задачи: {total_tasks}")
    print(f"Комментарии: {total_comments}")


async def process_batch(batch, session, client):
    tasks_ids = [int(t["id"]) for t in batch]

    # =========================
    # 🔴 ДОГРУЖАЕМ ПОЛНЫЕ ЗАДАЧИ
    # =========================
    full_tasks = await asyncio.gather(
        *[client.get_task(task_id) for task_id in tasks_ids],
        return_exceptions=True
    )

    # --- сохраняем ПОЛНЫЕ задачи ---
    for task_data in full_tasks:
        
        if isinstance(task_data, Exception):
            continue
        

        result = task_data.get("result", {})

        # 🔥 универсально достаем задачу
        task = None

        if "task" in result:
            task = result["task"]
        elif "tasks" in result and result["tasks"]:
            task = result["tasks"][0]

        if not task:
            continue

        # 🔥 DEBUG (временно)
        if "ufCrmTask" in task or "UF_CRM_TASK" in task:
            print("✅ FOUND UF:", task.get("ufCrmTask") or task.get("UF_CRM_TASK"))

        await session.execute(
            text("""
                INSERT INTO raw_tasks (bitrix_id, data)
                VALUES (:bitrix_id, :data)
                ON CONFLICT (bitrix_id) DO UPDATE SET
                    data = EXCLUDED.data
            """),
            {
                "bitrix_id": int(task["id"]),
                "data": json.dumps(task)
            }
        )

    # =========================
    # КОММЕНТЫ
    # =========================
    coroutines = [
        client.get_task_comments(task_id)
        for task_id in tasks_ids
    ]

    results = await asyncio.gather(*coroutines, return_exceptions=True)

    batch_comments = 0

    for task_id, comments in zip(tasks_ids, results):
        if isinstance(comments, Exception):
            logger.error(f"TASK {task_id} error: {comments}")
            continue

        comment_list = comments.get("result", [])
        batch_comments += len(comment_list)

        for comment in comment_list:
            await session.execute(
                text("""
                    INSERT INTO raw_task_comments (task_id, data)
                    VALUES (:task_id, :data)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "task_id": task_id,
                    "data": json.dumps(comment)
                }
            )

    await session.commit()

    return batch_comments

    # =========================
    # КОММЕНТЫ (как было)
    # =========================
    coroutines = [
        client.get_task_comments(task_id)
        for task_id in tasks_ids
    ]

    results = await asyncio.gather(*coroutines, return_exceptions=True)

    batch_comments = 0

    for task_id, comments in zip(tasks_ids, results):
        if isinstance(comments, Exception):
            logger.error(f"TASK {task_id} error: {comments}")
            continue

        comment_list = comments.get("result", [])
        batch_comments += len(comment_list)

        logger.info(f"TASK {task_id} | comments={len(comment_list)}")

        for comment in comment_list:
            await session.execute(
                text("""
                    INSERT INTO raw_task_comments (task_id, data)
                    VALUES (:task_id, :data)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "task_id": task_id,
                    "data": json.dumps(comment)
                }
            )

    await session.commit()

    return batch_comments


def print_progress(total_tasks, total_comments, start_time):
    elapsed = asyncio.get_event_loop().time() - start_time
    speed = total_tasks / elapsed if elapsed > 0 else 0

    print(
        f"🚀 {total_tasks} задач | "
        f"{total_comments} комментариев | "
        f"{round(elapsed,1)} сек | "
        f"{round(speed,1)} задач/сек"
    )
async def load_activities():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import json

    client = BitrixClient()

    async with AsyncSessionLocal() as session:
        async for activity in client.iter_activities():
            await session.execute(
                text("""
                    INSERT INTO raw_activities (bitrix_id, data)
                    VALUES (:bitrix_id, :data)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "bitrix_id": int(activity["ID"]),
                    "data": json.dumps(activity)
                }
            )

        await session.commit()

# =========================
# ENTRYPOINT
# =========================

async def load_deals():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import json

    client = BitrixClient()

    async with AsyncSessionLocal() as session:
        async for deal in client.iter_deals():
            await session.execute(
                text("""
                    INSERT INTO raw_deals (bitrix_id, data)
                    VALUES (:bitrix_id, :data)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "bitrix_id": int(deal["ID"]),
                    "data": json.dumps(deal)
                }
            )

        await session.commit()

async def load_contacts():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import json
    import asyncio

    client = BitrixClient()

    total = 0
    BATCH_SIZE = 5
    batch = []

    async with AsyncSessionLocal() as session:
        async for contact in client.iter_contacts():
            # if total >= 50:
            #     break
            batch.append(int(contact["ID"]))
            

            if len(batch) >= BATCH_SIZE:
                await process_contacts_batch(batch, session, client)
                total += len(batch)
                print(f"✅ contacts loaded: {total}")
                batch = []

        if batch:
            await process_contacts_batch(batch, session, client)
            total += len(batch)

        await session.commit()

    print(f"🎉 TOTAL CONTACTS: {total}")


async def process_contacts_batch(batch, session, client):
    import json
    from sqlalchemy import text

    results = await asyncio.gather(
        *[client.get_contact(cid) for cid in batch],
        return_exceptions=True
    )

    for contact_data in results:
        if isinstance(contact_data, Exception):
            continue

        data = contact_data.get("result")
        if not data:
            continue
        print("DEBUG CONTACT:", contact_data)

        await session.execute(
            text("""
                INSERT INTO raw_contacts (bitrix_id, data)
                VALUES (:bitrix_id, :data)
                ON CONFLICT (bitrix_id) DO UPDATE SET
                    data = EXCLUDED.data
            """),
            {
                "bitrix_id": int(data["ID"]),
                "data": json.dumps(data)
            }
        )

async def load_companies():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import json
    import asyncio

    client = BitrixClient()

    total = 0
    BATCH_SIZE = 5
    batch = []

    async with AsyncSessionLocal() as session:
        async for company in client.iter_companies():
            # if total >= 20:
            #     break
            batch.append(int(company["ID"]))

            if len(batch) >= BATCH_SIZE:
                await process_companies_batch(batch, session, client)
                total += len(batch)
                print(f"🏢 companies loaded: {total}")
                batch = []

        if batch:
            await process_companies_batch(batch, session, client)
            total += len(batch)

        await session.commit()

    print(f"🎉 TOTAL COMPANIES: {total}")


async def process_companies_batch(batch, session, client):
    
    import json
    from sqlalchemy import text
    import asyncio
    print(f"📦 START BATCH: {batch}")

    companies = await asyncio.gather(
        *[client.get_company(cid) for cid in batch],
        return_exceptions=True
    )

    for cid, company_data in zip(batch, companies):

        # 🔴 логируем ошибки
        if isinstance(company_data, Exception):
            print(f"❌ ERROR company {cid}: {company_data}")
            continue

        data = company_data.get("result")

        # 🔴 защита от пустых данных
        if not data or "ID" not in data:
            print(f"⚠️ EMPTY company {cid}")
            continue

        await session.execute(
            text("""
                INSERT INTO raw_companies (bitrix_id, data)
                VALUES (:bitrix_id, :data)
                ON CONFLICT (bitrix_id) DO UPDATE SET
                    data = EXCLUDED.data
            """),
            {
                "bitrix_id": int(data["ID"]),
                "data": json.dumps(data)
            }
        )

    # 🔥 КЛЮЧЕВОЕ
    print(f"💾 COMMIT BATCH: {len(batch)}")
    await session.commit()
    print(f"✅ DONE BATCH")

    # сначала собираем ID
    # valid_companies = [
    #     c.get("result")
    #     for c in companies
    #     if not isinstance(c, Exception) and c.get("result")
    # ]

    # company_ids = [int(c["ID"]) for c in valid_companies]

    # # параллельно получаем requisites
    # semaphore = asyncio.Semaphore(5)

    # async def safe_get_requisites(cid):
    #     async with semaphore:
    #         return await client.get_requisites(cid)

    # requisites_list = await asyncio.gather(
    #     [safe_get_requisites(cid) for cid in company_ids],
    #     return_exceptions=True
    # )

    # # теперь собираем
    # for data, req_resp in zip(valid_companies, requisites_list):
    #     if isinstance(req_resp, Exception):
    #         requisites = []
    #     else:
    #         requisites = req_resp.get("result", [])

    #     data["REQUISITES"] = requisites

    #     await session.execute(
    #         text("""
    #             INSERT INTO raw_companies (bitrix_id, data)
    #             VALUES (:bitrix_id, :data)
    #             ON CONFLICT (bitrix_id) DO UPDATE SET
    #                 data = EXCLUDED.data
    #         """),
    #         {
    #             "bitrix_id": int(data["ID"]),
    #             "data": json.dumps(data)
    #         }
    #     )



async def load_requisites():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import asyncio
    import json

    client = BitrixClient()

    BATCH_SIZE = 5
    total = 0

    async with AsyncSessionLocal() as session:
        # берем все компании из БД
        result = await session.execute(
            text("SELECT bitrix_id FROM raw_companies")
        )
        company_ids = [row[0] for row in result.fetchall()]

        batch = []

        for cid in company_ids:
            batch.append(cid)

            if len(batch) >= BATCH_SIZE:
                await process_requisites_batch(batch, session, client)
                total += len(batch)
                print(f"📄 requisites loaded: {total}")
                batch = []

        if batch:
            await process_requisites_batch(batch, session, client)
            total += len(batch)

        await session.commit()

    print(f"🎉 TOTAL REQUISITES PROCESSED: {total}")

async def process_requisites_batch(batch, session, client):
    import asyncio
    import json
    from sqlalchemy import text

    results = await asyncio.gather(
        *[client.get_requisites(cid) for cid in batch],
        return_exceptions=True
    )

    for cid, resp in zip(batch, results):
        if isinstance(resp, Exception):
            continue

        requisites = resp.get("result", [])

        # обновляем JSON компании
        await session.execute(
            text("""
                UPDATE raw_companies
                SET data = jsonb_set(
                    data,
                    '{REQUISITES}',
                    (:requisites)::jsonb,
                    true
                )
                WHERE bitrix_id = :cid
            """),
            {
                "cid": cid,
                "requisites": json.dumps(requisites) if requisites else "[]"
            }
        )

async def load_contact_company_links():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import asyncio

    client = BitrixClient()

    BATCH_SIZE = 5
    total = 0

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT bitrix_id FROM raw_companies")
        )
        company_ids = [row[0] for row in result.fetchall()]

        batch = []

        for cid in company_ids:
            batch.append(cid)

            if len(batch) >= BATCH_SIZE:
                await process_links_batch(batch, session, client)
                total += len(batch)
                print(f"🔗 links processed: {total}")
                batch = []

        if batch:
            await process_links_batch(batch, session, client)

        await session.commit()

    print("🎉 LINKS DONE")

async def process_links_batch(batch, session, client):
    from sqlalchemy import text
    import asyncio

    results = await asyncio.gather(
        *[client.get_company_contacts(cid) for cid in batch],
        return_exceptions=True
    )

    for cid, resp in zip(batch, results):

        if isinstance(resp, Exception):
            print(f"❌ ERROR company {cid}: {resp}")
            continue

        items = resp.get("result", [])

        for item in items:
            contact_id = item.get("CONTACT_ID")
            is_primary = item.get("IS_PRIMARY") == "Y"

            await session.execute(
                text("""
                    INSERT INTO contact_company_links (contact_id, company_id, is_primary)
                    VALUES (:contact_id, :company_id, :is_primary)
                """),
                {
                    "contact_id": int(contact_id),
                    "company_id": int(cid),
                    "is_primary": is_primary
                }
            )

async def fill_task_ids():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import asyncio

    client = BitrixClient()
    BATCH_SIZE = 5

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT bitrix_id FROM raw_tasks WHERE task_id IS NULL")
        )
        task_ids = [row[0] for row in result.fetchall()]

        total = 0
        batch = []

        for tid in task_ids:
            batch.append(tid)

            if len(batch) >= BATCH_SIZE:
                await process_task_id_batch(batch, session, client)
                total += len(batch)
                print(f"🔧 task_id filled: {total}")
                batch = []

        if batch:
            await process_task_id_batch(batch, session, client)

        await session.commit()

    print("🎉 TASK_ID FILL DONE")


async def process_task_id_batch(batch, session, client):
    import asyncio
    from sqlalchemy import text

    results = await asyncio.gather(
        *[client.get_task(tid) for tid in batch],
        return_exceptions=True
    )

    updated = 0

    for tid, resp in zip(batch, results):
        try:
            if isinstance(resp, Exception):
                print(f"❌ ERROR for {tid}: {resp}")
                continue

            task = resp.get("result", {}).get("task")
            if not task:
                print(f"⚠️ NO TASK in response for {tid}")
                continue

            internal_id = task.get("id")
            if not internal_id:
                print(f"⚠️ NO INTERNAL ID for {tid}")
                continue

            tid_int = int(tid)
            internal_id_int = int(internal_id)

            result = await session.execute(
                text("""
                    UPDATE raw_tasks
                    SET task_id = :task_id
                    WHERE bitrix_id = :tid
                """),
                {
                    "task_id": internal_id_int,
                    "tid": tid_int
                }
            )

            if result.rowcount == 0:
                print(f"🚨 NOT UPDATED: {tid_int}")
            else:
                updated += 1

        except Exception as e:
            print(f"🔥 FAIL {tid}: {e}")

    # 👇 КРИТИЧНО
    await session.commit()
    print(f"💾 COMMIT OK | updated: {updated}")

async def main():
    print("START LOAD TASKS")
    # await load_tasks_and_comments()
    # await load_contacts()
    # await load_companies()
    # await load_requisites()
    # await load_contact_company_links()
    await fill_task_ids()
    print("DONE")


if __name__ == "__main__":
    asyncio.run(main())