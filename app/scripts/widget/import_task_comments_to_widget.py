"""
Import Bitrix task comments into widget tables so they appear in the amo task modal via our widget.

Why:
- amoCRM API doesn't support "task notes/comments" as a native entity we can backfill safely.
- Our widget reads comments from Postgres (`widget_tasks`, `widget_comments`).

Sources:
- raw_task_comments (forum)
- raw_task_chat_messages (chat)

Filters:
- Skip technical/system comments that match phrases:
  - "Крайний срок изменен"
  - "Задача почти просрочена"
  - "Завершите задачу"
  - "передвиньте срок"

Usage:
  python app/scripts/widget/import_task_comments_to_widget.py --bitrix-task-id 15422
  python app/scripts/widget/import_task_comments_to_widget.py --bitrix-company-id 14248
  python app/scripts/widget/import_task_comments_to_widget.py --bitrix-task-id 15422 --replace
  python app/scripts/widget/import_task_comments_to_widget.py --bitrix-task-id 15422 --dry-run

Requires .env:
- DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

_repo_root = Path(__file__).resolve().parents[3]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

load_dotenv()


TECH_PHRASES = [
    "крайний срок изменен",
    "задача почти просрочена",
    "завершите задачу",
    "передвиньте срок",
]


def is_technical(text: str) -> bool:
    t = (text or "").lower()
    if not t.strip():
        return True
    return any(p in t for p in TECH_PHRASES)


def parse_timestamptz(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        # values look like: 2024-03-15T12:09:22+03:00
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def get_conn():
    return psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def iter_bitrix_task_ids_for_company(cur, bitrix_company_id: int) -> list[int]:
    co = f"CO_{int(bitrix_company_id)}"
    cur.execute(
        """
        SELECT t.bitrix_id
        FROM raw_tasks t
        WHERE (
          jsonb_typeof(t.data->'ufCrmTask')='array'
          AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(t.data->'ufCrmTask') v WHERE v=%s)
        ) OR (
          jsonb_typeof(t.data->'ufCrmTask')='string'
          AND (t.data->>'ufCrmTask')=%s
        )
        ORDER BY t.bitrix_id
        """,
        (co, co),
    )
    return [int(r[0]) for r in cur.fetchall()]


def get_amo_task_id(cur, bitrix_task_id: int) -> int | None:
    cur.execute("SELECT amo_id FROM task_mapping WHERE bitrix_id=%s", (bitrix_task_id,))
    row = cur.fetchone()
    return int(row[0]) if row else None


def get_or_create_widget_task_id(cur, amo_task_id: int, *, placeholder_title: str) -> int:
    cur.execute("SELECT id FROM widget_tasks WHERE amo_task_id=%s", (amo_task_id,))
    row = cur.fetchone()
    if row:
        return int(row[0])
    cur.execute(
        """
        INSERT INTO widget_tasks (amo_task_id, title, raw, is_deleted)
        VALUES (%s, %s, '{}'::jsonb, false)
        RETURNING id
        """,
        (amo_task_id, placeholder_title),
    )
    return int(cur.fetchone()[0])


def delete_widget_comments_for_task(cur, widget_task_id: int) -> int:
    cur.execute("DELETE FROM widget_comments WHERE task_id=%s", (widget_task_id,))
    return int(cur.rowcount or 0)


def insert_forum_comments(cur, widget_task_id: int, bitrix_task_id: int) -> tuple[int, int]:
    """
    Returns: (inserted, skipped_technical)
    """
    cur.execute(
        """
        SELECT id, data
        FROM raw_task_comments
        WHERE task_id=%s
        ORDER BY id
        """,
        (bitrix_task_id,),
    )
    rows = cur.fetchall()
    inserted = 0
    skipped = 0
    for comment_id, data in rows:
        text = (data.get("POST_MESSAGE") or data.get("COMMENT") or "").strip()
        if is_technical(text):
            skipped += 1
            continue
        ts = parse_timestamptz(data.get("POST_DATE")) or datetime.utcnow()
        author_id_raw = data.get("AUTHOR_ID")
        author_id = None
        try:
            if author_id_raw not in (None, "", 0, "0"):
                author_id = int(author_id_raw)
        except Exception:
            author_id = None

        # idempotency: don't insert if same BITRIX_FORUM_ID already exists for that task
        token = f"[BITRIX_FORUM_ID={int(comment_id)}]"
        cur.execute(
            "SELECT 1 FROM widget_comments WHERE task_id=%s AND text LIKE %s LIMIT 1",
            (widget_task_id, token + "%"),
        )
        if cur.fetchone():
            continue

        cur.execute(
            """
            INSERT INTO widget_comments (task_id, author_id, text, is_deleted, created_at, updated_at)
            VALUES (%s, %s, %s, false, %s, %s)
            """,
            (
                widget_task_id,
                author_id,
                token + "\n" + text,
                ts,
                ts,
            ),
        )
        inserted += 1
    return inserted, skipped


def insert_chat_comments(cur, widget_task_id: int, bitrix_task_id: int) -> tuple[int, int]:
    """
    Returns: (inserted, skipped_technical)
    """
    cur.execute(
        """
        SELECT message_id, text, created_at
        FROM raw_task_chat_messages
        WHERE task_id=%s
        ORDER BY created_at NULLS LAST, message_id
        """,
        (bitrix_task_id,),
    )
    rows = cur.fetchall()
    inserted = 0
    skipped = 0
    for message_id, text, created_at in rows:
        text = (text or "").strip()
        if is_technical(text):
            skipped += 1
            continue
        ts = created_at or datetime.utcnow()

        token = f"[BITRIX_CHAT_ID={int(message_id)}]"
        cur.execute(
            "SELECT 1 FROM widget_comments WHERE task_id=%s AND text LIKE %s LIMIT 1",
            (widget_task_id, token + "%"),
        )
        if cur.fetchone():
            continue

        cur.execute(
            """
            INSERT INTO widget_comments (task_id, author_id, text, is_deleted, created_at, updated_at)
            VALUES (%s, NULL, %s, false, %s, %s)
            """,
            (widget_task_id, token + "\n" + text, ts, ts),
        )
        inserted += 1
    return inserted, skipped


def main() -> None:
    p = argparse.ArgumentParser(description="Import Bitrix task comments into widget tables")
    p.add_argument("--bitrix-task-id", type=int, default=0, help="Bitrix task id to import")
    p.add_argument("--bitrix-company-id", type=int, default=0, help="Bitrix company id (CO_<id> in ufCrmTask)")
    p.add_argument(
        "--all-mapped-tasks",
        action="store_true",
        help="Import comments for ALL tasks that exist in task_mapping (bitrix_id -> amo_id)",
    )
    p.add_argument("--limit", type=int, default=0, help="Limit number of tasks for --all-mapped-tasks (0 = no limit)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--replace",
        action="store_true",
        help="Delete existing widget comments for selected tasks before inserting",
    )
    args = p.parse_args()

    selected = int(bool(args.bitrix_task_id)) + int(bool(args.bitrix_company_id)) + int(bool(args.all_mapped_tasks))
    if selected != 1:
        print("Specify exactly ONE of: --bitrix-task-id, --bitrix-company-id, --all-mapped-tasks", file=sys.stderr)
        raise SystemExit(2)

    conn = get_conn()
    try:
        cur = conn.cursor()

        if args.bitrix_task_id:
            bitrix_task_ids = [int(args.bitrix_task_id)]
        elif args.bitrix_company_id:
            bitrix_task_ids = iter_bitrix_task_ids_for_company(cur, int(args.bitrix_company_id))
        else:
            cur.execute(
                "SELECT bitrix_id FROM task_mapping ORDER BY bitrix_id"
                + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
            )
            bitrix_task_ids = [int(r[0]) for r in cur.fetchall()]

        if not bitrix_task_ids:
            print("No tasks found for provided filter.")
            return

        total_deleted = 0
        total_forum_inserted = 0
        total_forum_skipped = 0
        total_chat_inserted = 0
        total_chat_skipped = 0
        total_no_mapping = 0
        total_tasks = len(bitrix_task_ids)
        processed = 0

        for bitrix_task_id in bitrix_task_ids:
            processed += 1
            amo_task_id = get_amo_task_id(cur, bitrix_task_id)
            if not amo_task_id:
                total_no_mapping += 1
                continue

            widget_task_id = get_or_create_widget_task_id(
                cur, amo_task_id, placeholder_title=f"[BITRIX_ID={bitrix_task_id}]"
            )

            if args.replace:
                if args.dry_run:
                    print(f"DRY_RUN replace: delete widget_comments for amo_task_id={amo_task_id}")
                else:
                    total_deleted += delete_widget_comments_for_task(cur, widget_task_id)

            if args.dry_run:
                # just count would-be inserts/skips
                cur.execute("SELECT COUNT(*) FROM raw_task_comments WHERE task_id=%s", (bitrix_task_id,))
                forum_total = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM raw_task_chat_messages WHERE task_id=%s", (bitrix_task_id,))
                chat_total = int(cur.fetchone()[0])
                print(
                    f"DRY_RUN task bitrix={bitrix_task_id} amo={amo_task_id}: "
                    f"forum_total={forum_total}, chat_total={chat_total}"
                )
                continue

            f_ins, f_skip = insert_forum_comments(cur, widget_task_id, bitrix_task_id)
            c_ins, c_skip = insert_chat_comments(cur, widget_task_id, bitrix_task_id)

            total_forum_inserted += f_ins
            total_forum_skipped += f_skip
            total_chat_inserted += c_ins
            total_chat_skipped += c_skip

            # periodic progress & commit
            if (processed % 50) == 0:
                conn.commit()
                print(
                    f"progress: {processed}/{total_tasks} tasks, "
                    f"inserted forum={total_forum_inserted}, chat={total_chat_inserted}, "
                    f"skipped_tech forum={total_forum_skipped}, chat={total_chat_skipped}, "
                    f"no_mapping={total_no_mapping}"
                )

        if args.dry_run:
            conn.rollback()
            return

        conn.commit()

        print("=== IMPORT DONE ===")
        if args.replace:
            print("deleted:", total_deleted)
        print("forum inserted:", total_forum_inserted, "skipped_technical:", total_forum_skipped)
        print("chat inserted:", total_chat_inserted, "skipped_technical:", total_chat_skipped)
        print("tasks without amo mapping:", total_no_mapping)
        print("===================")
    finally:
        conn.close()


if __name__ == "__main__":
    main()

