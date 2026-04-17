import psycopg2
import requests
import time
from datetime import datetime
from dotenv import load_dotenv
import os
import json

load_dotenv()

AMO_BASE = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

headers = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}

conn = psycopg2.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD")
)

cur = conn.cursor()


# =========================
# HELPERS
# =========================

def clean_text(text: str) -> str:
    if not text:
        return ""

    return (
        text
        .replace("\xa0", " ")
        .replace("\r", " ")
        .replace("\t", " ")
        .encode("utf-8", "ignore")
        .decode("utf-8")
    )[:5000]


def parse_timestamp(dt):
    if not dt:
        return int(time.time())
    try:
        return int(datetime.fromisoformat(dt.replace("Z", "+00:00")).timestamp())
    except:
        return int(time.time())


def extract_entities(uf):
    if not uf:
        return []

    if isinstance(uf, str):
        try:
            uf = json.loads(uf)
        except:
            return []

    result = []

    for item in uf:
        if not isinstance(item, str):
            continue

        if item.startswith("CO_"):
            result.append(("company", int(item.split("_")[1])))
        elif item.startswith("C_"):
            result.append(("contact", int(item.split("_")[1])))

    return result


# =========================
# LOAD ALL TASKS
# =========================

cur.execute("""
SELECT bitrix_id, data
FROM raw_tasks
""")

rows = cur.fetchall()

print(f"\nTOTAL TASKS: {len(rows)}\n")

created = 0
skipped = 0
errors = 0

url = f"{AMO_BASE}/api/v4/tasks"


for bitrix_id, data in rows:

    # защита от дублей
    cur.execute("SELECT 1 FROM task_mapping WHERE bitrix_id = %s", (bitrix_id,))
    if cur.fetchone():
        skipped += 1
        continue

    entities = extract_entities(data.get("ufCrmTask"))

    if not entities:
        skipped += 1
        continue

    entities = list(set(entities))
    entities = sorted(entities, key=lambda x: 0 if x[0] == "company" else 1)

    task_created = False

    for entity_type, entity_id in entities:

        if entity_type == "company":
            cur.execute("SELECT amo_id FROM company_mapping WHERE bitrix_id=%s", (entity_id,))
            amo_entity_type = "companies"
        else:
            cur.execute("SELECT amo_id FROM contact_mapping WHERE bitrix_id=%s", (entity_id,))
            amo_entity_type = "contacts"

        res = cur.fetchone()

        if not res:
            continue

        amo_entity_id = res[0]

        title = clean_text(data.get("title") or f"Task {bitrix_id}")
        description = clean_text(data.get("description") or "")

        created_at = parse_timestamp(data.get("createdDate"))
        deadline = parse_timestamp(data.get("deadline")) if data.get("deadline") else created_at

        # 💥 ВАЖНО: ВСЁ В TEXT
        full_text = f"[BITRIX_ID={bitrix_id}]\n{title}"

        if description:
            full_text += f"\n\n{description}"

        payload = [{
            "text": full_text,
            "complete_till": deadline,
            "entity_id": amo_entity_id,
            "entity_type": amo_entity_type
        }]

        try:
            r = requests.post(url, headers=headers, json=payload)

            if r.status_code not in (200, 201):
                print(f"ERROR {bitrix_id}: {r.status_code} {r.text}")
                errors += 1
                continue

            amo_task_id = r.json()["_embedded"]["tasks"][0]["id"]

            cur.execute("""
                INSERT INTO task_mapping (bitrix_id, amo_id, entity_type)
                VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
            """, (bitrix_id, amo_task_id, entity_type))

            created += 1
            task_created = True

            # batching commit
            if created % 50 == 0:
                conn.commit()

        except Exception as e:
            print(f"EXCEPTION {bitrix_id}: {e}")
            errors += 1

    if not task_created:
        skipped += 1

    if (created + skipped) % 50 == 0:
        print(f"processed: {created+skipped}, created: {created}, skipped: {skipped}, errors: {errors}")
        time.sleep(0.2)


conn.commit()

print("\n========== FINAL ==========")
print("created:", created)
print("skipped:", skipped)
print("errors:", errors)
print("===========================")