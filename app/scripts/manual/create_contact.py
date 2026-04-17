import requests
import json
import os
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL")


def refresh_token():
    url = f"{BASE_URL}/oauth2/access_token"

    payload = {
        "client_id": os.getenv("AMOCRM_CLIENT_ID"),
        "client_secret": os.getenv("AMOCRM_CLIENT_SECRET"),
        "grant_type": "refresh_token",
        "refresh_token": os.getenv("AMOCRM_REFRESH_TOKEN"),
        "redirect_uri": os.getenv("AMOCRM_REDIRECT_URI"),
    }

    response = requests.post(url, json=payload)
    data = response.json()

    access_token = data["access_token"]
    refresh_token = data["refresh_token"]

    # обновляем .env
    with open(".env", "r", encoding="utf-8") as f:
        lines = f.readlines()

    with open(".env", "w", encoding="utf-8") as f:
        for line in lines:
            if line.startswith("AMOCRM_ACCESS_TOKEN="):
                f.write(f"AMOCRM_ACCESS_TOKEN={access_token}\n")
            elif line.startswith("AMOCRM_REFRESH_TOKEN="):
                f.write(f"AMOCRM_REFRESH_TOKEN={refresh_token}\n")
            else:
                f.write(line)

    return access_token


def get_headers():
    return {
        "Authorization": f"Bearer {os.getenv('AMOCRM_ACCESS_TOKEN')}",
        "Content-Type": "application/json"
    }


url = f"{BASE_URL}/api/v4/contacts"

with open("app/fixtures/payloads/test_contact_payload.json", "r", encoding="utf-8") as f:
    data = json.load(f)
# print(json.dumps(data, indent=2, ensure_ascii=False))
response = requests.post(url, headers=get_headers(), json=[data])
contact_id = response.json()["_embedded"]["contacts"][0]["id"]

link_url = f"{BASE_URL}/api/v4/contacts/{contact_id}/link"

link_data = [
    {
        "to_entity_id": 96270587,
        "to_entity_type": "companies"
    }
]

link_response = requests.post(link_url, headers=get_headers(), json=link_data)

print("LINK:", link_response.status_code, link_response.text)
print(json.dumps(data, indent=2, ensure_ascii=False))
# если токен умер → обновляем и повторяем
if response.status_code == 401:
    print("REFRESH TOKEN...")
    new_token = refresh_token()

    # важно: перезагрузить env
    load_dotenv(override=True)

    response = requests.post(url, headers=get_headers(), json=[data])

print(response.status_code)
print(response.text)