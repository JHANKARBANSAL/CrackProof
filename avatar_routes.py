"""Render saved persona-panel questions through an avatar; keep interview logic unchanged."""
import hmac
import json
import os
import re
import time
import uuid

from flask import Response, jsonify, request

import agora_service as agora
import avatar_service as avatars
import avatar_store
import database


def register_avatar_routes(app, owner_key, fail):
    def panel(panel_id):
        if not re.fullmatch(r"[a-f0-9]{32}", panel_id):
            return None
        saved = database.load_panel(panel_id, owner_key())
        return saved[0] if saved else None

    def save(panel_id, state, revision):
        if not avatar_store.save(panel_id, state, owner_key(), revision):
            raise Changed()
        return 0 if revision is None else revision + 1

    class Changed(Exception):
        pass

    @app.errorhandler(Changed)
    def changed(_):
        return fail("The avatar connection changed in another request. Disconnect and retry.", 409)

    @app.errorhandler(agora.VoiceError)
    def unavailable(error):
        return fail(str(error), 503)

    @app.get("/api/avatars/config")
    def avatar_config():
        items = []
        try:
            vendor = avatars.provider()
            items = avatars.catalog()
            account = avatars.availability()
            ready = bool(items) and all(agora.configuration()[3:]) and account["available"]
            message = "Your selected interviewer stays with you for this session. Avatar video uses your provider's available minutes."
            if not ready:
                message = ("Your avatar account is at its concurrent-session limit. Close the previous connection, then check availability again."
                           if not account["available"] else "Configure Agora and the public HTTPS address on this server.")
            preferred = os.getenv("ANAM_AVATAR_ID" if vendor == "anam" else "LIVEAVATAR_AVATAR_ID", "")
            if any(item["id"] == preferred for item in items):
                items.sort(key=lambda item: item["id"] != preferred)
            return jsonify(ok=True, ready=ready, provider=vendor, avatars=items,
                           concurrency=account["limit"], message=message)
        except agora.VoiceError as error:
            return jsonify(ok=True, ready=False, avatars=items, message=str(error))

    @app.get("/api/panels/<panel_id>/avatar/status")
    def avatar_status(panel_id):
        if not panel(panel_id):
            return fail("Panel interview not found.", 404)
        row = avatar_store.load(panel_id, owner_key())
        room = row[0] if row else None
        # Recovery information only: never expose credentials or the provider agent ID.
        previous = {"room_id": room["id"], "status": room["status"]} if room and room["status"] != "stopped" else None
        response = jsonify(ok=True, previous=previous)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/panels/<panel_id>/avatar/prepare")
    def avatar_prepare(panel_id):
        state = panel(panel_id)
        if not state:
            return fail("Panel interview not found.", 404)
        current = state.get("current")
        data = request.get_json(silent=True) or {}
        request_id = data.get("request_id")
        if not current or state["status"] != "active" or data.get("question_number") != current["number"]:
            return fail("Prepare the current question before connecting its interviewer.", 409)
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_id):
            return fail("Retry connecting with a valid request ID.")
        row = avatar_store.load(panel_id, owner_key())
        if row and row[0].get("retry_after", 0) > time.time():
            return fail("The previous connection is closing. Wait one minute before reconnecting.", 409)
        if row and row[0]["status"] != "stopped":
            room = row[0]
            if room["request_id"] == request_id and room["expires_at"] > time.time():
                return credentials(room)
            return fail("Disconnect the current avatar before opening another connection.", 409)
        if not all(agora.configuration()[3:]):
            return fail("Configure Agora and the public HTTPS address on this server.", 503)
        if not any(item["id"] == data.get("avatar_id") for item in avatars.catalog()):
            return fail("Choose an avatar from the available gallery.")
        if not avatars.availability()["available"]:
            return fail("No avatar session is available yet. Retry after the previous stream closes.", 503)
        room_id = uuid.uuid4().hex
        base_uid = int(room_id[:8], 16) % 1000000000 + 1
        room = {"id": room_id, "request_id": request_id, "channel": "cp_avatar_" + room_id,
                "uid": base_uid, "agent_uid": base_uid + 1000000000, "avatar_uid": base_uid + 2000000000,
                "provider": avatars.provider(), "avatar_id": data["avatar_id"], "persona": current["persona"],
                "expires_at": time.time() + agora.VOICE_SECONDS, "status": "prepared", "agent_id": None,
                "spoken": 0, "busy_until": 0}
        save(panel_id, room, row[1] if row else None)
        return credentials(room)

    def credentials(room):
        response = jsonify(ok=True, connection={**agora.browser_credentials(room),
                           "avatar_uid": str(room["avatar_uid"]), "room_id": room["id"], "persona": room["persona"]})
        response.headers["Cache-Control"] = "no-store"
        return response

    def owned_room(panel_id):
        if not panel(panel_id):
            return None
        row = avatar_store.load(panel_id, owner_key())
        if row and row[0]["id"] == (request.get_json(silent=True) or {}).get("room_id"):
            return row
        return None

    @app.post("/api/panels/<panel_id>/avatar/connect")
    def avatar_connect(panel_id):
        row = owned_room(panel_id)
        if not row:
            return fail("Avatar connection not found.", 404)
        room, revision = row
        if room["expires_at"] <= time.time():
            return fail("Avatar connection expired. Disconnect and reconnect.", 409)
        if room["status"] == "active":
            return jsonify(ok=True)
        if room["status"] != "prepared":
            return fail("This avatar connection is no longer available. Disconnect and retry.", 409)
        room.update(status="connecting", busy_until=time.time() + 40, retry_after=time.time() + 60)
        revision = save(panel_id, room, revision)
        try:
            callback = agora.configuration()[2] + "/api/avatars/" + panel_id + "/completions"
            room["agent_id"] = agora.start(room, avatars.configuration(room), callback)
            room.update(status="active", busy_until=0, retry_after=0)
        except agora.VoiceError:
            # A timed-out join may have started. Never retry it automatically.
            room.update(status="failed", busy_until=0)
            save(panel_id, room, revision)
            raise
        try:
            save(panel_id, room, revision)
        except Changed:
            agora.stop(room)
            raise
        return jsonify(ok=True)

    @app.post("/api/panels/<panel_id>/avatar/speak")
    def avatar_speak(panel_id):
        row = owned_room(panel_id)
        if not row:
            return fail("Avatar connection not found.", 404)
        room, revision = row
        current = panel(panel_id).get("current")
        data = request.get_json(silent=True) or {}
        if room["status"] != "active" or room["expires_at"] <= time.time() or not current or current["persona"] != room["persona"] or current["number"] != data.get("question_number"):
            return fail("Reconnect the interviewer for the current question.", 409)
        if room["busy_until"] > time.time():
            return fail("The avatar is still preparing its speech.", 409)
        if room["spoken"] == current["number"]:
            return jsonify(ok=True)
        # Reserve speech before the external call. Ambiguous failures must not repeat a question.
        room.update(spoken=current["number"], busy_until=time.time() + 90)
        revision = save(panel_id, room, revision)
        try:
            agora.speak(room, current["question"])
        except agora.VoiceError:
            room.update(status="failed", busy_until=0)
            save(panel_id, room, revision)
            raise
        room["busy_until"] = 0
        save(panel_id, room, revision)
        return jsonify(ok=True)

    @app.post("/api/panels/<panel_id>/avatar/stop")
    def avatar_stop(panel_id):
        row = owned_room(panel_id)
        if not row:
            return fail("Avatar connection not found.", 404)
        room, revision = row
        if room["status"] == "stopped":
            return jsonify(ok=True)
        # Invalidate an in-flight join; its completion handler will clean up its new agent.
        room["status"] = "stopping"
        revision = save(panel_id, room, revision)
        agora.stop(room)
        room.update(status="stopped", busy_until=0)
        save(panel_id, room, revision)
        return jsonify(ok=True)

    @app.post("/api/avatars/<panel_id>/completions")
    def avatar_callback(panel_id):
        row = avatar_store.load(panel_id) if re.fullmatch(r"[a-f0-9]{32}", panel_id) else None
        if not row or not agora.configuration()[3] or not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + agora.callback_key(row[0]["id"])):
            return fail("Invalid callback.", 401)
        if row[0]["expires_at"] <= time.time() or row[0]["status"] != "active":
            return fail("Avatar connection closed.", 410)
        # Candidate audio uses the existing recorder, not these render-only agents.
        # No prompts, greetings, evaluations or second interview logic run here.
        chunk = {"id": "avatar-" + row[0]["id"], "object": "chat.completion.chunk", "created": int(time.time()),
                 "model": "crackproof-transport", "choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "stop"}]}
        return Response("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n", mimetype="text/event-stream")
