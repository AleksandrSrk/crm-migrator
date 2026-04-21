from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import update

from app.core.config import settings
from app.models.db.amo_company import AmoCompany
from app.models.db.amo_contact import AmoContact
from app.models.db.amo_task import AmoTask
from app.models.db.widget_task import WidgetTask
from app.utils.amo_fields import (
    extract_emails,
    extract_inn,
    extract_messengers,
    extract_phones,
    safe_get_str,
)

_AMO_ACCESS_TOKEN_OVERRIDE: str | None = None
_AMO_REFRESH_TOKEN_OVERRIDE: str | None = None


def _amo_token() -> str:
    return _AMO_ACCESS_TOKEN_OVERRIDE or settings.AMOCRM_ACCESS_TOKEN or settings.AMOCRM_TOKEN or ""


async def _amo_refresh_token() -> bool:
    global _AMO_ACCESS_TOKEN_OVERRIDE, _AMO_REFRESH_TOKEN_OVERRIDE
    base = settings.AMOCRM_BASE_URL.rstrip("/")
    client_id = settings.AMOCRM_CLIENT_ID
    client_secret = settings.AMOCRM_CLIENT_SECRET
    refresh = _AMO_REFRESH_TOKEN_OVERRIDE or settings.AMOCRM_REFRESH_TOKEN
    redirect_uri = settings.AMOCRM_REDIRECT_URI or ""
    if not (base and client_id and client_secret and refresh):
        return False
    url = f"{base}/oauth2/access_token"
    payload = {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "redirect_uri": redirect_uri,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
    except Exception:
        return False
    if r.status_code >= 400:
        return False
    try:
        data = r.json()
    except Exception:
        return False
    access = data.get("access_token")
    refresh2 = data.get("refresh_token")
    if not access or not refresh2:
        return False
    _AMO_ACCESS_TOKEN_OVERRIDE = str(access)
    _AMO_REFRESH_TOKEN_OVERRIDE = str(refresh2)
    return True


async def amo_get(entity_type: str, amo_id: int) -> dict[str, Any] | None:
    """
    Fetch full entity payload from amo API by id.
    entity_type: contacts|companies|tasks
    """
    base = settings.AMOCRM_BASE_URL.rstrip("/")
    token = _amo_token()
    if not base or not token:
        return None
    url = f"{base}/api/v4/{entity_type}/{int(amo_id)}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            r = await client.get(url, headers=headers)
            if r.status_code == 401 and await _amo_refresh_token():
                headers = {"Authorization": f"Bearer {_amo_token()}"}
                r = await client.get(url, headers=headers)
            if r.status_code != 200:
                return None
            j = r.json()
            return j if isinstance(j, dict) else None
    except Exception:
        return None


async def upsert_company(db: AsyncSession, raw: dict[str, Any]) -> None:
    # Guard against legacy webhook misrouting
    if str(raw.get("type") or "").strip().lower() == "contact":
        return
    amo_id = raw.get("id")
    if not amo_id:
        return
    amo_id = int(amo_id)

    res = await db.execute(select(AmoCompany).where(AmoCompany.amo_id == amo_id))
    row = res.scalar_one_or_none()
    if not row:
        row = AmoCompany(amo_id=amo_id)
        db.add(row)

    row.name = safe_get_str(raw, "name")
    row.inn = extract_inn(raw)
    row.phones = extract_phones(raw)
    row.emails = extract_emails(raw)
    # address/director are account-specific fields; keep in raw for now
    row.raw = raw


async def upsert_contact(db: AsyncSession, raw: dict[str, Any]) -> None:
    # Guard against legacy webhook misrouting
    if str(raw.get("type") or "").strip().lower() == "company":
        return
    amo_id = raw.get("id")
    if not amo_id:
        return
    amo_id = int(amo_id)

    res = await db.execute(select(AmoContact).where(AmoContact.amo_id == amo_id))
    row = res.scalar_one_or_none()
    if not row:
        row = AmoContact(amo_id=amo_id)
        db.add(row)

    row.name = safe_get_str(raw, "name")
    row.phones = extract_phones(raw)
    row.emails = extract_emails(raw)
    row.messengers = extract_messengers(raw)
    row.raw = raw


async def upsert_task(db: AsyncSession, raw: dict[str, Any]) -> None:
    amo_id = raw.get("id")
    if not amo_id:
        return
    amo_id = int(amo_id)

    res = await db.execute(select(AmoTask).where(AmoTask.amo_id == amo_id))
    row = res.scalar_one_or_none()
    if not row:
        row = AmoTask(amo_id=amo_id)
        db.add(row)

    row.text = safe_get_str(raw, "text")
    row.complete_till = raw.get("complete_till")
    row.responsible_id = raw.get("responsible_user_id")
    row.entity_type = safe_get_str(raw, "entity_type")
    row.entity_id = raw.get("entity_id")
    row.is_completed = raw.get("is_completed")
    row.raw = raw

    # Keep widget_tasks flag in sync too (if task exists in widget cache).
    try:
        is_completed = bool(raw.get("is_completed") is True)
        await db.execute(
            update(WidgetTask)
            .where(WidgetTask.amo_task_id == amo_id)
            .values(is_completed=is_completed)
        )
    except Exception:
        pass


def iter_webhook_entities(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """
    Returns list of (entity_type, entity_payload) for add/update actions.
    Payload format is described in amo docs; sometimes it's list, sometimes dict with numeric keys.
    """
    out: list[tuple[str, dict[str, Any]]] = []
    for et in ("contacts", "companies", "tasks", "task"):
        block = payload.get(et)
        if not isinstance(block, dict):
            continue
        for action in ("add", "update", "delete", "restore", "status", "responsible", "add_task", "update_task", "delete_task"):
            items = block.get(action)
            if items is None:
                continue
            # items can be list[dict] or dict[str,dict]
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        out.append(("tasks" if et == "task" else et, it))
            elif isinstance(items, dict):
                for _k, it in items.items():
                    if isinstance(it, dict):
                        out.append(("tasks" if et == "task" else et, it))
    return out

