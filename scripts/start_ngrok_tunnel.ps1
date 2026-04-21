# Запуск HTTPS-туннеля ngrok к локальному API (порт 8000).
# Сначала в другом окне: uvicorn app.main:app --host 127.0.0.1 --port 8000
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root
& (Join-Path $root "venv\Scripts\python.exe") (Join-Path $root "scripts\ngrok_tunnel.py")
