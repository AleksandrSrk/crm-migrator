import requests
import os
import json
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

headers = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}

# читаем payload
with open("app/fixtures/payloads/test_payload.json", "r", encoding="utf-8") as f:
    payload = json.load(f)

url = f"{BASE_URL}/api/v4/companies"

response = requests.post(url, headers=headers, json=[payload])

print(response.status_code)
print(response.text)