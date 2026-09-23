"""Anam discovery and avatar configuration. Never generates interview content."""
import os
import time
from urllib.parse import urlparse

import httpx
import agora_service as agora

_catalog = {}


def provider():
    value = os.getenv("AVATAR_PROVIDER", "anam").strip().lower()
    if value not in {"anam", "liveavatar"}:
        raise agora.VoiceError("Choose Anam or LiveAvatar in the server configuration.")
    return value


def liveavatar_get(path, params=None):
    key = os.getenv("LIVEAVATAR_API_KEY", "").strip()
    if not key:
        raise agora.VoiceError("LiveAvatar needs its API key in the server environment.")
    try:
        response = httpx.get("https://api.liveavatar.com/v1/" + path,
                            headers={"X-API-KEY": key}, params=params, timeout=15)
        if not response.is_success:
            raise agora.VoiceError("LiveAvatar could not verify access. Check the account configuration.")
        return response.json()
    except agora.VoiceError:
        raise
    except Exception:
        raise agora.VoiceError("LiveAvatar is unavailable. Your saved interview is unaffected.") from None


def anam_get(path, params=None):
    key = os.getenv("ANAM_API_KEY", "").strip()
    if not key:
        raise agora.VoiceError("Anam is not configured on this server.")
    try:
        response = httpx.get("https://api.anam.ai/v1/" + path,
                            headers={"Authorization": "Bearer " + key}, params=params, timeout=15)
        if not response.is_success:
            raise agora.VoiceError("Anam could not verify avatar access. Check the account configuration.")
        return response.json()
    except agora.VoiceError:
        raise
    except Exception:
        raise agora.VoiceError("Anam is unavailable. Your saved interview is unaffected.") from None


def catalog():
    vendor = provider()
    cached = _catalog.get(vendor, (0, []))
    if time.monotonic() < cached[0]:
        return cached[1]
    data = anam_get("avatars", {"perPage": 100}) if vendor == "anam" else liveavatar_get("avatars/public", {"page_size": 100})
    avatars = []
    items = data.get("data", []) if vendor == "anam" else (data.get("data") or {}).get("results", [])
    for item in items:
        if not isinstance(item.get("id"), str):
            continue
        # LiveAvatar preview_url may be a video; do not use it as an image.
        picture = item.get("portraitImageUrl") or item.get("imageUrl") or ""
        avatars.append({"id": item["id"], "name": item.get("displayName") or item.get("name", "Interviewer"),
                        "image": picture if urlparse(picture).scheme == "https" else ""})
    _catalog[vendor] = (time.monotonic() + 60, avatars)
    return avatars


def availability():
    if provider() == "liveavatar":
        # Credits do not establish concurrency or session duration; verify these in the account.
        from decimal import Decimal
        credits = liveavatar_get("users/credits").get("data") or {}
        return {"limit": None, "active": None, "available": Decimal(str(credits.get("credits_left", 0))) > 0}
    status = anam_get("sessions/concurrency")
    return {"limit": status.get("limit", 0), "active": status.get("active", 0),
            "available": status.get("canStartSession") is True}


def configuration(state):
    vendor = state["provider"]
    params = {
        "api_key": os.environ["ANAM_API_KEY" if vendor == "anam" else "LIVEAVATAR_API_KEY"], "avatar_id": state["avatar_id"],
        "agora_uid": str(state["avatar_uid"]),
        "agora_token": agora.token(state["channel"], state["avatar_uid"]),
        "quality": "medium"}
    if vendor == "anam":
        params.update(sample_rate=24000, video_encoding="H264")
    return {"vendor": vendor, "enable": True, "params": params}
