"""Voice transport only. No interview prompts, generation, or evaluation here."""
import hashlib
import hmac
import json
import os
import re
from urllib.parse import urlparse

import httpx

API = "https://api.agora.io/api/conversational-ai-agent/v2/projects"
VOICE_SECONDS = 1800
HEALTH_VERSION = "crackproof-live-v1"


class VoiceError(Exception):
    pass


def configuration():
    app_id = os.getenv("AGORA_APP_ID", "").strip()
    certificate = os.getenv("AGORA_APP_CERTIFICATE", "").strip()
    base = os.getenv("CRACKPROOF_PUBLIC_URL", "").strip().rstrip("/")
    url = urlparse(base)
    credentials = all(re.fullmatch(r"[a-fA-F0-9]{32}", value) for value in (app_id, certificate))
    https = url.scheme == "https" and bool(url.hostname) and not url.username and not url.password and not url.query and not url.fragment and url.path in {"", "/"}
    return app_id, certificate, base, bool(credentials), bool(https)


def readiness():
    _, _, base, credentials, https = configuration()
    if not credentials:
        return False, "Live voice needs valid Agora project credentials on this server."
    if not https:
        return False, "Live voice needs the CrackProof public HTTPS address configured on this server."
    try:
        response = httpx.get(base + "/api/live/health", timeout=8, follow_redirects=False)
        ready = response.status_code == 200 and response.json().get("version") == HEALTH_VERSION
    except Exception:
        ready = False
    return (True, "Live voice is ready to connect. Microphone and Agora services are checked when you start.") if ready else (False, "The live interview update is not reachable on the public server yet. Existing practice is available below.")


def callback_key(live_id):
    certificate = configuration()[1]
    return hmac.new(certificate.encode(), ("crackproof-callback:" + live_id).encode(), hashlib.sha256).hexdigest()


def token(channel, uid):
    # SDK import is lazy: existing practice still starts if live dependencies are absent.
    from agora_agent.agentkit.token import generate_convo_ai_token
    app_id, certificate, _, configured, _ = configuration()
    if not configured:
        raise VoiceError("Agora voice is not configured on this server.")
    return generate_convo_ai_token(app_id, certificate, channel, uid, VOICE_SECONDS, VOICE_SECONDS)


def call(state, action, payload=None):
    app_id = configuration()[0]
    suffix = "/join" if action == "join" else "/agents/" + state["agent_id"] + "/" + action
    headers = {"Authorization": "agora token=" + token(state["channel"], state["agent_uid"])}
    try:
        response = httpx.post(API + "/" + app_id + suffix, json=payload or {}, headers=headers, timeout=25)
        if action == "leave" and response.status_code == 404:
            return {}
        if not response.is_success:
            # Never return response bodies, request headers or SDK exception strings.
            reason = {401: "Project authentication was rejected.", 403: "This project does not have access to the requested service.",
                      429: "The project has reached its quota or concurrent session limit.", 400: "The configured voice or avatar settings were rejected."}.get(response.status_code, "The provider could not complete the request.")
            raise VoiceError(f"Agora returned HTTP {response.status_code}. {reason} Check Conversational AI, Signaling and managed speech in the project console.")
        return response.json() if response.content else {}
    except VoiceError:
        raise
    except Exception:
        raise VoiceError("Voice connection timed out or is unavailable. Please retry.") from None


def start(state, avatar=None, callback_url=None):
    base = configuration()[2]
    payload = {"name": "crackproof-" + state["id"], "properties": {
        "channel": state["channel"], "token": token(state["channel"], state["agent_uid"]),
        "agent_rtc_uid": str(state["agent_uid"]), "remote_rtc_uids": [str(state["uid"])], "enable_string_uid": False,
        "idle_timeout": 30, "advanced_features": {"enable_rtm": True},
        "parameters": {"data_channel": "rtm"},
        "asr": {"vendor": "deepgram", "credential_mode": "managed", "params": {
            "url": "wss://api.deepgram.com/v1/listen", "model": "nova-3", "language": "en-US"}},
        "tts": {"vendor": "minimax", "credential_mode": "managed", "params": {
            "url": "wss://api.minimax.io/ws/v1/t2a_v2", "model": "speech-2.6-turbo",
            "voice_setting": {"voice_id": "English_captivating_female1"}}},
        # This endpoint only accepts a final transcript and returns an empty completion.
        # CrackProof explicitly speaks its stored question later, after it is displayed.
        "llm": {"vendor": "custom", "style": "openai", "url": callback_url or base + "/api/live/" + state["id"] + "/completions",
                "api_key": callback_key(state["id"]), "params": {"model": "crackproof-transport"}, "max_history": 2},
        "turn_detection": {"mode": "default", "config": {
            "start_of_speech": {"mode": "vad", "vad_config": {"interrupt_duration_ms": 300}},
            "end_of_speech": {"mode": "manual"}}},
        "interruption": {"enable": False, "disabled_config": {"strategy": "ignore"}}
    }}
    if avatar:
        payload["properties"]["avatar"] = avatar
        payload["properties"]["tts"]["params"]["audio_setting"] = {"sample_rate": 24000}
    result = call(state, "join", payload)
    agent_id = result.get("agent_id")
    if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", agent_id):
        raise VoiceError("Agora did not return a valid voice session.")
    return agent_id


def speech_chunks(text):
    """Preserve every character while respecting the REST speech limit (512 UTF-8 bytes)."""
    chunk = ""
    for char in text:
        while len((chunk + char).encode("utf-8")) > 512:
            boundary = max(chunk.rfind(" "), chunk.rfind("\n")) + 1
            boundary = boundary or len(chunk)
            yield chunk[:boundary]
            chunk = chunk[boundary:]
        chunk += char
    if chunk:
        yield chunk


def speak(state, question):
    for index, chunk in enumerate(speech_chunks(question)):
        call(state, "speak", {"text": chunk, "priority": "INTERRUPT" if index == 0 else "APPEND", "interruptable": False})


def stop(state):
    if state.get("agent_id"):
        call(state, "leave")


def browser_credentials(state):
    # Public identifier and limited session token, never long-lived credentials.
    return {"app_id": configuration()[0], "channel": state["channel"], "uid": state["uid"],
            "agent_uid": str(state["agent_uid"]), "token": token(state["channel"], state["uid"]), "expires_at": state["expires_at"]}
