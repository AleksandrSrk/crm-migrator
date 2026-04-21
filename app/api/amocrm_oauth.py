from __future__ import annotations

import os
import secrets
import urllib.parse
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Form, HTTPException, Query, Response

from app.core.config import settings


router = APIRouter(prefix="/amocrm/oauth", tags=["amocrm-oauth"])


def _env_path() -> Path:
    # Resolve repo root reliably (regardless of process cwd)
    # .../app/api/amocrm_oauth.py -> parents[0]=api, [1]=app, [2]=repo root
    return Path(__file__).resolve().parents[2] / ".env"


def _update_env(kv: dict[str, str]) -> None:
    """
    Update (or append) keys in .env preserving other lines.
    Writes UTF-8 without BOM.
    """
    p = _env_path()
    existing: list[str] = []
    if p.exists():
        existing = p.read_text(encoding="utf-8", errors="replace").splitlines(keepends=False)

    keys = set(kv.keys())
    out: list[str] = []
    seen: set[str] = set()
    for line in existing:
        if not line or line.lstrip().startswith("#") or "=" not in line:
            out.append(line)
            continue
        k, _v = line.split("=", 1)
        if k in kv:
            out.append(f"{k}={kv[k]}")
            seen.add(k)
        else:
            out.append(line)

    for k in kv:
        if k not in seen:
            out.append(f"{k}={kv[k]}")

    # Ensure file ends with newline (many tools expect this)
    p.write_text("\n".join(out) + "\n", encoding="utf-8")


def _env_get(key: str) -> str | None:
    """
    Read a single key from .env (source of truth) without relying on process env/settings cache.
    """
    p = _env_path()
    if not p.exists():
        return None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        if k == key:
            return v
    return None


def _amo_authorize_url(*, state: str) -> str:
    client_id = settings.AMOCRM_CLIENT_ID
    redirect_uri = (settings.AMOCRM_REDIRECT_URI or "").strip()

    # If redirect_uri is missing or still left as example.com, build one from public base URL.
    if (not redirect_uri) or ("example.com" in redirect_uri):
        public = (settings.WIDGET_PUBLIC_BASE_URL or "").rstrip("/")
        if public:
            redirect_uri = f"{public}/amocrm/oauth/callback"

    if not client_id or not redirect_uri:
        raise HTTPException(
            status_code=500,
            detail="AMOCRM_CLIENT_ID / AMOCRM_REDIRECT_URI are not configured (set AMOCRM_REDIRECT_URI to your public /amocrm/oauth/callback)",
        )

    # IMPORTANT: amoCRM docs describe the user authorization page as https://www.amocrm.ru/oauth
    # with query params client_id, state and mode (popup | post_message).
    # Using account subdomain /oauth2/authorize may return 405/POST-only for some accounts.
    q = {
        "client_id": client_id,
        "state": state,
        # The docs suggest opening this page as a popup/modal; 'popup' keeps flow simple.
        "mode": "popup",
        # Include redirect_uri explicitly for clarity and to avoid ambiguous defaults.
        "redirect_uri": redirect_uri,
        "response_type": "code",
    }
    return f"https://www.amocrm.ru/oauth?{urllib.parse.urlencode(q)}"


def _amo_authorize_urls(*, state: str) -> dict[str, str]:
    url = _amo_authorize_url(state=state)
    # Keep a stable key name for callers.
    return {"authorize": url}


async def _amo_token_exchange(payload: dict[str, Any]) -> dict[str, Any]:
    base = settings.AMOCRM_BASE_URL.rstrip("/")
    url = f"{base}/oauth2/access_token"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(url, json=payload, headers={"Content-Type": "application/json"})
        if r.status_code >= 400:
            raise HTTPException(status_code=502, detail={"amo_status": r.status_code, "amo_body": r.text})
        return r.json()


@router.get("/start")
async def oauth_start(
    redirect: bool = Query(True, description="If true, redirect browser to amo authorization URL"),
):
    """
    Step 1: open this URL to start OAuth flow.
    """
    state = secrets.token_urlsafe(16)
    urls = _amo_authorize_urls(state=state)
    url = urls["authorize"]
    if redirect:
        return Response(status_code=307, headers={"Location": url})
    return {"authorize_url": url, "authorize_urls": urls, "state": state}


@router.head("/start")
async def oauth_start_head() -> Response:
    # Some checkers probe with HEAD.
    return Response(status_code=200)


@router.get("/callback")
async def oauth_callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    error_description: str | None = Query(None),
):
    """
    Step 2: amo redirects here with ?code=...; we exchange it for tokens and write to .env.
    """
    if error:
        raise HTTPException(
            status_code=400,
            detail={"error": error, "error_description": error_description, "state": state},
        )
    if not code:
        # User (or a checker) opened callback directly; show instructions.
        html = """
        <html><body style="font-family: Arial, sans-serif; padding: 24px">
          <h2>amoCRM OAuth callback</h2>
          <p>Нет параметра <code>?code=...</code>.</p>
          <p>Откройте <code>/amocrm/oauth/start</code> и завершите авторизацию в amoCRM — после этого amo вернёт сюда <code>code</code>.</p>
        </body></html>
        """.strip()
        return Response(content=html, media_type="text/html; charset=utf-8", status_code=200)

    if not settings.AMOCRM_CLIENT_ID or not settings.AMOCRM_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="AMOCRM_CLIENT_ID / AMOCRM_CLIENT_SECRET are not configured")

    payload = {
        "client_id": settings.AMOCRM_CLIENT_ID,
        "client_secret": settings.AMOCRM_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": (settings.AMOCRM_REDIRECT_URI or settings.WIDGET_PUBLIC_BASE_URL or "").rstrip("/")
        + ("/amocrm/oauth/callback" if (settings.AMOCRM_REDIRECT_URI or "").strip() == "" or "example.com" in (settings.AMOCRM_REDIRECT_URI or "") else ""),
    }

    data = await _amo_token_exchange(payload)
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if not access_token or not refresh_token:
        raise HTTPException(status_code=502, detail={"amo_body": data, "msg": "No access_token/refresh_token returned"})

    _update_env(
        {
            "AMOCRM_ACCESS_TOKEN": str(access_token),
            "AMOCRM_REFRESH_TOKEN": str(refresh_token),
            # keep last code for debug convenience
            "AMOCRM_LAST_AUTH_CODE": str(code),
        }
    )

    html = f"""
    <html><body style="font-family: Arial, sans-serif; padding: 24px">
      <h2>amoCRM OAuth OK</h2>
      <p><b>Code</b>: <code>{code}</code></p>
      <p>Токены записаны в <code>.env</code>:</p>
      <ul>
        <li>AMOCRM_ACCESS_TOKEN (обновлён)</li>
        <li>AMOCRM_REFRESH_TOKEN (обновлён)</li>
      </ul>
      <p>Можно закрыть эту вкладку.</p>
    </body></html>
    """.strip()
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.head("/callback")
async def oauth_callback_head() -> Response:
    # Some checkers probe callback with HEAD.
    return Response(status_code=200)


def _redirect_uri_for_token_exchange() -> str:
    """
    amo validates redirect_uri on token exchange. Must match the one registered for the integration.
    """
    redirect_uri = (settings.AMOCRM_REDIRECT_URI or "").strip()
    if redirect_uri and "example.com" not in redirect_uri:
        return redirect_uri
    public = (settings.WIDGET_PUBLIC_BASE_URL or "").rstrip("/")
    if public:
        return f"{public}/amocrm/oauth/callback"
    raise HTTPException(
        status_code=500,
        detail="AMOCRM_REDIRECT_URI is not configured (set it to your public /amocrm/oauth/callback)",
    )


async def _exchange_code_and_persist(code: str) -> Response:
    payload = {
        "client_id": settings.AMOCRM_CLIENT_ID,
        "client_secret": settings.AMOCRM_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": _redirect_uri_for_token_exchange(),
    }

    data = await _amo_token_exchange(payload)
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if not access_token or not refresh_token:
        raise HTTPException(status_code=502, detail={"amo_body": data, "msg": "No access_token/refresh_token returned"})

    _update_env(
        {
            "AMOCRM_ACCESS_TOKEN": str(access_token),
            "AMOCRM_REFRESH_TOKEN": str(refresh_token),
            "AMOCRM_LAST_AUTH_CODE": str(code),
        }
    )

    html = f"""
    <html><body style="font-family: Arial, sans-serif; padding: 24px">
      <h2>amoCRM OAuth OK</h2>
      <p><b>Code</b>: <code>{code}</code></p>
      <p>Токены записаны в <code>.env</code>:</p>
      <ul>
        <li>AMOCRM_ACCESS_TOKEN (обновлён)</li>
        <li>AMOCRM_REFRESH_TOKEN (обновлён)</li>
      </ul>
      <p>Можно закрыть эту вкладку.</p>
    </body></html>
    """.strip()
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.get("/manual")
async def oauth_manual():
    """
    Manual flow: paste 'Authorization code' from amo UI (Keys & Access tab).
    Useful when /oauth2/authorize is unavailable (405/blocked).
    """
    html = """
    <html><body style="font-family: Arial, sans-serif; padding: 24px; max-width: 820px">
      <h2>amoCRM OAuth — ручной обмен кода</h2>
      <ol>
        <li>Откройте в amo → интеграция → <b>Ключи и доступы</b></li>
        <li>Скопируйте <b>Код авторизации</b> (действует ~20 минут)</li>
        <li>Вставьте его ниже и нажмите <b>Обменять на токены</b></li>
      </ol>
      <form method="post" action="/amocrm/oauth/manual">
        <label>Authorization code</label><br/>
        <textarea name="code" rows="6" style="width:100%; font-family: monospace"></textarea>
        <div style="margin-top: 12px">
          <button type="submit" style="padding:10px 16px; font-size: 14px">Обменять на токены</button>
        </div>
      </form>
      <p style="margin-top:16px; color:#666">Примечание: redirect_uri должен совпадать с тем, что указан в настройках интеграции.</p>
    </body></html>
    """.strip()
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.post("/manual")
async def oauth_manual_post(
    code: str = Form("", description="authorization code (from HTML form)"),
    code_q: str = Query("", alias="code", description="authorization code (query fallback)"),
):
    # Support both form post and query param
    c = (code or "").strip() or (code_q or "").strip()
    if not c:
        raise HTTPException(status_code=400, detail="Missing code")
    return await _exchange_code_and_persist(c)

@router.get("/refresh")
async def oauth_refresh():
    """
    Optional: refresh tokens using AMOCRM_REFRESH_TOKEN and write to .env.
    """
    if not settings.AMOCRM_CLIENT_ID or not settings.AMOCRM_CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="AMOCRM_CLIENT_ID / AMOCRM_CLIENT_SECRET are not configured")
    refresh_token = (settings.AMOCRM_REFRESH_TOKEN or "").strip() or (_env_get("AMOCRM_REFRESH_TOKEN") or "").strip()
    if not refresh_token:
        raise HTTPException(status_code=500, detail="AMOCRM_REFRESH_TOKEN is not configured")

    payload = {
        "client_id": settings.AMOCRM_CLIENT_ID,
        "client_secret": settings.AMOCRM_CLIENT_SECRET,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "redirect_uri": _redirect_uri_for_token_exchange(),
    }
    data = await _amo_token_exchange(payload)
    access_token = data.get("access_token")
    refresh_token = data.get("refresh_token")
    if not access_token or not refresh_token:
        raise HTTPException(status_code=502, detail={"amo_body": data, "msg": "No access_token/refresh_token returned"})

    _update_env({"AMOCRM_ACCESS_TOKEN": str(access_token), "AMOCRM_REFRESH_TOKEN": str(refresh_token)})
    return {"ok": True}

