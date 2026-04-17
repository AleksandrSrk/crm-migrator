import requests
import os
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

headers = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}

url = f"{BASE_URL}/api/v4/account"

response = requests.get(url, headers=headers)

print(response.status_code)
print(response.text)