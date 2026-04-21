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
REFRESH_TOKEN = os.getenv("AMOCRM_REFRESH_TOKEN")
CLIENT_ID = os.getenv("AMOCRM_CLIENT_ID")
CLIENT_SECRET = os.getenv("AMOCRM_CLIENT_SECRET")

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
    choices=["timeline", "timeline2", "task-old", "task-chat", "all"],
    default="all",
    help="Which comment source to migrate",
)
parser.add_argument("--limit", type=int, default=0, help="Max items per section (0 = no limit)")
parser.add_argument("--dry-run", action="store_true", help="Do not post to amo, only print what would be done")
parser.add_argument(
    "--bitrix-company-id",
    type=int,
    default=0,
    help="If set (>0), migrate ONLY task comments for tasks linked to this Bitrix company id (CO_<id> in ufCrmTask).",
)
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


def _preview(text: str, n: int = 140) -> str:
    t = (text or "").replace("\n", " ").strip()
    if len(t) <= n:
        return t
    return t[: n - 1] + "…"


def _bitrix_entity_name(entity_type: str, bitrix_entity_id: int) -> str:
    """
    Best-effort entity name for logs so user can find it in amo.
    """
    if entity_type == "company":
        cur.execute(
            """
            SELECT COALESCE(NULLIF(data->>'TITLE',''), NULLIF(data->>'NAME',''), '[no title]')
            FROM raw_companies
            WHERE bitrix_id=%s
            """,
            (int(bitrix_entity_id),),
        )
        row = cur.fetchone()
        return str(row[0]) if row and row[0] else "[no title]"
    if entity_type == "contact":
        cur.execute(
            """
            SELECT
              COALESCE(
                NULLIF(data->>'FULL_NAME',''),
                NULLIF(
                  trim(
                    COALESCE(data->>'LAST_NAME','') || ' ' ||
                    COALESCE(data->>'NAME','') || ' ' ||
                    COALESCE(data->>'SECOND_NAME','')
                  ),
                  ''
                ),
                NULLIF(data->>'NAME',''),
                '[no name]'
              )
            FROM raw_contacts
            WHERE bitrix_id=%s
            """,
            (int(bitrix_entity_id),),
        )
        row = cur.fetchone()
        return str(row[0]) if row and row[0] else "[no name]"
    return "[unknown]"


def _timeline2_mapping_bitrix_id(raw_id: int, data: dict) -> int:
    """
    raw_timeline_comments overlaps in the same mapping table as raw_crm_timeline_comments.
    To avoid ANY chance of ID collision, we store negative bitrix_id for timeline2.
    Prefer Bitrix-native data["ID"] if present; otherwise fallback to raw table id.
    """
    try:
        native = int((data or {}).get("ID") or 0)
    except Exception:
        native = 0
    base = native if native > 0 else int(raw_id)
    return -abs(int(base))


def _company_task_filter_sql(bitrix_company_id: int) -> tuple[str, tuple]:
    """
    Returns SQL fragment + params to filter task rows by Bitrix company link stored in raw_tasks.data->ufCrmTask.
    ufCrmTask can be array or (rarely) string.
    """
    if not bitrix_company_id or bitrix_company_id <= 0:
        return "", tuple()
    co = f"CO_{int(bitrix_company_id)}"
    return (
        """
        AND (
          (jsonb_typeof(t.data->'ufCrmTask')='array' AND EXISTS (
              SELECT 1 FROM jsonb_array_elements_text(t.data->'ufCrmTask') v WHERE v = %s
          ))
          OR
          (jsonb_typeof(t.data->'ufCrmTask')='string' AND (t.data->>'ufCrmTask') = %s)
        )
        """,
        (co, co),
    )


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
    def _update_env_tokens(access_token: str, refresh_token: str) -> None:
        env_path = _repo_root / ".env"
        try:
            lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            lines = []
        out: list[str] = []
        replaced_access = False
        replaced_refresh = False
        for line in lines:
            if line.startswith("AMOCRM_ACCESS_TOKEN="):
                out.append(f"AMOCRM_ACCESS_TOKEN={access_token}")
                replaced_access = True
            elif line.startswith("AMOCRM_REFRESH_TOKEN="):
                out.append(f"AMOCRM_REFRESH_TOKEN={refresh_token}")
                replaced_refresh = True
            else:
                out.append(line)
        if not replaced_access:
            out.append(f"AMOCRM_ACCESS_TOKEN={access_token}")
        if not replaced_refresh:
            out.append(f"AMOCRM_REFRESH_TOKEN={refresh_token}")
        try:
            env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
        except Exception as e:
            print("WARN: could not update .env tokens:", e)

    def _refresh_amo_token() -> bool:
        global TOKEN, REFRESH_TOKEN
        if not (CLIENT_ID and CLIENT_SECRET and REFRESH_TOKEN and AMO_BASE):
            return False
        url = f"{AMO_BASE.rstrip('/')}/oauth2/access_token"
        payload = {
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": REFRESH_TOKEN,
            "redirect_uri": os.getenv("AMOCRM_REDIRECT_URI") or "",
        }
        try:
            rr = requests.post(url, headers={"Content-Type": "application/json"}, json=payload, timeout=30)
        except Exception as e:
            print("ERROR: token refresh request failed:", e)
            return False
        if rr.status_code >= 400:
            print("ERROR: token refresh failed:", rr.status_code, rr.text[:2000])
            return False
        try:
            jd = rr.json()
        except Exception:
            print("ERROR: token refresh returned non-JSON:", rr.text[:2000])
            return False
        access = jd.get("access_token")
        refresh = jd.get("refresh_token")
        if not access or not refresh:
            print("ERROR: token refresh missing tokens:", jd)
            return False
        TOKEN = str(access)
        REFRESH_TOKEN = str(refresh)
        os.environ["AMOCRM_ACCESS_TOKEN"] = TOKEN
        os.environ["AMOCRM_REFRESH_TOKEN"] = REFRESH_TOKEN
        HEADERS["Authorization"] = f"Bearer {TOKEN}"
        _update_env_tokens(TOKEN, REFRESH_TOKEN)
        print("INFO: refreshed amo token and updated .env")
        return True

    if entity_type == "contact":
        url = f"{AMO_BASE}/api/v4/contacts/{amo_id}/notes"
    elif entity_type == "company":
        url = f"{AMO_BASE}/api/v4/companies/{amo_id}/notes"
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
    if r.status_code == 401:
        if _refresh_amo_token():
            r = requests.post(url, headers=HEADERS, json=payload)

    if r.status_code in (200, 201):
        try:
            return r.json()["_embedded"]["notes"][0]["id"]
        except Exception:
            print("ERROR: unexpected amo response shape:", r.text)
            return None
    else:
        print("ERROR:", r.status_code, url, r.text)
        return None


_task_entity_cache: dict[int, tuple[str, int]] = {}


def post_task_comment_as_note(amo_task_id: int, comment_text: str, created_ts: int):
    """
    amoCRM doesn't support /api/v4/tasks/{id}/notes.
    Instead, we fetch the task, detect its linked entity (companies/contacts/leads/customers),
    and post the comment as a note to that entity.
    """
    if args.dry_run:
        print(
            f"DRY_RUN post_task_comment_as_note: task {amo_task_id} created_at={created_ts} text_len={len(comment_text or '')}"
        )
        return 0

    if amo_task_id in _task_entity_cache:
        et, eid = _task_entity_cache[amo_task_id]
    else:
        tr = requests.get(f"{AMO_BASE}/api/v4/tasks/{amo_task_id}", headers=HEADERS)
        if tr.status_code != 200:
            print("ERROR: cannot GET task:", tr.status_code, tr.text[:1500])
            return None
        tj = tr.json()
        et_raw = (tj.get("entity_type") or "").lower().strip()
        eid = tj.get("entity_id")
        if not et_raw or not eid:
            print("ERROR: task has no entity link:", tj)
            return None
        # amo task entity_type is plural ("companies", "contacts", "leads", "customers")
        et_map = {
            "companies": "company",
            "company": "company",
            "contacts": "contact",
            "contact": "contact",
            "leads": "lead",
            "lead": "lead",
            "customers": "customer",
            "customer": "customer",
        }
        et = et_map.get(et_raw)
        if not et:
            print("ERROR: unsupported task entity_type:", et_raw)
            return None
        _task_entity_cache[amo_task_id] = (et, int(eid))

    prefix = "[BITRIX]"
    if args.tag:
        prefix = f"[BITRIX {args.tag}]"
    text = f"{prefix}\n[AMO_TASK_ID={amo_task_id}]\n{comment_text}"
    return post_note(et, eid, text, created_ts)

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
# 1b. TIMELINE2 (raw_timeline_comments)
# =========================

print("\n=== TIMELINE2 COMMENTS (raw_timeline_comments) ===")

if args.only in ("timeline2", "all"):
    # We keep ordering simple here: by raw id (approx insertion order).
    cur.execute(
        (
            """
            SELECT id, data
            FROM raw_timeline_comments
            ORDER BY id
            """
        )
        + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
    )
    rows = cur.fetchall()

    for raw_id, data in rows:
        data = data or {}
        entity_type = str(data.get("ENTITY_TYPE") or "").strip().lower()
        entity_id = data.get("ENTITY_ID")
        comment_text = normalize_text(str(data.get("COMMENT") or "").strip())
        created_at = data.get("CREATED")

        if not entity_type or not entity_id:
            skipped += 1
            continue

        if entity_type not in ("company", "contact"):
            skipped += 1
            continue

        if not comment_text or is_system_comment(comment_text):
            skipped += 1
            continue

        # timeline2 uses negative ids in mapping to avoid collisions
        mapping_bitrix_id = _timeline2_mapping_bitrix_id(int(raw_id), data)

        # anti-duplicate (skip unless --force)
        cur.execute("SELECT 1 FROM timeline_comment_mapping WHERE bitrix_id = %s", (mapping_bitrix_id,))
        if cur.fetchone() and not args.force:
            skipped += 1
            continue

        # mapping entity bitrix -> amo
        if entity_type == "contact":
            cur.execute("SELECT amo_id FROM contact_mapping WHERE bitrix_id = %s", (int(entity_id),))
        else:
            cur.execute("SELECT amo_id FROM company_mapping WHERE bitrix_id = %s", (int(entity_id),))
        res = cur.fetchone()
        if not res:
            skipped += 1
            continue

        amo_id = int(res[0])

        # files: we cannot upload, so we append links (urlShow) if present
        files = data.get("FILES") or {}
        file_lines: list[str] = []
        if isinstance(files, dict) and files:
            for _, f in files.items():
                if not isinstance(f, dict):
                    continue
                name = str(f.get("name") or f.get("NAME") or "").strip()
                url = str(f.get("urlShow") or f.get("URL") or f.get("url") or "").strip()
                if url:
                    file_lines.append(f"- {name or 'file'}: {url}")
        if file_lines:
            comment_text = comment_text + "\n\nFILES:\n" + "\n".join(file_lines)

        created_ts = int(time.time()) if args.created_now else parse_ts(created_at)

        note_id = post_note(entity_type, amo_id, comment_text, created_ts)
        if note_id is not None:
            entity_name = _bitrix_entity_name(entity_type, int(entity_id))
            ui_link = ""
            if entity_type == "contact":
                ui_link = f"{AMO_BASE}/contacts/detail/{amo_id}"
            else:
                ui_link = f"{AMO_BASE}/companies/detail/{amo_id}"

            print(
                "CREATED timeline2 "
                f"bitrix_id={mapping_bitrix_id} raw_id={raw_id} "
                f"entity={entity_type}:{amo_id} bitrix_entity_id={int(entity_id)} name={entity_name!r} "
                f"created_at={created_ts} preview={_preview(comment_text)!r} ui={ui_link}"
            )

            if not args.dry_run:
                # In force mode we DO NOT write mapping to avoid breaking anti-duplicate history.
                if not args.force and note_id:
                    cur.execute(
                        "INSERT INTO timeline_comment_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
                        (mapping_bitrix_id, note_id),
                    )

            created_total += 1
            created_card += 1
            if (created_total % 50) == 0 and not args.dry_run:
                conn.commit()
        else:
            errors += 1
else:
    print("(skipped timeline2 section)")
# =========================
# 2. OLD TASK COMMENTS
# =========================

print("\n=== TASK COMMENTS (OLD) ===")
if args.only in ("task-old", "all"):
    task_filter_sql, task_filter_params = _company_task_filter_sql(args.bitrix_company_id)
    cur.execute(
        """
        SELECT c.id, c.task_id, c.data
        FROM raw_task_comments c
        JOIN raw_tasks t ON t.bitrix_id = c.task_id
        LEFT JOIN task_comment_mapping m ON m.bitrix_id = c.id
        WHERE m.bitrix_id IS NULL
        """
        + task_filter_sql
        + """
        ORDER BY c.id
        """
        + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
    , task_filter_params)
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
        note_id = post_task_comment_as_note(int(amo_task_id), text, created_ts)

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
    task_filter_sql, task_filter_params = _company_task_filter_sql(args.bitrix_company_id)
    cur.execute(
        """
        SELECT c.message_id, c.task_id, c.text, c.created_at
        FROM raw_task_chat_messages c
        JOIN raw_tasks t ON t.bitrix_id = c.task_id
        LEFT JOIN task_comment_mapping m ON m.bitrix_id = c.message_id
        WHERE m.bitrix_id IS NULL
        """
        + task_filter_sql
        + """
        ORDER BY c.created_at NULLS LAST, c.message_id
        """
        + (f" LIMIT {int(args.limit)}" if args.limit and args.limit > 0 else "")
    , task_filter_params)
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
        note_id = post_task_comment_as_note(int(amo_task_id), text, created_ts)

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