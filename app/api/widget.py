from __future__ import annotations

import asyncio
import os
import base64
import json
from typing import Annotated, Any, Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.models.db.widget_comment import WidgetComment
from app.models.db.widget_task import WidgetTask
from app.utils.text import normalize_text


router = APIRouter(prefix="/widget", tags=["widget"])


@router.get("/health")
async def widget_health() -> dict:
    # Some clients (including integration checkers) may probe this URL without auth.
    return {"status": "ok"}


@router.head("/health")
async def widget_health_head() -> Response:
    return Response(status_code=200)


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session


def require_api_key(x_api_key: Annotated[Optional[str], Header()] = None) -> None:
    if not settings.WIDGET_API_KEY:
        return
    if x_api_key != settings.WIDGET_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")


class CommentOut(BaseModel):
    id: int
    task_id: int
    author_id: Optional[int] = None
    author_name: Optional[str] = None
    text: str
    is_deleted: bool
    created_at: str
    updated_at: str


class CommentCreate(BaseModel):
    text: str
    author_id: Optional[int] = None


class CommentUpdate(BaseModel):
    text: str


class TaskOut(BaseModel):
    amo_task_id: int
    entity_type: Optional[str] = None
    entity_id: Optional[int] = None
    entity_name: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[int] = None
    responsible_id: Optional[int] = None
    complete_till: Optional[int] = None
    is_completed: Optional[bool] = None
    is_deleted: bool


class TaskUpdate(BaseModel):
    # amo tasks primary field is "text" (we keep title+description inside it)
    text: str
    complete_till: Optional[int] = None
    responsible_id: Optional[int] = None
    is_completed: Optional[bool] = None


async def _get_or_create_widget_task(db: AsyncSession, amo_task_id: int) -> WidgetTask:
    res = await db.execute(select(WidgetTask).where(WidgetTask.amo_task_id == amo_task_id))
    task = res.scalar_one_or_none()
    if task:
        return task
    try:
        task = WidgetTask(amo_task_id=amo_task_id, raw={})
        db.add(task)
        await db.flush()
        return task
    except Exception:
        await db.rollback()
        res = await db.execute(select(WidgetTask).where(WidgetTask.amo_task_id == amo_task_id))
        return res.scalar_one()


# Token override allows refresh during runtime without restarting the app.
_AMO_ACCESS_TOKEN_OVERRIDE: str | None = None
_AMO_REFRESH_TOKEN_OVERRIDE: str | None = None


def _amo_token() -> str:
    # Prefer long-lived token (AMOCRM_TOKEN) when present: it often has fewer scope quirks
    # than OAuth JWT access_token for some accounts/operations (e.g. DELETE task).
    token = _AMO_ACCESS_TOKEN_OVERRIDE or settings.AMOCRM_TOKEN or settings.AMOCRM_ACCESS_TOKEN
    if not token:
        raise HTTPException(status_code=500, detail="AMO token is not configured")
    return token


def _amo_api_base() -> str:
    """
    API base URL for /api/v4/* calls.

    amo access_token is a JWT that may include api_domain, e.g. https://api-b.amocrm.ru.
    Some accounts/regions require using that API domain for certain methods.
    Fallback to AMOCRM_BASE_URL (account subdomain).
    """
    base = settings.AMOCRM_BASE_URL.rstrip("/")
    token = _amo_token()
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return base
        payload_b64 = parts[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)  # pad base64url
        payload_raw = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        payload = json.loads(payload_raw.decode("utf-8", errors="replace"))
        api_domain = str(payload.get("api_domain") or "").strip()
        if api_domain.startswith("http"):
            return api_domain.rstrip("/")
    except Exception:
        return base
    return base


def _amo_headers() -> dict[str, str]:
    """
    Base headers for amo API. Optionally impersonate another amo user (admin token required).
    https://www.amocrm.ru/developers/content/oauth/scopes
    """
    h: dict[str, str] = {
        "Authorization": f"Bearer {_amo_token()}",
        "Content-Type": "application/json",
    }
    uid = settings.AMOCRM_API_CONTEXT_USER_ID
    if uid is not None:
        h["X-Context-User-ID"] = str(int(uid))
    return h


async def _amo_refresh_token() -> bool:
    """
    Refresh amoCRM access token (best-effort). Keeps tokens in-memory for this process.
    """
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
        async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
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
    # keep process env aligned (useful for debugging)
    os.environ["AMOCRM_ACCESS_TOKEN"] = _AMO_ACCESS_TOKEN_OVERRIDE
    os.environ["AMOCRM_REFRESH_TOKEN"] = _AMO_REFRESH_TOKEN_OVERRIDE
    return True


async def _amo_request(
    method: str, path: str, *, json: Any | None = None, timeout_s: float = 15.0
) -> dict:
    base = _amo_api_base()
    headers = _amo_headers()
    url = f"{base}{path}"
    async with httpx.AsyncClient(timeout=timeout_s, trust_env=False) as client:
        r = await client.request(method, url, headers=headers, json=json)
        if r.status_code == 401:
            if await _amo_refresh_token():
                headers = _amo_headers()
                r = await client.request(method, url, headers=headers, json=json)
        if r.status_code == 204:
            return {}
        if r.status_code >= 400:
            raise HTTPException(status_code=502, detail={"amo_status": r.status_code, "amo_body": r.text})
        return r.json()


async def _amo_request_with_client(
    client: httpx.AsyncClient, method: str, path: str, *, json: Any | None = None
) -> dict:
    base = _amo_api_base()
    headers = _amo_headers()
    url = f"{base}{path}"
    r = await client.request(method, url, headers=headers, json=json)
    if r.status_code == 401:
        if await _amo_refresh_token():
            headers = _amo_headers()
            r = await client.request(method, url, headers=headers, json=json)
    if r.status_code == 204:
        return {}
    if r.status_code >= 400:
        raise HTTPException(status_code=502, detail={"amo_status": r.status_code, "amo_body": r.text})
    return r.json()


async def _amo_delete_task(amo_task_id: int, *, timeout_s: float = 20.0) -> None:
    """
    DELETE /api/v4/tasks/{id} — отдельная ветка: amo часто отвечает 403 Invalid scope
    (ограниченный OAuth у пользователя / старый scope у интеграции).
    """
    base = _amo_api_base()
    url = f"{base}/api/v4/tasks/{amo_task_id}"
    headers = _amo_headers()
    async with httpx.AsyncClient(timeout=timeout_s, trust_env=False) as client:
        r = await client.request("DELETE", url, headers=headers)
        if r.status_code == 401:
            if await _amo_refresh_token():
                headers = _amo_headers()
                r = await client.request("DELETE", url, headers=headers)
    if r.status_code in (200, 204):
        return
    if r.status_code == 403:
        raise HTTPException(
            status_code=403,
            detail=(
                "amoCRM отклонил удаление задачи (403). Чаще всего это не «логика виджета», а доступ интеграции: "
                "недостаточный scope / выдали интеграцию не администратором / старые ограниченные разрешения. "
                "Проверьте: в amo отключите интеграцию и выдайте доступ заново администратором; либо в .env задайте "
                "AMOCRM_API_CONTEXT_USER_ID — numeric id пользователя-админа (заголовок X-Context-User-ID, см. документацию amo по OAuth). "
                f"Тело ответа amo: {r.text[:800]}"
            ),
        )
    raise HTTPException(
        status_code=502,
        detail={"amo_status": r.status_code, "amo_body": r.text},
    )


def _split_text_to_title_desc(text: str) -> tuple[str | None, str | None]:
    """
    amo task has a single 'text'. For UI we keep a pseudo-title (first line) and
    description (rest). This is intentionally simple and stable.
    """
    s = normalize_text(text)
    if not s:
        return None, None
    if "\n" not in s:
        return s, None
    first, rest = s.split("\n", 1)
    return first.strip() or None, rest.strip() or None


async def _refresh_task_from_amo(db: AsyncSession, task: WidgetTask) -> WidgetTask:
    # Keep UI responsive: tasks fetch should not hang for long.
    data = await _amo_request("GET", f"/api/v4/tasks/{task.amo_task_id}", timeout_s=10.0)
    title, desc = _split_text_to_title_desc(data.get("text") or "")
    task.raw = data or {}
    task.title = title
    task.description = desc
    task.complete_till = data.get("complete_till")
    task.responsible_id = data.get("responsible_user_id")
    task.entity_id = data.get("entity_id")
    task.entity_type = data.get("entity_type")
    task.is_completed = bool(data.get("is_completed") is True)
    return task


def _entity_name_from_payload(entity_type: str, payload: dict) -> str | None:
    # amo entities usually have "name"
    name = payload.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    # contacts may have first/last name
    fn = payload.get("first_name")
    ln = payload.get("last_name")
    if isinstance(fn, str) or isinstance(ln, str):
        s = " ".join([x.strip() for x in [str(fn or "").strip(), str(ln or "").strip()] if x.strip()])
        return s or None
    return None


async def _fetch_entity_name(entity_type: str | None, entity_id: int | None) -> str | None:
    if not entity_type or not entity_id:
        return None
    et = str(entity_type).strip().lower()
    # normalize singular to plural paths
    if et == "contact":
        et = "contacts"
    elif et == "company":
        et = "companies"
    elif et == "lead":
        et = "leads"
    elif et == "customer":
        et = "customers"
    if et not in {"contacts", "companies", "leads", "customers"}:
        return None
    try:
        # Non-critical enrichment: keep this very fast.
        payload = await _amo_request("GET", f"/api/v4/{et}/{entity_id}", timeout_s=4.0)
        if isinstance(payload, dict):
            return _entity_name_from_payload(et, payload)
    except Exception:
        # Non-critical enrichment
        return None
    return None


def _user_name_from_payload(payload: dict) -> str | None:
    name = payload.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    # fallback for some payloads
    fn = payload.get("first_name")
    ln = payload.get("last_name")
    if isinstance(fn, str) or isinstance(ln, str):
        s = " ".join([x.strip() for x in [str(fn or "").strip(), str(ln or "").strip()] if x.strip()])
        return s or None
    return None


async def _fetch_user_name_with_client(client: httpx.AsyncClient, user_id: int) -> str | None:
    try:
        payload = await _amo_request_with_client(client, "GET", f"/api/v4/users/{user_id}")
        if isinstance(payload, dict):
            return _user_name_from_payload(payload)
    except Exception:
        return None
    return None


@router.get("/tasks/{amo_task_id}", dependencies=[Depends(require_api_key)])
async def get_task(
    amo_task_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await _get_or_create_widget_task(db, amo_task_id)
    # Important: never block UI indefinitely on amo slowness.
    # If amo fails, return cached DB task (comments UI still works).
    try:
        task = await _refresh_task_from_amo(db, task)
    except Exception:
        pass

    entity_name: str | None = None
    try:
        entity_name = await _fetch_entity_name(task.entity_type, task.entity_id)
    except Exception:
        entity_name = None
    await db.commit()
    return TaskOut(
        amo_task_id=task.amo_task_id,
        entity_type=task.entity_type,
        entity_id=task.entity_id,
        entity_name=entity_name,
        title=task.title,
        description=task.description,
        status=task.status,
        responsible_id=task.responsible_id,
        complete_till=task.complete_till,
        is_completed=task.is_completed,
        is_deleted=task.is_deleted,
    )


@router.patch("/tasks/{amo_task_id}", dependencies=[Depends(require_api_key)])
async def update_task(
    amo_task_id: int,
    payload: TaskUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await _get_or_create_widget_task(db, amo_task_id)
    text = normalize_text(payload.text)
    if not text:
        raise HTTPException(status_code=422, detail="Empty text")

    amo_payload: dict[str, Any] = {"text": text}
    if payload.complete_till is not None:
        amo_payload["complete_till"] = payload.complete_till
    if payload.responsible_id is not None:
        amo_payload["responsible_user_id"] = payload.responsible_id
    if payload.is_completed is not None:
        amo_payload["is_completed"] = bool(payload.is_completed)

    await _amo_request("PATCH", f"/api/v4/tasks/{amo_task_id}", json=amo_payload, timeout_s=15.0)
    task = await _refresh_task_from_amo(db, task)
    await db.commit()
    return {"ok": True}


@router.delete("/tasks/{amo_task_id}", dependencies=[Depends(require_api_key)])
async def delete_task(
    amo_task_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await _get_or_create_widget_task(db, amo_task_id)

    # Delete in amo, keep in DB as soft-deleted.
    await _amo_delete_task(amo_task_id)

    await db.execute(
        update(WidgetTask).where(WidgetTask.id == task.id).values(is_deleted=True)
    )
    await db.commit()
    return {"ok": True}


@router.get("/tasks/{amo_task_id}/comments", dependencies=[Depends(require_api_key)])
async def list_comments(
    amo_task_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(20, ge=1, le=100),
    before_id: Optional[int] = Query(None, description="Return comments with id < before_id"),
    include_deleted: bool = Query(False),
):
    task = await _get_or_create_widget_task(db, amo_task_id)

    stmt = select(WidgetComment).where(WidgetComment.task_id == task.id)
    if not include_deleted:
        stmt = stmt.where(WidgetComment.is_deleted.is_(False))
    if before_id is not None:
        stmt = stmt.where(WidgetComment.id < before_id)
    stmt = stmt.order_by(WidgetComment.id.desc()).limit(limit)

    res = await db.execute(stmt)
    items = list(res.scalars().all())
    # return oldest->newest for chat-like view
    items.reverse()

    # Enrich author names from amoCRM (best-effort).
    author_ids = sorted({int(c.author_id) for c in items if c.author_id is not None})
    names: dict[int, str] = {}
    if author_ids:
        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            results = await asyncio.gather(
                *[_fetch_user_name_with_client(client, uid) for uid in author_ids],
                return_exceptions=True,
            )
        for uid, r in zip(author_ids, results):
            if isinstance(r, str) and r.strip():
                names[uid] = r.strip()

    return [
        CommentOut(
            id=c.id,
            task_id=c.task_id,
            author_id=c.author_id,
            author_name=names.get(int(c.author_id)) if c.author_id is not None else None,
            text=c.text,
            is_deleted=c.is_deleted,
            created_at=c.created_at.isoformat(),
            updated_at=c.updated_at.isoformat(),
        )
        for c in items
    ]


@router.post("/tasks/{amo_task_id}/comments", dependencies=[Depends(require_api_key)])
async def create_comment(
    amo_task_id: int,
    payload: CommentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await _get_or_create_widget_task(db, amo_task_id)
    text = normalize_text(payload.text)
    if not text:
        raise HTTPException(status_code=422, detail="Empty text")

    c = WidgetComment(task_id=task.id, author_id=payload.author_id, text=text)
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return {"id": c.id}


@router.patch("/comments/{comment_id}", dependencies=[Depends(require_api_key)])
async def update_comment(
    comment_id: int,
    payload: CommentUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    text = normalize_text(payload.text)
    if not text:
        raise HTTPException(status_code=422, detail="Empty text")

    res = await db.execute(select(WidgetComment).where(WidgetComment.id == comment_id))
    c = res.scalar_one_or_none()
    if not c or c.is_deleted:
        raise HTTPException(status_code=404, detail="Comment not found")

    c.text = text
    await db.commit()
    return {"ok": True}


@router.delete("/comments/{comment_id}", dependencies=[Depends(require_api_key)])
async def delete_comment(
    comment_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    res = await db.execute(select(WidgetComment).where(WidgetComment.id == comment_id))
    c = res.scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Comment not found")

    if not c.is_deleted:
        await db.execute(
            update(WidgetComment).where(WidgetComment.id == comment_id).values(is_deleted=True)
        )
        await db.commit()
    return {"ok": True}

