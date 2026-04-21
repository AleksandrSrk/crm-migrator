# Task Comments widget (amo/Kommo)

Этот виджет добавляет **комментарии к задачам amo/Kommo**, которые хранятся **в нашей Postgres БД** (а не в amo).

## Что лежит в этой папке

- `manifest.json` — манифест виджета для amo/Kommo
- `script.js` — фронтенд виджета (AMD `define(["jquery"], ...)`)
- `style.css` — стили виджета
- `i18n/` — локализации
- `images/` — обязательные PNG (генерируются скриптом)
- `dist/widget.zip` — архив для установки (генерируется скриптом)

## Сборка архива для установки

Из корня репозитория:

```powershell
.\scripts\build_amo_widget_zip.ps1
```

Готовый архив появится в `widgets/amo/task-comments/dist/widget.zip`.

## Настройки в amo/Kommo

После установки откройте настройки виджета и заполните:

- **API Base URL**: базовый URL нашего backend API (например, ngrok/домен)
- **API Key**: тот же ключ, что `WIDGET_API_KEY` в `.env` backend

## Backend API (что ожидает фронт)

Все запросы идут с заголовком `X-API-Key`.

- `GET /widget/health`
- `GET /widget/tasks/{amo_task_id}`
- `PATCH /widget/tasks/{amo_task_id}`
- `DELETE /widget/tasks/{amo_task_id}`
- `GET /widget/tasks/{amo_task_id}/comments?limit=30&before_id=123`
- `POST /widget/tasks/{amo_task_id}/comments`
- `PATCH /widget/comments/{comment_id}`
- `DELETE /widget/comments/{comment_id}`

