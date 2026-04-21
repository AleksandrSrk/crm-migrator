import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import psycopg2
import requests
from dotenv import load_dotenv

# Allow running as a standalone script: ensure repo root is on sys.path
# so imports like `from app...` work when invoked via file path.
_repo_root = Path(__file__).resolve().parents[3]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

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

parser = argparse.ArgumentParser(description="Migrate Bitrix comments into amoCRM notes")
parser.add_argument(
    "--only",
    choices=["timeline", "task-old", "task-chat", "all"],
    default="all",
    help="Which comment source to migrate",
)
parser.add_argument("--limit", type=int, default=0, help="Max items per section (0 = no limit)")
parser.add_argument("--dry-run", action="store_true", help="Do not post to amo, only print what would be done")
parser.add_argument(
    "--force",
    action="store_true",
    help="For timeline: post notes even if mapping exists (does NOT write mapping). Useful for test batches.",
)
parser.add_argument(
    "--tag",
    type=str,
    default="",
    help="Optional tag to put into note text prefix, e.g. TEST10 -> [BITRIX TEST10].",
)
parser.add_argument(
    "--created-now",
    action="store_true",
    help="Use current time for created_at (makes test notes appear at top in amo timeline).",
)
parser.add_argument(
    "--duplicate-update-mapping",
    action="store_true",
    help=(
        "For timeline: create a NEW note even if mapping exists, and UPDATE timeline_comment_mapping "
        "to the new amo note id (old note remains in amo -> duplicates)."
    ),
)
parser.add_argument(
    "--order",
    choices=["oldest", "newest"],
    default="oldest",
    help="Ordering for selecting comments (timeline section).",
)
args = parser.parse_args()


# =========================
# HELPERS
# =========================

from app.utils.text import normalize_text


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

    prefix = "[BITRIX]"
    if args.tag:
        prefix = f"[BITRIX {args.tag}]"

    payload = [{
        "note_type": "common",
        "params": {"text": f"{prefix}\n{text}"},
        "created_at": created_ts
    }]

    if args.dry_run:
        print(f"DRY_RUN post_note: {entity_type} {amo_id} created_at={created_ts} text_len={len(text or '')}")
        return 0

    r = requests.post(url, headers=HEADERS, json=payload)

    if r.status_code in (200, 201):
        try:
            return r.json()["_embedded"]["notes"][0]["id"]
        except Exception:
            print("ERROR: unexpected amo response shape:", r.text)
            return None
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

if args.only in ("timeline", "all"):
    order_sql = "ASC"
    if args.order == "newest":
        order_sql = "DESC"

    # NOTE: syntax is "DESC NULLS LAST" (not "NULLS LAST DESC")
    order_by = f"c.created_at {order_sql} NULLS LAST, c.id {order_sql}"

    if args.duplicate_update_mapping:
        # Re-post already mapped comments and update mapping to new note id.
        cur.execute(
            (
                """
                SELECT c.id, c.entity_type, c.entity_id, c.comment, c.created_at, m.amo_id
                FROM raw_crm_timeline_comments c
                JOIN timeline_comment_mapping m ON m.bitrix_id = c.id
                ORDER BY """
                + order_by
            )
            + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
        )
    elif args.force:
        cur.execute(
            (
                """
                SELECT c.id, c.entity_type, c.entity_id, c.comment, c.created_at
                FROM raw_crm_timeline_comments c
                ORDER BY """
                + order_by
            )
            + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
        )
    else:
        cur.execute(
            (
                """
                SELECT c.id, c.entity_type, c.entity_id, c.comment, c.created_at
                FROM raw_crm_timeline_comments c
                LEFT JOIN timeline_comment_mapping m ON m.bitrix_id = c.id
                WHERE m.bitrix_id IS NULL
                ORDER BY """
                + order_by
            )
            + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
        )

    rows = cur.fetchall()

    for row in rows:
        if args.duplicate_update_mapping:
            id_, entity_type, entity_id, comment_text, created_at, old_note_id = row
        else:
            id_, entity_type, entity_id, comment_text, created_at = row
            old_note_id = None

        # антидубль (skip unless --force)
        cur.execute("SELECT 1 FROM timeline_comment_mapping WHERE bitrix_id = %s", (id_,))
        if cur.fetchone() and not (args.force or args.duplicate_update_mapping):
            skipped += 1
            continue

        comment_text = normalize_text(comment_text)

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
        created_ts = int(time.time()) if args.created_now else parse_ts(created_at)

        note_id = post_note(entity_type, amo_id, comment_text, created_ts)

        if note_id is not None:
            if not args.dry_run and note_id:
                # Build a direct UI link for convenience.
                ui_link = ""
                if entity_type == "contact":
                    ui_link = f"{AMO_BASE}/contacts/detail/{amo_id}"
                elif entity_type == "company":
                    ui_link = f"{AMO_BASE}/companies/detail/{amo_id}"

                print(
                    f"CREATED timeline bitrix_id={id_} -> amo_note_id={note_id} entity={entity_type}:{amo_id} "
                    f"created_at={created_ts} ui={ui_link}"
                )

                if args.duplicate_update_mapping:
                    # Update mapping to point to the NEW note id (old note remains in amo, so UI will have duplicates).
                    print(f"UPDATE mapping bitrix_id={id_}: {old_note_id} -> {note_id}")
                    cur.execute(
                        "UPDATE timeline_comment_mapping SET amo_id = %s WHERE bitrix_id = %s",
                        (note_id, id_),
                    )
                # In force mode we DO NOT write mapping to avoid breaking anti-duplicate history.
                elif not args.force:
                    cur.execute(
                        "INSERT INTO timeline_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
                        (id_, note_id),
                    )
            created_total += 1
            if (created_total % 50) == 0 and not args.dry_run:
                conn.commit()

        
            created_card += 1
        else:
            errors += 1

else:
    print("(skipped timeline section)")
# =========================
# 2. OLD TASK COMMENTS
# =========================

print("\n=== TASK COMMENTS (OLD) ===")
if args.only in ("task-old", "all"):
    cur.execute(
        """
        SELECT c.id, c.task_id, c.data
        FROM raw_task_comments c
        LEFT JOIN task_comment_mapping m ON m.bitrix_id = c.id
        WHERE m.bitrix_id IS NULL
        ORDER BY c.id
        """
        + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
    )
    rows = cur.fetchall()

    for comment_id, task_id, data in rows:

        text = normalize_text(
            data.get("POST_MESSAGE")
            or data.get("COMMENT")
            or ""
        )

        if not text or is_system_comment(text):
            skipped += 1
            continue

        created_str = data.get("CREATED") or data.get("DATE_CREATE")
        created_ts = parse_ts(created_str)

        # антидубль (should already be filtered)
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

        if note_id is not None:
            if not args.dry_run and note_id:
                cur.execute(
                    "INSERT INTO task_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
                    (comment_id, note_id),
                )
      

            created_total += 1
            created_task += 1
            if (created_total % 50) == 0 and not args.dry_run:
                conn.commit()
        else:
            errors += 1
else:
    print("(skipped task-old section)")


# =========================
# 3. CHAT COMMENTS
# =========================

print("\n=== TASK COMMENTS (CHAT) ===")

if args.only in ("task-chat", "all"):
    cur.execute(
        """
        SELECT c.message_id, c.task_id, c.text, c.created_at
        FROM raw_task_chat_messages c
        LEFT JOIN task_comment_mapping m ON m.bitrix_id = c.message_id
        WHERE m.bitrix_id IS NULL
        ORDER BY c.created_at NULLS LAST, c.message_id
        """
        + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
    )
    rows = cur.fetchall()

    for comment_id, task_id, text_msg, created_at in rows:

        text = normalize_text(text_msg)

        if not text or is_system_comment(text):
            skipped += 1
            continue

        created_ts = parse_ts(created_at)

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

        if note_id is not None:
            if not args.dry_run and note_id:
                cur.execute(
                    "INSERT INTO task_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
                    (comment_id, note_id),
                )
        

            created_total += 1
            created_chat += 1
            if (created_total % 50) == 0 and not args.dry_run:
                conn.commit()
        else:
            errors += 1
else:
    print("(skipped task-chat section)")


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
if not args.dry_run:
    conn.commit()