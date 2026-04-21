from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.api.widget import get_db  # reuse same DB dependency
from app.services.amo_sync import amo_get, iter_webhook_entities, upsert_company, upsert_contact, upsert_task


router = APIRouter(prefix="/amocrm", tags=["amocrm-webhook"])


def _verify_secret(secret: str | None) -> None:
    expected = (settings.AMOCRM_WEBHOOK_SECRET or "").strip()
    if not expected:
        return
    if (secret or "").strip() != expected:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")


async def _read_payload(request: Request) -> dict[str, Any]:
    # amo webhooks are usually x-www-form-urlencoded, but we also support JSON.
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        try:
            data = await request.json()
            if isinstance(data, dict):
                return data
        except Exception:
            return {}

    # form-encoded: keys like contacts[add][0][id]=...
    # FastAPI returns FormData; convert into nested dict roughly.
    form = await request.form()
    if not form:
        return {}

    # If amo sends a single key containing JSON (rare), detect it:
    if len(form) == 1:
        (k, v) = next(iter(form.items()))
        if isinstance(v, str) and v.strip().startswith("{") and v.strip().endswith("}"):
            try:
                import json

                j = json.loads(v)
                if isinstance(j, dict):
                    return j
            except Exception:
                pass

    # Minimal nesting builder for patterns: entity[action][idx][field]
    payload: dict[str, Any] = {}
    for key, value in form.items():
        if not isinstance(key, str):
            continue
        # split by brackets
        parts: list[str] = []
        buf = ""
        i = 0
        while i < len(key):
            ch = key[i]
            if ch == "[":
                if buf:
                    parts.append(buf)
                    buf = ""
                j = key.find("]", i + 1)
                if j == -1:
                    break
                parts.append(key[i + 1 : j])
                i = j + 1
            else:
                buf += ch
                i += 1
        if buf:
            parts.append(buf)
        if not parts:
            continue

        cur: Any = payload
        for pi, p in enumerate(parts):
            last = pi == (len(parts) - 1)
            if last:
                if isinstance(cur, dict):
                    cur[p] = value
                break
            if isinstance(cur, dict):
                if p not in cur or not isinstance(cur[p], dict):
                    cur[p] = {}
                cur = cur[p]
            else:
                break
    return payload


@router.post("/webhook")
async def amocrm_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    secret: str | None = Query(None),
):
    _verify_secret(secret)
    payload = await _read_payload(request)
    if not payload:
        return Response(status_code=200)

    items = iter_webhook_entities(payload)
    for et, entity_payload in items:
        # Some amo webhooks send legacy payloads where entity is inside "contacts"
        # but has a `type` field ("company" | "contact"). Normalize here.
        legacy_type = (entity_payload.get("type") or "").strip().lower() if isinstance(entity_payload, dict) else ""
        if legacy_type == "company":
            et = "companies"
        elif legacy_type == "contact":
            et = "contacts"
        elif legacy_type == "task":
            et = "tasks"

        # Webhook payload may be partial; fetch full entity by id when possible.
        full: dict[str, Any] | None = None
        try:
            eid = entity_payload.get("id")
            if eid:
                full = await amo_get(et, int(eid))
        except Exception:
            full = None
        data = full or entity_payload
        if et == "companies":
            await upsert_company(db, data)
        elif et == "contacts":
            await upsert_contact(db, data)
        elif et == "tasks":
            await upsert_task(db, data)

    await db.commit()
    return {"ok": True, "processed": len(items)}


@router.head("/webhook")
async def amocrm_webhook_head() -> Response:
    # Some checkers probe endpoints.
    return Response(status_code=200)

