import psycopg2
import json
import os
from dotenv import load_dotenv

load_dotenv()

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
WHERE c.bitrix_id = 23856;
""")

row = cur.fetchone()

bitrix_id, name, last_name, phones, emails, company_id = row

# имя
full_name = f"{name or ''} {last_name or ''}".strip()

# телефоны
phone_values = []
if phones:
    for p in phones:
        phone_values.append({
            "value": p["VALUE"],
            "enum_code": "WORK"
        })

# email
email_values = []
if emails:
    for e in emails:
        email_values.append({
            "value": e["VALUE"],
            "enum_code": "WORK"
        })

# payload
payload = {
    "name": full_name,
    "custom_fields_values": [
        {
            "field_id": 1594493,  # bitrix_contact_id
            "values": [{"value": str(bitrix_id)}]
        }
    ]
}

# добавляем телефоны
if phone_values:
    payload["custom_fields_values"].append({
        "field_code": "PHONE",
        "values": phone_values
    })

# добавляем email
if email_values:
    payload["custom_fields_values"].append({
        "field_code": "EMAIL",
        "values": email_values
    })

# получаем amo_id компании
if company_id:
    cur.execute("""
    SELECT amo_id
    FROM company_mapping
    WHERE bitrix_id = %s
    """, (company_id,))
    
    res = cur.fetchone()
    amo_company_id = res[0] if res else None

    if amo_company_id:
        payload["_embedded"] = {
            "companies": [
                {"id": amo_company_id}
            ]
        }

print(json.dumps(payload, indent=2, ensure_ascii=False))