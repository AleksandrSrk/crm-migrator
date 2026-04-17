import psycopg2
import requests
import os
import time
from dotenv import load_dotenv
from datetime import datetime

# =========================
# CONFIG
# =========================
load_dotenv()

AMO_BASE = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

HEADERS = {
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
        .replace("<br>", "\n")
        .encode("utf-8", "ignore")
        .decode("utf-8")
    )[:5000]


def parse_ts(dt):
    if not dt:
        return int(time.time())

    try:
        return int(datetime.fromisoformat(str(dt).replace("Z", "+00:00")).timestamp())
    except:
        return int(time.time())


def is_system_comment(text: str) -> bool:
    if not text:
        return True

    text = text.lower()

    system_phrases = [
        "вы назначены постановщиком",
        "изменил задачу",
        "изменен крайний срок",
        "задача создана",
        "статус изменен",
        "ответственный изменен"
    ]

    return any(p in text for p in system_phrases)


def post_note(entity_type, amo_id, text, created_ts):
    if entity_type == "contact":
        url = f"{AMO_BASE}/api/v4/contacts/{amo_id}/notes"
    elif entity_type == "company":
        url = f"{AMO_BASE}/api/v4/companies/{amo_id}/notes"
    elif entity_type == "task":
        url = f"{AMO_BASE}/api/v4/tasks/{amo_id}/notes"
    else:
        return None

    payload = [{
        "note_type": "common",
        "params": {"text": f"[BITRIX]\n{text}"},
        "created_at": created_ts
    }]

    r = requests.post(url, headers=HEADERS, json=payload)

    if r.status_code in (200, 201):
        return r.json()["_embedded"]["notes"][0]["id"]
    else:
        print("ERROR:", r.status_code, r.text)
        return None

# =========================
# STATS
# =========================

created_total = 0
created_card = 0
created_task = 0
created_chat = 0
skipped = 0
errors = 0


# =========================
# 1. TIMELINE (COMPANY + CONTACT)
# =========================

print("\n=== TIMELINE COMMENTS ===")

cur.execute("""
SELECT id, entity_type, entity_id, comment, created_at
FROM raw_crm_timeline_comments
""")

rows = cur.fetchall()

for id_, entity_type, entity_id, comment_text, created_at in rows:

    # антидубль
    cur.execute("SELECT 1 FROM timeline_comment_mapping WHERE bitrix_id = %s", (id_,))
    if cur.fetchone():
        skipped += 1
        continue

    comment_text = clean_text(comment_text)

    if not comment_text or is_system_comment(comment_text):
        skipped += 1
        continue

    # mapping
    if entity_type == "contact":
        cur.execute("SELECT amo_id FROM contact_mapping WHERE bitrix_id = %s", (entity_id,))
    elif entity_type == "company":
        cur.execute("SELECT amo_id FROM company_mapping WHERE bitrix_id = %s", (entity_id,))
    else:
        skipped += 1
        continue

    res = cur.fetchone()
    if not res:
        skipped += 1
        continue

    amo_id = res[0]
    created_ts = parse_ts(created_at)

    note_id = post_note(entity_type, amo_id, comment_text, created_ts)

    if note_id:
        cur.execute(
            "INSERT INTO timeline_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
            (id_, note_id)
        )
        created_total += 1
        if (created_total % 50) == 0:
            conn.commit()

        
        created_card += 1
    else:
        errors += 1

test_url = f"{AMO_BASE}/api/v4/notes"

test_payload = [{
    "note_type": "common",
    "entity_id": 50532791,
    "entity_type": "tasks",
    "params": {
        "text": "TEST COMMENT FROM API"
    }
}]

r = requests.post(test_url, headers=HEADERS, json=test_payload)

print("TEST STATUS:", r.status_code)
print("TEST RESPONSE:", r.text)

test_url = f"{AMO_BASE}/api/v4/tasks/{50532791}"

r = requests.get(test_url, headers=HEADERS)
print(r.json())
# =========================
# 2. OLD TASK COMMENTS
# =========================

print("\n=== TASK COMMENTS (OLD) ===")

cur.execute("""
SELECT id, task_id, data
FROM raw_task_comments
""")

rows = cur.fetchall()

for comment_id, task_id, data in rows:

    text = clean_text(
        data.get("POST_MESSAGE")
        or data.get("COMMENT")
        or ""
    )

    if not text or is_system_comment(text):
        skipped += 1
        continue

    created_str = data.get("CREATED") or data.get("DATE_CREATE")
    created_ts = parse_ts(created_str)

    # антидубль
    cur.execute("SELECT 1 FROM task_comment_mapping WHERE bitrix_id = %s", (comment_id,))
    if cur.fetchone():
        skipped += 1
        continue

    # mapping задачи
    cur.execute("SELECT amo_id FROM task_mapping WHERE bitrix_id = %s", (task_id,))
    res = cur.fetchone()

    if not res:
        skipped += 1
        continue

    amo_task_id = res[0]
    check_url = f"{AMO_BASE}/api/v4/tasks/{amo_task_id}"
    check = requests.get(check_url, headers=HEADERS)

    print("CHECK TASK:", amo_task_id, check.status_code)

    note_id = post_note("task", amo_task_id, text, created_ts)

    if note_id:
        cur.execute(
            "INSERT INTO task_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
            (comment_id, note_id)
        )
      

        created_total += 1
        created_task += 1
        if (created_total % 50) == 0:
            conn.commit()
    else:
        errors += 1


# =========================
# 3. CHAT COMMENTS
# =========================

print("\n=== TASK COMMENTS (CHAT) ===")

cur.execute("""
SELECT message_id, task_id, text, created_at
FROM raw_task_chat_messages
""")

rows = cur.fetchall()

for comment_id, task_id, text_msg, created_at in rows:

    text = clean_text(text_msg)

    if not text or is_system_comment(text):
        skipped += 1
        continue

    created_ts = parse_ts(created_at)

    # антидубль
    cur.execute("SELECT 1 FROM task_comment_mapping WHERE bitrix_id = %s", (comment_id,))
    if cur.fetchone():
        skipped += 1
        continue

    # mapping задачи
    cur.execute("SELECT amo_id FROM task_mapping WHERE bitrix_id = %s", (task_id,))
    res = cur.fetchone()

    if not res:
        skipped += 1
        continue

    amo_task_id = res[0]

    note_id = post_note("task", amo_task_id, text, created_ts)

    if note_id:
        cur.execute(
            "INSERT INTO task_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
            (comment_id, note_id)
        )
        

        created_total += 1
        created_chat += 1
        if (created_total % 50) == 0:
            conn.commit()
    else:
        errors += 1


# =========================
# FINAL
# =========================

print("\n========== FINAL ==========")
print("CARD COMMENTS:", created_card)
print("TASK COMMENTS:", created_task)
print("CHAT COMMENTS:", created_chat)
print("TOTAL CREATED:", created_total)
print("SKIPPED:", skipped)
print("ERRORS:", errors)
print("===========================")
conn.commit()