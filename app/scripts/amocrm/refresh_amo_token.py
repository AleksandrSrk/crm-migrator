import requests
import os
from dotenv import load_dotenv

load_dotenv()

url = "https://infoalfa1ru.amocrm.ru/oauth2/access_token"

payload = {
    "client_id": os.getenv("AMOCRM_CLIENT_ID"),
    "client_secret": os.getenv("AMOCRM_CLIENT_SECRET"),
    "grant_type": "refresh_token",
    "refresh_token": os.getenv("AMOCRM_REFRESH_TOKEN"),
    "redirect_uri": os.getenv("AMOCRM_REDIRECT_URI"),
}

response = requests.post(url, json=payload)

print(response.status_code)
print(response.text)

import json

data = response.json()

access_token = data["access_token"]
refresh_token = data["refresh_token"]

# читаем .env
with open(".env", "r", encoding="utf-8") as f:
    lines = f.readlines()

# переписываем токены
with open(".env", "w", encoding="utf-8") as f:
    for line in lines:
        if line.startswith("AMOCRM_ACCESS_TOKEN="):
            f.write(f"AMOCRM_ACCESS_TOKEN={access_token}\n")
        elif line.startswith("AMOCRM_REFRESH_TOKEN="):
            f.write(f"AMOCRM_REFRESH_TOKEN={refresh_token}\n")
        else:
            f.write(line)

print("TOKENS UPDATED")