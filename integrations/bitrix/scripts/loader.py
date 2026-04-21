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
from integrations.bitrix.client.client import BitrixClient
from app.core.db import AsyncSessionLocal

# =========================
# MAIN LOGIC
# =========================
def print_progress(total_tasks, total_comments, start_time):
    import asyncio

    elapsed = asyncio.get_event_loop().time() - start_time

    print(
        f"📊 tasks: {total_tasks} | comments: {total_comments} | time: {round(elapsed, 1)}s"
    )

async def load_tasks_and_comments():
    import asyncio
    client = BitrixClient()

    BATCH_SIZE = 20

    total_tasks = 0
    total_comments = 0

    start_time = asyncio.get_event_loop().time()

    async with AsyncSessionLocal() as session:
        print("🚀 Загружаем задачи...")

        batch = []

        async for task in client.iter_tasks():
            batch.append(task)

            if len(batch) >= BATCH_SIZE:
                try:
                    comments = await process_batch(batch, session, client)

                    total_tasks += len(batch)
                    total_comments += comments or 0

                    await session.commit()   # 🔥 КЛЮЧЕВОЕ

                    print_progress(total_tasks, total_comments, start_time)

                except Exception as e:
                    print(f"❌ BATCH ERROR: {e}")
                    await session.rollback()

                batch = []

        # остаток
        if batch:
            try:
                comments = await process_batch(batch, session, client)

                total_tasks += len(batch)
                total_comments += comments or 0

                await session.commit()   # 🔥 КЛЮЧЕВОЕ

                print_progress(total_tasks, total_comments, start_time)

            except Exception as e:
                print(f"❌ FINAL BATCH ERROR: {e}")
                await session.rollback()

    print("\n✅ ГОТОВО")
    print(f"Задачи: {total_tasks}")
    print(f"Комментарии: {total_comments}")


async def process_batch(batch, session, client):
    tasks_ids = [int(t["id"]) for t in batch]

    # =========================
    # 🔴 ДОГРУЖАЕМ ПОЛНЫЕ ЗАДАЧИ
    # =========================
    semaphore = asyncio.Semaphore(5)

    async def safe_get_task(task_id):
        async with semaphore:
            return await client.get_task(task_id)

    full_tasks = await asyncio.gather(
        *[safe_get_task(task_id) for task_id in tasks_ids],
        return_exceptions=True
    )

    tasks_without_chat = 0
    total_tasks_loaded = 0

    for task_data in full_tasks:

        if isinstance(task_data, Exception):
            logger.error(f"❌ TASK LOAD ERROR: {task_data}")
            continue

        result = task_data.get("result", {})

        task = None
        if "task" in result:
            task = result["task"]
        elif "tasks" in result and result["tasks"]:
            task = result["tasks"][0]

        if not task:
            logger.warning("⚠️ EMPTY TASK RESULT")
            continue

        chat_id = task.get("chatId")
        if not chat_id:
            tasks_without_chat += 1

        total_tasks_loaded += 1

        if total_tasks_loaded % 100 == 0:
            print(f"📊 задач загружено: {total_tasks_loaded} | без чата: {tasks_without_chat}")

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

    print(f"✅ ИТОГО задач: {total_tasks_loaded} | без chatId: {tasks_without_chat}")

    # =========================
    # КОММЕНТЫ (с защитой)
    # =========================

    semaphore = asyncio.Semaphore(3)

    async def safe_get_comments(task_id):
        async with semaphore:
            return await client.get_task_comments(task_id)

    results = await asyncio.gather(
        *[safe_get_comments(task_id) for task_id in tasks_ids],
        return_exceptions=True
    )

    batch_comments = 0
    failed_ids = []

    for task_id, comments in zip(tasks_ids, results):

        if isinstance(comments, Exception):
            failed_ids.append(task_id)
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

    # 🔁 RETRY
    if failed_ids:
        print(f"🔁 retry comments: {len(failed_ids)}")

        await asyncio.sleep(5)

        retry_results = await asyncio.gather(
            *[safe_get_comments(task_id) for task_id in failed_ids],
            return_exceptions=True
        )

        for task_id, comments in zip(failed_ids, retry_results):

            if isinstance(comments, Exception):
                print(f"❌ FINAL FAIL comments {task_id}")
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

    return batch_comments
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
    BATCH_SIZE = 20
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
    import asyncio

    semaphore = asyncio.Semaphore(5)

    async def safe_get_contact(cid):
        async with semaphore:
            return await client.get_contact(cid)

    results = await asyncio.gather(
        *[safe_get_contact(cid) for cid in batch],
        return_exceptions=True
    )

    failed_ids = []

    for cid, contact_data in zip(batch, results):

        if isinstance(contact_data, Exception):
            failed_ids.append(cid)
            continue

        data = contact_data.get("result")
        if not data:
            failed_ids.append(cid)
            continue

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

    # 🔁 RETRY НЕУДАЧНЫХ
    if failed_ids:
        print(f"🔁 retry contacts: {len(failed_ids)}")

        await asyncio.sleep(5)  # даём Bitrix "остыть"

        retry_results = await asyncio.gather(
            *[safe_get_contact(cid) for cid in failed_ids],
            return_exceptions=True
        )

        for cid, contact_data in zip(failed_ids, retry_results):

            if isinstance(contact_data, Exception):
                print(f"❌ FINAL FAIL contact {cid}")
                continue

            data = contact_data.get("result")
            if not data:
                continue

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
    BATCH_SIZE = 20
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

    semaphore = asyncio.Semaphore(5)  # 🔥 ограничение параллелизма

    async def safe_get_company(cid):
        async with semaphore:
            return await client.get_company(cid)

    companies = await asyncio.gather(
        *[safe_get_company(cid) for cid in batch],
        return_exceptions=True
    )

    print(f"📥 batch получен: {len(companies)} компаний")

    for cid, company_data in zip(batch, companies):

        if isinstance(company_data, Exception):
            print(f"❌ ERROR company {cid}: {company_data}")
            continue

        data = company_data.get("result")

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

    BATCH_SIZE = 10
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
                print(f"📦 batch requisites: {batch}")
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

    for cid in batch:

        for attempt in range(5):
            try:
                resp = await client.get_requisites(cid)

                if resp and "result" in resp:
                    requisites = resp.get("result", [])
                    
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
                            "requisites": json.dumps(requisites)
                        }
                    )

                    break  # успех → выходим

            except Exception as e:
                print(f"❌ requisites error {cid} attempt {attempt}: {e}")
                await asyncio.sleep(2 + attempt)

        else:
            print(f"🔥 FINAL FAIL requisites {cid}")

async def load_contact_company_links():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import asyncio

    client = BitrixClient()

    BATCH_SIZE = 20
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
                print(f"📦 batch requisites: {batch}")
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

    semaphore = asyncio.Semaphore(5)

    async def safe_get_links(cid):
        async with semaphore:
            return await client.get_company_contacts(cid)

    results = await asyncio.gather(
        *[safe_get_links(cid) for cid in batch],
        return_exceptions=True
    )

    failed_ids = []

    for cid, resp in zip(batch, results):

        if isinstance(resp, Exception):
            failed_ids.append(cid)
            continue

        items = resp.get("result", [])

        for item in items:
            contact_id = item.get("CONTACT_ID")
            is_primary = item.get("IS_PRIMARY") == "Y"

            await session.execute(
                text("""
                    INSERT INTO contact_company_links (contact_id, company_id, is_primary)
                    VALUES (:contact_id, :company_id, :is_primary)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "contact_id": int(contact_id),
                    "company_id": int(cid),
                    "is_primary": is_primary
                }
            )

    # 🔁 RETRY
    if failed_ids:
        print(f"🔁 retry links: {len(failed_ids)}")

        await asyncio.sleep(5)

        retry_results = await asyncio.gather(
            *[safe_get_links(cid) for cid in failed_ids],
            return_exceptions=True
        )

        for cid, resp in zip(failed_ids, retry_results):

            if isinstance(resp, Exception):
                print(f"❌ FINAL FAIL links {cid}")
                continue

            items = resp.get("result", [])

            for item in items:
                contact_id = item.get("CONTACT_ID")
                is_primary = item.get("IS_PRIMARY") == "Y"

                await session.execute(
                    text("""
                        INSERT INTO contact_company_links (contact_id, company_id, is_primary)
                        VALUES (:contact_id, :company_id, :is_primary)
                        ON CONFLICT DO NOTHING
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
    BATCH_SIZE = 20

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

async def load_timeline_comments():
    from sqlalchemy import text
    from app.core.db import AsyncSessionLocal
    from app.services.bitrix.client import BitrixClient
    import json
    import asyncio

    client = BitrixClient()

    BATCH_SIZE = 20
    total = 0

    async with AsyncSessionLocal() as session:

        # собираем компании
        result = await session.execute(
            text("SELECT bitrix_id FROM raw_companies")
        )
        company_ids = [row[0] for row in result.fetchall()]

        # собираем контакты
        result = await session.execute(
            text("SELECT bitrix_id FROM raw_contacts")
        )
        contact_ids = [row[0] for row in result.fetchall()]

        entities = [("company", cid) for cid in company_ids] + \
                   [("contact", cid) for cid in contact_ids]

        batch = []

        for entity in entities:
            batch.append(entity)

            if len(batch) >= BATCH_SIZE:
                await process_timeline_batch(batch, session, client)
                total += len(batch)
                print(f"💬 timeline processed: {total}")
                batch = []

        if batch:
            await process_timeline_batch(batch, session, client)
            total += len(batch)

        await session.commit()

    print(f"🎉 TOTAL TIMELINE COMMENTS PROCESSED: {total}")

# async def process_timeline_batch(batch, session, client):
#     import json
#     import asyncio
#     from sqlalchemy import text

#     results = await asyncio.gather(
#         *[
#             client.get_timeline_comments(entity_type, entity_id)
#             for entity_type, entity_id in batch
#         ],
#         return_exceptions=True
#     )

#     for (entity_type, entity_id), resp in zip(batch, results):

#         if isinstance(resp, Exception):
#             print(f"❌ ERROR {entity_type} {entity_id}: {resp}")
#             continue

#         items = resp.get("result", [])

#         for item in items:
#             await session.execute(
#                 text("""
#                     INSERT INTO raw_crm_timeline_comments (
#                         id,
#                         entity_type,
#                         entity_id,
#                         author_id,
#                         comment,
#                         created_at,
#                         raw
#                     )
#                     VALUES (
#                         :id,
#                         :entity_type,
#                         :entity_id,
#                         :author_id,
#                         :comment,
#                         :created_at,
#                         :raw
#                     )
#                     ON CONFLICT (id) DO NOTHING
#                 """),
#                 {
#                     "id": int(item["ID"]),
#                     "entity_type": item["ENTITY_TYPE"],
#                     "entity_id": item["ENTITY_ID"],
#                     "author_id": int(item["AUTHOR_ID"]),
#                     "comment": item.get("COMMENT"),
#                     "created_at": item.get("CREATED"),
#                     "raw": json.dumps(item)
#                 }
#             )

#     await session.commit()

async def process_timeline_batch(batch, session, client):
    import json
    import asyncio
    from sqlalchemy import text
    from datetime import datetime

    results = await asyncio.gather(
        *[
            client.get_timeline_comments(entity_type, entity_id)
            for entity_type, entity_id in batch
        ],
        return_exceptions=True
    )

    for (entity_type, entity_id), resp in zip(batch, results):

        if isinstance(resp, Exception):
            print(f"❌ ERROR {entity_type} {entity_id}: {resp}")
            continue

        items = resp.get("result", [])

        for item in items:
            # 🔥 НОРМАЛИЗАЦИЯ ДАТЫ
            created_raw = item.get("CREATED")

            created_at = None
            if created_raw:
                try:
                    created_at = datetime.fromisoformat(created_raw)
                except Exception as e:
                    print(f"⚠️ DATE PARSE ERROR: {created_raw} → {e}")
                    continue  # можно скипнуть кривые данные

            await session.execute(
                text("""
                    INSERT INTO raw_crm_timeline_comments (
                        id,
                        entity_type,
                        entity_id,
                        author_id,
                        comment,
                        created_at,
                        raw
                    )
                    VALUES (
                        :id,
                        :entity_type,
                        :entity_id,
                        :author_id,
                        :comment,
                        :created_at,
                        :raw
                    )
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": int(item["ID"]),
                    "entity_type": item["ENTITY_TYPE"],
                    "entity_id": item["ENTITY_ID"],
                    "author_id": int(item["AUTHOR_ID"]),
                    "comment": item.get("COMMENT"),
                    "created_at": created_at,
                    "raw": json.dumps(item)
                }
            )

    await session.commit()

# async def main():
#     print("START LOAD comments")
#     # await load_tasks_and_comments()
#     # await load_contacts()
#     # await load_companies()
#     # await load_requisites()
#     # await load_contact_company_links()
#     # await fill_task_ids()
#     await load_timeline_comments()
#     print("DONE")

async def main():
    print("🚀 LOAD REQUISITES ONLY")
    await load_requisites()
    print("✅ DONE")


if __name__ == "__main__":
    asyncio.run(main())