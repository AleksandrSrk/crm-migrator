import requests
import os
from dotenv import load_dotenv

load_dotenv()

BASE = os.getenv("AMOCRM_BASE_URL")
TOKEN = os.getenv("AMOCRM_ACCESS_TOKEN")

HEADERS = {
    "Authorization": f"Bearer {TOKEN}"
}

def get_all_tasks():
    tasks = []
    page = 1

    while True:
        url = f"{BASE}/api/v4/tasks?page={page}&limit=250"
        r = requests.get(url, headers=HEADERS)

        if r.status_code != 200:
            print("ERROR GET:", r.text)
            break

        data = r.json().get("_embedded", {}).get("tasks", [])
        if not data:
            break

        tasks.extend(data)
        print(f"loaded page {page}, total: {len(tasks)}")
        page += 1

    return tasks


def delete_task(task_id):
    url = f"{BASE}/api/v4/tasks/{task_id}"
    r = requests.delete(url, headers=HEADERS)
    print(f"DELETE {task_id} → {r.status_code}")


tasks = get_all_tasks()

print(f"\nTOTAL TASKS: {len(tasks)}\n")

for t in tasks:
    delete_task(t["id"])