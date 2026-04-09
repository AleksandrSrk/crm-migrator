import requests
from time import sleep
from sqlalchemy import create_engine, text
import os
from psycopg2.extras import Json
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed


load_dotenv()
FAILED_CHATS = []

BASE_URL = os.getenv("BITRIX_BASE_URL") + "/" + os.getenv("BITRIX_WEBHOOK")

engine = create_engine(
    f"postgresql://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}@"
    f"{os.getenv('DB_HOST')}:{os.getenv('DB_PORT')}/{os.getenv('DB_NAME')}"
)


def fetch_chat_messages(chat_id):
    all_messages = []
    last_id = 0

    while True:
        params = {
            "DIALOG_ID": f"chat{chat_id}",
            "LIMIT": 50
        }

        if last_id:
            params["LAST_ID"] = last_id

        r = requests.get(f"{BASE_URL}/im.dialog.messages.get.json", params=params)
        data = r.json()

        messages = data.get("result", {}).get("messages", [])

        if not messages:
            break

        # только реальные сообщения
        real = [m for m in messages if m["author_id"] != 0]
        all_messages.extend(real)

        last_id = messages[-1]["id"]

        sleep(0.5)

    return all_messages


def save_messages(task_id, chat_id, messages):
    with engine.begin() as conn:
        print(f"  сохраняем {len(messages)} сообщений для задачи {task_id}")
        for m in messages:
            conn.execute(text("""
                INSERT INTO raw_task_chat_messages (
                    message_id,
                    task_id,
                    chat_id,
                    author_id,
                    text,
                    created_at,
                    raw
                )
                VALUES (
                    :message_id,
                    :task_id,
                    :chat_id,
                    :author_id,
                    :text,
                    :created_at,
                    :raw
                )
                ON CONFLICT (message_id) DO NOTHING
            """), {
                "message_id": m["id"],
                "task_id": task_id,
                "chat_id": chat_id,
                "author_id": m["author_id"],
                "text": m["text"],
                "created_at": m["date"],
                "raw": Json(m)
            })

def process_chat(task_id, chat_id, retries=3):
    for attempt in range(retries):
        try:
            messages = fetch_chat_messages(chat_id)

            print(f"  ✅ SUCCESS attempt {attempt+1} | чат {chat_id} → {len(messages)} сообщений")

            return task_id, chat_id, messages

        except Exception as e:
            print(f"  ⚠️ RETRY {attempt+1}/{retries} | чат {chat_id} | ошибка: {e}")
            sleep(1)

    # если все попытки провалились
    print(f"  ❌ FAILED | чат {chat_id} не удалось загрузить")

    FAILED_CHATS.append((task_id, chat_id))

    return task_id, chat_id, Exception("FAILED AFTER RETRIES")
    

        
def load_chat_messages():
    global FAILED_CHATS

    with engine.connect() as conn:
        tasks = conn.execute(text("""
            SELECT bitrix_id, (data->>'chatId')::int as chat_id
            FROM raw_tasks
            WHERE data->>'chatId' IS NOT NULL
            AND data->>'chatId' != ''
            AND data->>'chatId' != '0'
        """)).fetchall()

    print(f"Всего задач с чатами: {len(tasks)}")

    for i, t in enumerate(tasks, start=1):
        task_id = t.bitrix_id
        chat_id = t.chat_id

        print(f"\n[{i}/{len(tasks)}] Задача {task_id} | чат {chat_id}")

        task_id, chat_id, result = process_chat(task_id, chat_id)

        if isinstance(result, Exception):
            print(f"  ❌ ОШИБКА обработки | чат {chat_id}")
            continue

        print(f"  📩 найдено сообщений: {len(result)}")

        if result:
            save_messages(task_id, chat_id, result)

        sleep(0.5)  # КЛЮЧЕВОЕ — даём Bitrix отдышаться

    # ===== итог =====
    print("\n========== FAILED CHATS ==========")

    if FAILED_CHATS:
        print(f"Всего неудачных чатов: {len(FAILED_CHATS)}")

        for t_id, c_id in FAILED_CHATS[:50]:
            print(f"  задача {t_id} | чат {c_id}")
    else:
        print("Нет упавших чатов 🎉")


if __name__ == "__main__":
    load_chat_messages()