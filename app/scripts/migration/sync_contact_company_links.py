"""
Синхронизация связей контакт ↔ компания из contact_company_links в amo.

Ограничение amo/Kommo (проверено на аккаунте): у контакта в GET .../links по компаниям
фактически сохраняется не больше одной связи типа companies; массовый POST /contacts/link
с двумя компаниями даёт 200 OK, но в links остаётся одна (часто первая в списке).

Поэтому из Bitrix «3 компании» в amo можно приблизительно так:
  - PATCH: company_id = основная компания (шапка контакта, карточка этой компании);
  - ровно ОДНА дополнительная компания через POST /api/v4/contacts/link (один элемент);
  - остальные компании из БД в интерфейсе не появятся — только вручную / кастомное поле / примечание.

Опция --extra-amo-company-id: какая amo-компания займёт единственный слот связи (не основная).
Если не указано — берётся первая из «дополнительных» по БД.

Запуск из корня репозитория:
  python app/scripts/migration/sync_contact_company_links.py --bitrix-contact-id 24022
  python app/scripts/migration/sync_contact_company_links.py --bitrix-contact-id 24022 --extra-amo-company-id 96268175
  python app/scripts/migration/sync_contact_company_links.py --bitrix-contact-id 24022 --dry-run

Требует .env: AMOCRM_BASE_URL, AMOCRM_ACCESS_TOKEN, DB_*.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import psycopg2
import requests
from dotenv import load_dotenv

_repo_root = Path(__file__).resolve().parents[3]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL", "").rstrip("/")
ACCESS_TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")


def get_headers() -> dict:
    return {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }


def refresh_access_token() -> None:
    global ACCESS_TOKEN
    url = f"{BASE_URL}/oauth2/access_token"
    payload = {
        "client_id": os.getenv("AMOCRM_CLIENT_ID"),
        "client_secret": os.getenv("AMOCRM_CLIENT_SECRET"),
        "grant_type": "refresh_token",
        "refresh_token": os.getenv("AMOCRM_REFRESH_TOKEN"),
        "redirect_uri": os.getenv("AMOCRM_REDIRECT_URI"),
    }
    r = requests.post(url, json=payload, timeout=60)
    r.raise_for_status()
    data = r.json()
    ACCESS_TOKEN = data["access_token"]
    new_refresh = data["refresh_token"]
    env_path = _repo_root / ".env"
    if env_path.is_file():
        lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True)
        out = []
        for line in lines:
            if line.startswith("AMOCRM_ACCESS_TOKEN="):
                out.append(f"AMOCRM_ACCESS_TOKEN={ACCESS_TOKEN}\n")
            elif line.startswith("AMOCRM_REFRESH_TOKEN="):
                out.append(f"AMOCRM_REFRESH_TOKEN={new_refresh}\n")
            else:
                out.append(line)
        env_path.write_text("".join(out), encoding="utf-8")
    os.environ["AMOCRM_ACCESS_TOKEN"] = ACCESS_TOKEN


def amo_request(method: str, url: str, **kwargs) -> requests.Response:
    r = requests.request(method, url, headers=get_headers(), timeout=60, **kwargs)
    if r.status_code == 401:
        refresh_access_token()
        r = requests.request(method, url, headers=get_headers(), timeout=60, **kwargs)
    return r


def get_contact_company_ids_from_amo(amo_contact_id: int) -> tuple[int | None, set[int]]:
    """Текущий company_id контакта + id компаний из entity links."""
    r = amo_request(
        "GET",
        f"{BASE_URL}/api/v4/contacts/{amo_contact_id}",
        params={"with": "companies"},
    )
    if r.status_code != 200:
        raise RuntimeError(f"GET contact {amo_contact_id}: {r.status_code} {r.text}")
    body = r.json()
    main = body.get("company_id")
    if main is not None:
        main = int(main)
    if main is None:
        emb = body.get("_embedded", {}).get("companies") or []
        if emb and isinstance(emb, list) and emb[0].get("id") is not None:
            main = int(emb[0]["id"])

    linked: set[int] = set()
    url: str | None = f"{BASE_URL}/api/v4/contacts/{amo_contact_id}/links?limit=250"
    while url:
        lr = amo_request("GET", url)
        if lr.status_code != 200:
            raise RuntimeError(f"GET links {amo_contact_id}: {lr.status_code} {lr.text}")
        data = lr.json()
        for row in data.get("_embedded", {}).get("links", []) or []:
            et = row.get("to_entity_type")
            if et == "companies" and row.get("to_entity_id") is not None:
                linked.add(int(row["to_entity_id"]))
        nxt = (data.get("_links") or {}).get("next")
        if isinstance(nxt, dict) and nxt.get("href"):
            url = nxt["href"]
        else:
            url = None

    return main, linked


def patch_contact_company_id(amo_contact_id: int, amo_company_id: int, dry_run: bool) -> None:
    if dry_run:
        print(f"[dry-run] PATCH contact {amo_contact_id} company_id={amo_company_id}")
        return
    r = amo_request(
        "PATCH",
        f"{BASE_URL}/api/v4/contacts",
        json=[{"id": amo_contact_id, "company_id": amo_company_id}],
    )
    if r.status_code not in (200, 204):
        raise RuntimeError(f"PATCH contact company_id: {r.status_code} {r.text}")
    try:
        data = r.json()
        errs = data.get("validation-errors") or data.get("validation_errors")
        if errs:
            print(f"PATCH предупреждение: {errs}")
        # Ответ PATCH часто содержит _embedded.contacts[0].company_id
        emb = data.get("_embedded", {}).get("contacts") or []
        if emb and isinstance(emb, list) and emb[0].get("company_id") is not None:
            print(f"PATCH ответ: company_id в теле = {emb[0].get('company_id')}")
        elif r.text and len(r.text) < 800:
            print(f"PATCH ответ (фрагмент): {r.text[:800]}")
    except Exception:
        if r.text:
            print(f"PATCH ответ (не JSON): {r.text[:500]}")


def bulk_link_contact_to_one_company(amo_contact_id: int, amo_company_id: int, dry_run: bool) -> bool:
    """Один элемент POST /api/v4/contacts/link — в аккаунте больше одной связи с компаниями не сохраняется."""
    payload = [
        {
            "entity_id": amo_contact_id,
            "to_entity_id": amo_company_id,
            "to_entity_type": "companies",
        }
    ]
    if dry_run:
        print(f"[dry-run] POST /api/v4/contacts/link: {payload}")
        return True
    r = amo_request(
        "POST",
        f"{BASE_URL}/api/v4/contacts/link",
        json=payload,
    )
    if r.status_code not in (200, 204):
        print(f"POST /contacts/link status={r.status_code} body={r.text[:2500]}")
        return False
    print(f"POST /contacts/link OK: доп. компания amo_id={amo_company_id}")
    return True


def link_contact_on_company_card(amo_company_id: int, amo_contact_id: int, dry_run: bool) -> bool:
    """Резерв: одна компания через карточку компании (не использовать подряд для нескольких — затирают)."""
    payload = [{"to_entity_id": amo_contact_id, "to_entity_type": "contacts"}]
    if dry_run:
        print(f"[dry-run] POST .../companies/{amo_company_id}/link {payload}")
        return True
    r = amo_request(
        "POST",
        f"{BASE_URL}/api/v4/companies/{amo_company_id}/link",
        json=payload,
    )
    if r.status_code not in (200, 204):
        print(f"POST companies/{amo_company_id}/link status={r.status_code} body={r.text[:1500]}")
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Синхронизация компаний контакта из contact_company_links → amo")
    parser.add_argument("--bitrix-contact-id", type=int, required=True)
    parser.add_argument(
        "--extra-amo-company-id",
        type=int,
        default=None,
        help="Какая компания (amo id) получит единственную доп. связь; иначе — первая из списка «дополнительных» по БД",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not BASE_URL or not ACCESS_TOKEN:
        print("Задайте AMOCRM_BASE_URL и AMOCRM_ACCESS_TOKEN в .env", file=sys.stderr)
        sys.exit(1)

    conn = psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )
    cur = conn.cursor()

    cur.execute(
        "SELECT amo_id FROM contact_mapping WHERE bitrix_id = %s",
        (args.bitrix_contact_id,),
    )
    row = cur.fetchone()
    if not row:
        print(f"Нет contact_mapping для bitrix_id={args.bitrix_contact_id}", file=sys.stderr)
        sys.exit(1)
    amo_contact_id = int(row[0])

    cur.execute(
        """
        SELECT company_id, is_primary
        FROM contact_company_links
        WHERE contact_id = %s
        ORDER BY is_primary DESC NULLS LAST, company_id
        """,
        (args.bitrix_contact_id,),
    )
    link_rows = cur.fetchall()
    if not link_rows:
        print(f"Нет строк в contact_company_links для contact_id={args.bitrix_contact_id}", file=sys.stderr)
        sys.exit(1)

    pairs: list[tuple[int, int, bool]] = []
    for company_bitrix_id, is_primary in link_rows:
        cur.execute(
            "SELECT amo_id FROM company_mapping WHERE bitrix_id = %s",
            (company_bitrix_id,),
        )
        cm = cur.fetchone()
        if not cm:
            print(
                f"Пропуск: нет company_mapping для company bitrix_id={company_bitrix_id}",
                file=sys.stderr,
            )
            continue
        pairs.append((company_bitrix_id, int(cm[0]), bool(is_primary)))

    if not pairs:
        print("Ни одна компания не сопоставлена с amo (company_mapping).", file=sys.stderr)
        sys.exit(1)

    primary_amo = pairs[0][1]  # ORDER BY is_primary DESC — первая строка = основная

    amo_company_ids = [p[1] for p in pairs]
    print(
        json.dumps(
            {
                "bitrix_contact_id": args.bitrix_contact_id,
                "amo_contact_id": amo_contact_id,
                "companies_bitrix_amo": [
                    {"bitrix_company_id": a, "amo_company_id": b, "is_primary": c} for a, b, c in pairs
                ],
                "chosen_primary_amo_company_id": primary_amo,
            },
            ensure_ascii=False,
            indent=2,
        )
    )

    if args.dry_run:
        main_cid, linked = None, set()
    else:
        main_cid, linked = get_contact_company_ids_from_amo(amo_contact_id)
    print(f"amo до: company_id={main_cid}, linked_company_ids={sorted(linked) if not args.dry_run else '—'}")

    # 1) Основная компания на контакте
    patch_contact_company_id(amo_contact_id, primary_amo, args.dry_run)

    # 2) Ровно одна дополнительная компания (ограничение amo — см. docstring)
    secondary = [cid for cid in amo_company_ids if cid != primary_amo]
    if secondary:
        if args.extra_amo_company_id is not None:
            if args.extra_amo_company_id not in secondary:
                print(
                    f"--extra-amo-company-id={args.extra_amo_company_id} не из списка дополнительных "
                    f"{secondary}, выход.",
                    file=sys.stderr,
                )
                sys.exit(1)
            chosen_extra = args.extra_amo_company_id
        else:
            chosen_extra = secondary[0]

        skipped = [cid for cid in secondary if cid != chosen_extra]
        print(
            f"Дополнительная связь (ровно одна): amo company_id={chosen_extra}. "
            f"Не попадут в links (только основная + 1 доп.): {skipped}"
        )
        if skipped:
            print(
                "Подсказка: повторите с другим --extra-amo-company-id или добавьте эти компании "
                "вручную / в кастомное поле.",
                file=sys.stderr,
            )

        ok = bulk_link_contact_to_one_company(amo_contact_id, chosen_extra, args.dry_run)
        if not ok and not args.dry_run:
            link_contact_on_company_card(chosen_extra, amo_contact_id, args.dry_run)
        patch_contact_company_id(amo_contact_id, primary_amo, args.dry_run)
    else:
        print("Дополнительных компаний нет (только основная).")

    if not args.dry_run:
        main_cid2, linked2 = get_contact_company_ids_from_amo(amo_contact_id)
        print(f"amo после: company_id={main_cid2}, linked_company_ids={sorted(linked2)}")

    cur.close()
    conn.close()
    print("Готово.")


if __name__ == "__main__":
    main()
