from __future__ import annotations

from typing import Any


def _extract_cf_values(raw: dict, *, field_codes: set[str]) -> list[str]:
    out: list[str] = []
    cfs = raw.get("custom_fields_values") or []
    if not isinstance(cfs, list):
        return out
    for cf in cfs:
        if not isinstance(cf, dict):
            continue
        code = (cf.get("field_code") or "").strip()
        if code and code not in field_codes:
            continue
        # If field_code is absent, we cannot map reliably; skip.
        if not code:
            continue
        vals = cf.get("values") or []
        if not isinstance(vals, list):
            continue
        for v in vals:
            if not isinstance(v, dict):
                continue
            value = v.get("value")
            if isinstance(value, str) and value.strip():
                out.append(value.strip())
    # dedupe preserve order
    seen: set[str] = set()
    deduped: list[str] = []
    for x in out:
        if x in seen:
            continue
        seen.add(x)
        deduped.append(x)
    return deduped


def _extract_cf_values_legacy(raw: dict, *, field_codes: set[str]) -> list[str]:
    """
    Legacy webhook payload may include `custom_fields` (not `custom_fields_values`).
    Shape example:
      custom_fields: {
        "0": {"code":"PHONE", "values":{"0":{"value":"+7..."}}}
      }
    """
    out: list[str] = []
    cfs = raw.get("custom_fields") or {}
    if not isinstance(cfs, dict):
        return out
    for _k, cf in cfs.items():
        if not isinstance(cf, dict):
            continue
        code = (cf.get("code") or cf.get("field_code") or "").strip()
        if code and code not in field_codes:
            continue
        if not code:
            continue
        vals = cf.get("values") or {}
        if isinstance(vals, list):
            iters = vals
        elif isinstance(vals, dict):
            iters = list(vals.values())
        else:
            iters = []
        for v in iters:
            if not isinstance(v, dict):
                continue
            value = v.get("value")
            if isinstance(value, str) and value.strip():
                out.append(value.strip())
    # dedupe preserve order
    seen: set[str] = set()
    deduped: list[str] = []
    for x in out:
        if x in seen:
            continue
        seen.add(x)
        deduped.append(x)
    return deduped


def extract_phones(raw: dict) -> list[str]:
    # Standard amo uses field_code PHONE
    v = _extract_cf_values(raw, field_codes={"PHONE"})
    if v:
        return v
    return _extract_cf_values_legacy(raw, field_codes={"PHONE"})


def extract_emails(raw: dict) -> list[str]:
    v = _extract_cf_values(raw, field_codes={"EMAIL"})
    if v:
        return v
    return _extract_cf_values_legacy(raw, field_codes={"EMAIL"})


def extract_messengers(raw: dict) -> list[str]:
    # There is no universal field_code; many accounts use a custom field without field_code.
    # We keep it empty by default and rely on raw JSON until we configure exact fields.
    return []


def extract_inn(raw: dict) -> str | None:
    # INN is often a custom field. Some accounts use field_code "INN", but it's not guaranteed.
    vals = _extract_cf_values(raw, field_codes={"INN"})
    if not vals:
        vals = _extract_cf_values_legacy(raw, field_codes={"INN"})
    return vals[0] if vals else None


def safe_get_str(raw: dict, key: str) -> str | None:
    v = raw.get(key)
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def get_address(raw: dict) -> str | None:
    # Some entities have embedded "addresses" or address in custom fields.
    # For now: keep None; raw keeps everything.
    return None


def get_director(raw: dict) -> str | None:
    # Typically custom field; keep None until configured.
    return None


def normalize_webhook_payload(payload: Any) -> dict:
    """
    Webhooks can arrive as JSON or form-encoded with a single JSON string field.
    Normalize into dict if possible.
    """
    if isinstance(payload, dict):
        return payload
    return {}

