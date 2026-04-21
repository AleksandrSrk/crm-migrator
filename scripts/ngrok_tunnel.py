"""
HTTPS-туннель к локальному uvicorn для поля «API Base URL» в amoCRM.
Нужен бесплатный токен: https://dashboard.ngrok.com/get-started/your-authtoken
Положите в .env: NGROK_AUTHTOKEN=...
Запуск: venv\\Scripts\\python scripts/ngrok_tunnel.py
Uvicorn отдельно: uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import os
import sys
import time

from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    port = int(os.environ.get("UVICORN_PORT", "8000"))
    token = (os.environ.get("NGROK_AUTHTOKEN") or "").strip()
    if not token:
        print(
            "Добавьте в .env строку NGROK_AUTHTOKEN=... "
            "(взять: https://dashboard.ngrok.com/get-started/your-authtoken)",
            file=sys.stderr,
        )
        sys.exit(1)

    from pyngrok import conf, ngrok

    conf.get_default().auth_token = token
    host = (os.environ.get("NGROK_DOMAIN") or "").strip()
    addr = f"127.0.0.1:{port}"
    if host:
        tunnel = ngrok.connect(addr, bind_tls=True, hostname=host)
    else:
        tunnel = ngrok.connect(addr, bind_tls=True)
    url = tunnel.public_url.rstrip("/")

    print()
    print(">>> Скопируйте в amoCRM → виджет → API Base URL:")
    print(url)
    print(">>> API Key: как в WIDGET_API_KEY в .env (например dev)")
    print()
    print(f"Ожидаю uvicorn на 127.0.0.1:{port}. Остановка туннеля: Ctrl+C")
    print()
    try:
        while True:
            time.sleep(600)
    except KeyboardInterrupt:
        pass
    finally:
        ngrok.kill()


if __name__ == "__main__":
    main()
