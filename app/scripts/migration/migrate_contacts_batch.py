import psycopg2
import os
import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL")


def get_headers():
    return {
        "Authorization": f"Bearer {os.getenv('AMOCRM_ACCESS_TOKEN')}",
        "Content-Type": "application/json"
    }


def find_contact_in_amo(bitrix_id):
    url = f"{BASE_URL}/api/v4/contacts"

    params = {
        "query": str(bitrix_id)
    }

    response = requests.get(url, headers=get_headers(), params=params)

    if response.status_code == 204:
        return None  # просто не найден

    if response.status_code != 200:
        print(f"SEARCH ERROR: status={response.status_code}, body={response.text}")
        return None

    data = response.json()
    contacts = data.get("_embedded", {}).get("contacts", [])

    for c in contacts:
        for field in c.get("custom_fields_values", []):
            if field.get("field_id") == 1594493:
                for v in field.get("values", []):
                    if v.get("value") == str(bitrix_id):
                        return c["id"]

    return None


conn = psycopg2.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD")
)

cur = conn.cursor()

cur.execute("""
SELECT DISTINCT ON (c.bitrix_id)
    c.bitrix_id,
    c.data->>'NAME',
    c.data->>'LAST_NAME',
    c.data->'PHONE',
    c.data->'EMAIL',
    l.company_id
FROM raw_contacts c
LEFT JOIN contact_company_links l 
    ON c.bitrix_id = l.contact_id
""")

rows = cur.fetchall()

# --- счетчики ---
total = len(rows)
created = 0
skip_mapping = 0
skip_amo = 0
errors = 0
processed = 0

print(f"TOTAL CONTACTS: {total}")

for row in rows:
    processed += 1

    bitrix_id, name, last_name, phones, emails, company_id = row

    # --- 1. mapping ---
    cur.execute("""
        SELECT amo_id FROM contact_mapping
        WHERE bitrix_id = %s
    """, (bitrix_id,))

    existing = cur.fetchone()

    if existing:
        skip_mapping += 1
        print("SKIP (mapping):", bitrix_id)
        continue

    # --- 2. Amo ---
    amo_existing_id = find_contact_in_amo(bitrix_id)

    if amo_existing_id:
        skip_amo += 1
        print("SKIP (amo exists):", bitrix_id)

        cur.execute("""
            INSERT INTO contact_mapping (bitrix_id, amo_id)
            VALUES (%s, %s)
            ON CONFLICT (bitrix_id) DO NOTHING
        """, (bitrix_id, amo_existing_id))

        conn.commit()
        continue

    # --- 3. payload ---
    full_name = f"{name or ''} {last_name or ''}".strip()

    payload = {
        "name": full_name,
        "custom_fields_values": [
            {
                "field_id": 1594493,
                "values": [{"value": str(bitrix_id)}]
            }
        ]
    }

    if phones:
        payload["custom_fields_values"].append({
            "field_code": "PHONE",
            "values": [
                {"value": p["VALUE"], "enum_code": "WORK"}
                for p in phones
            ]
        })

    if emails:
        payload["custom_fields_values"].append({
            "field_code": "EMAIL",
            "values": [
                {"value": e["VALUE"], "enum_code": "WORK"}
                for e in emails
            ]
        })

    # --- 4. create ---
    url = f"{BASE_URL}/api/v4/contacts"
    response = requests.post(url, headers=get_headers(), json=[payload])

    print(response.status_code, full_name)

    if response.status_code != 200:
        errors += 1
        print(response.text)
        continue

    created += 1

    contact_id = response.json()["_embedded"]["contacts"][0]["id"]

    # --- 5. mapping ---
    cur.execute("""
        INSERT INTO contact_mapping (bitrix_id, amo_id)
        VALUES (%s, %s)
        ON CONFLICT (bitrix_id) DO NOTHING
    """, (bitrix_id, contact_id))

    conn.commit()

    # --- 6. link ---
    if company_id:
        cur.execute("""
            SELECT amo_id
            FROM company_mapping
            WHERE bitrix_id = %s
        """, (company_id,))

        res = cur.fetchone()

        if res:
            amo_company_id = res[0]

            link_url = f"{BASE_URL}/api/v4/contacts/{contact_id}/link"

            link_data = [{
                "to_entity_id": amo_company_id,
                "to_entity_type": "companies"
            }]

            link_resp = requests.post(
                link_url,
                headers=get_headers(),
                json=link_data
            )

            print("LINK:", link_resp.status_code)

    # --- прогресс ---
    if processed % 10 == 0:
        print(f"""
=== PROGRESS ===
processed: {processed}/{total}
created: {created}
skip_mapping: {skip_mapping}
skip_amo: {skip_amo}
errors: {errors}
================
""")

# --- итог ---
print(f"""
=== FINAL STATS ===
TOTAL: {total}
created: {created}
skip_mapping: {skip_mapping}
skip_amo: {skip_amo}
errors: {errors}
==================
""")