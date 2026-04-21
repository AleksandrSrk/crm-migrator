from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import psycopg2
import requests
from dotenv import load_dotenv

_repo_root = Path(__file__).resolve().parents[3]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

load_dotenv()


def _conn():
    return psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )


def _amo_headers() -> dict:
    token = os.getenv("AMOCRM_ACCESS_TOKEN") or os.getenv("AMOCRM_TOKEN")
    if not token:
        raise RuntimeError("AMO token missing in .env")
    return {"Authorization": f"Bearer {token}"}


def _fetch_all(path: str, *, limit: int = 250) -> list[dict]:
    base = (os.getenv("AMOCRM_BASE_URL") or "").rstrip("/")
    url = f"{base}{path}"
    out: list[dict] = []
    page = 1
    while True:
        params = {"limit": limit, "page": page}
        r = requests.get(url, headers=_amo_headers(), params=params, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"GET {url} failed: {r.status_code} {r.text[:1500]}")
        j = r.json()
        embedded = (j.get("_embedded") or {})
        # entity name is plural in response, e.g. "contacts", "companies", "tasks"
        key = path.split("/")[-1]
        items = embedded.get(key) or []
        if not items:
            break
        if not isinstance(items, list):
            break
        out.extend([x for x in items if isinstance(x, dict)])
        # stop when returned less than limit
        if len(items) < limit:
            break
        page += 1
        time.sleep(0.2)
    return out


def main() -> None:
    contacts = _fetch_all("/api/v4/contacts")
    companies = _fetch_all("/api/v4/companies")
    tasks = _fetch_all("/api/v4/tasks")

    from app.utils.amo_fields import extract_emails, extract_inn, extract_phones

    conn = _conn()
    try:
        cur = conn.cursor()

        # Companies
        for c in companies:
            amo_id = int(c["id"])
            cur.execute(
                """
                INSERT INTO amo_companies (amo_id, name, inn, phones, emails, address, director, raw)
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, NULL, NULL, %s::jsonb)
                ON CONFLICT (amo_id) DO UPDATE SET
                  name=EXCLUDED.name,
                  inn=EXCLUDED.inn,
                  phones=EXCLUDED.phones,
                  emails=EXCLUDED.emails,
                  raw=EXCLUDED.raw,
                  updated_at=now()
                """,
                (
                    amo_id,
                    c.get("name"),
                    extract_inn(c),
                    json_dumps(extract_phones(c)),
                    json_dumps(extract_emails(c)),
                    json_dumps(c),
                ),
            )

        # Contacts
        for c in contacts:
            amo_id = int(c["id"])
            cur.execute(
                """
                INSERT INTO amo_contacts (amo_id, name, phones, emails, messengers, address, position, raw)
                VALUES (%s, %s, %s::jsonb, %s::jsonb, '[]'::jsonb, NULL, NULL, %s::jsonb)
                ON CONFLICT (amo_id) DO UPDATE SET
                  name=EXCLUDED.name,
                  phones=EXCLUDED.phones,
                  emails=EXCLUDED.emails,
                  raw=EXCLUDED.raw,
                  updated_at=now()
                """,
                (
                    amo_id,
                    c.get("name"),
                    json_dumps(extract_phones(c)),
                    json_dumps(extract_emails(c)),
                    json_dumps(c),
                ),
            )

        # Tasks
        for t in tasks:
            amo_id = int(t["id"])
            cur.execute(
                """
                INSERT INTO amo_tasks (amo_id, text, complete_till, responsible_id, entity_type, entity_id, is_completed, raw)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (amo_id) DO UPDATE SET
                  text=EXCLUDED.text,
                  complete_till=EXCLUDED.complete_till,
                  responsible_id=EXCLUDED.responsible_id,
                  entity_type=EXCLUDED.entity_type,
                  entity_id=EXCLUDED.entity_id,
                  is_completed=EXCLUDED.is_completed,
                  raw=EXCLUDED.raw,
                  updated_at=now()
                """,
                (
                    amo_id,
                    t.get("text"),
                    t.get("complete_till"),
                    t.get("responsible_user_id"),
                    t.get("entity_type"),
                    t.get("entity_id"),
                    t.get("is_completed"),
                    json_dumps(t),
                ),
            )

        conn.commit()
        print("OK: snapshot synced")
        print("companies:", len(companies))
        print("contacts:", len(contacts))
        print("tasks:", len(tasks))
    finally:
        conn.close()


def json_dumps(v) -> str:
    import json

    return json.dumps(v, ensure_ascii=False)


if __name__ == "__main__":
    main()

