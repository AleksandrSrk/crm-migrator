Запуск 
python -m app.services.migration.loader
python -m app.services.bot_monitor.loader
python scripts/load_chat_messages.py

# Дерево проекта
tree /F /A | findstr /V "__pycache__ venv .venv" > PROJECT_STRUCTURE.txt

tree /F /A | findstr /V /C:"__pycache__" /C:"venv" /C:".venv" > PROJECT_STRUCTURE_CLEAN.txt

tree /A /F | findstr /V "__pycache__" | findstr /V ".pyc" | findstr /V "venv" | findstr /V ".venv" > PROJECT_STRUCTURE_CLEAN.txt
# 

tree app /F /A | findstr /V "__pycache__ .pyc" > APP_STRUCTURE.txt

▶️ Как запускать в бобре:
Ctrl + Enter → выполняет ТЕКУЩИЙ запрос (где курсор)
Alt + X → выполняет ВЕСЬ файл

docker exec -it crm_postgres psql -U postgres -d crm_migrator

Вот коротко, только суть — без воды.

---

# ⚠️ ОСОБЕННОСТИ BITRIX (ДЛЯ БУДУЩИХ ЧАТОВ)

## 1. Связи задач с CRM

```text
НЕ UF_CRM_TASK
А: data->'ufCrmTask'
```

```text
формат: ["CO_14328", "L_123", ...]
```

👉 искать только через:

```sql
data->'ufCrmTask' @> '["CO_ID"]'::jsonb
```

---

## 2. Комментарии задач = 2 источника

```text
1. raw_task_comments  → старые (forum)
2. raw_task_chat_messages → новые (чат)
```

👉 ОБЯЗАТЕЛЬНО объединять

---

## 3. Chat сообщения

```text
author_id = 0 → системные (НЕ нужны)
author_id != 0 → реальные (нужны)
```

👉 иначе получишь “0 сообщений”

---

## 4. В chat почти нет данных

```text
95% чатов пустые или системные
```

👉 основа истории = forum_comments

---

## 5. ON CONFLICT

```text
повторный запуск НЕ добавляет данные
```

👉 дубли автоматически отсекаются

---

## 6. JSON поля

```text
всё хранится как есть (camelCase)
```

👉 использовать:

```sql
data->>'title'
data->>'description'
data->'ufCrmTask'
```

НЕ придумывать названия

---

## 7. Связи контактов

```text
contact_company_links может содержать дубли
```

👉 всегда делать DISTINCT

---

# 💥 КЛЮЧЕВОЕ

```text
Bitrix = несколько источников данных
```

👉 всегда:

```text
объединять → проверять → не доверять одному полю
```

---

Если по-простому:

```text
forum = основа
chat = бонус
ufCrmTask = связь с CRM
```

---

Готов. Если хочешь дальше — следующий шаг: собрать единый timeline задачи.
