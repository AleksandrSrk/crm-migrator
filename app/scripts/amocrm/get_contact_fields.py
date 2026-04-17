import requests
import os
from dotenv import load_dotenv

load_dotenv()

url = f"{os.getenv('AMOCRM_BASE_URL')}/api/v4/contacts/custom_fields"

headers = {
    "Authorization": f"Bearer {os.getenv('AMOCRM_ACCESS_TOKEN')}"
}

response = requests.get(url, headers=headers)

print(response.status_code)
print(response.text)