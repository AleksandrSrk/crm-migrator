from __future__ import annotations

import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

# Ensure repo root in path
_repo_root = Path(__file__).resolve().parents[3]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

load_dotenv()


def main() -> None:
    base = (os.getenv("AMOCRM_BASE_URL") or "").rstrip("/")
    token = os.getenv("AMOCRM_ACCESS_TOKEN") or os.getenv("AMOCRM_TOKEN")
    public = (os.getenv("WIDGET_PUBLIC_BASE_URL") or "").rstrip("/")
    secret = (os.getenv("AMOCRM_WEBHOOK_SECRET") or "").strip()

    if not base or not token or not public:
        raise SystemExit("Missing AMOCRM_BASE_URL / AMOCRM_ACCESS_TOKEN / WIDGET_PUBLIC_BASE_URL in .env")

    dest = f"{public}/amocrm/webhook"
    if secret:
        dest = f"{dest}?secret={secret}"

    # Events we want for bidirectional 'amo -> our DB' mirror
    settings = [
        "add_contact",
        "update_contact",
        "delete_contact",
        "restore_contact",
        "add_company",
        "update_company",
        "delete_company",
        "restore_company",
        "add_task",
        "update_task",
        "delete_task",
    ]

    url = f"{base}/api/v4/webhooks"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    r = requests.post(url, headers=headers, json={"destination": dest, "settings": settings}, timeout=30)
    print("POST", url)
    print("destination:", dest)
    print("status:", r.status_code)
    if r.text:
        print(r.text[:2000])


if __name__ == "__main__":
    main()

