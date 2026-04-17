import requests
import os
import json
from dotenv import load_dotenv
import psycopg2

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

headers = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}

conn = psycopg2.connect(
    host="localhost",
    port=5433,
    dbname="crm_migrator",
    user="postgres",
    password="postgres"
)

cur = conn.cursor()

# берём 10 компаний, которых ещё нет в mapping
cur.execute("""
SELECT c.bitrix_id, c.data->>'TITLE', r.inn
FROM raw_companies c
LEFT JOIN raw_requisites r ON c.bitrix_id = r.company_id
LEFT JOIN company_mapping m ON c.bitrix_id = m.bitrix_id
WHERE m.bitrix_id IS NULL
""")

rows = cur.fetchall()

for row in rows:
    bitrix_id, title, inn = row

    payload = {
        "name": title,
        "custom_fields_values": [
            {
                "field_id": 1514398,
                "values": [{"value": str(bitrix_id)}]
            }
        ]
    }

    if inn:
        payload["custom_fields_values"].append({
            "field_id": 1514348,
            "values": [{"value": inn}]
        })

    response = requests.post(
        f"{BASE_URL}/api/v4/companies",
        headers=headers,
        json=[payload]
    )

    print(response.status_code, title)

    if response.status_code == 200:
        data = response.json()
        amo_id = data["_embedded"]["companies"][0]["id"]

        cur.execute(
            "INSERT INTO company_mapping (bitrix_id, amo_id) VALUES (%s, %s)",
            (bitrix_id, amo_id)
        )
        conn.commit()

cur.close()
conn.close()