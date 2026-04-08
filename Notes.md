Запуск 
python -m app.services.migration.loader
python -m app.services.bot_monitor.loader

# Дерево проекта
tree /F /A | findstr /V "__pycache__ venv .venv" > PROJECT_STRUCTURE.txt

▶️ Как запускать в бобре:
Ctrl + Enter → выполняет ТЕКУЩИЙ запрос (где курсор)
Alt + X → выполняет ВЕСЬ файл

docker exec -it crm_postgres psql -U postgres -d crm_migrator

