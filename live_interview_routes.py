"""Agora callbacks feed the existing engine. Only committed questions can be spoken."""
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timezone

from flask import Response, jsonify, request

import agora_service as agora
import database
import live_store
from interview_session import InterviewSession

TOPICS = ["OOP", "Java", "DBMS", "OS", "Computer Networks", "DSA"]


def public_state(state):
    engine = state.get("engine")
    current = InterviewSession.restore(engine).current_question() if engine else {}
    return {"id": state["id"], "topic": state["topic"], "phase": state["phase"],
            "voice": state["voice"], "created_at": state["created_at"],
            "expires_at": state["expires_at"], "question": current.get("question", ""),
            "question_number": current.get("question_number", 1), "error": state.get("error", ""),
            "transcript": state.get("transcript", ""),
            "answered": len(engine["history"]) if engine else 0,
            "last_evaluation": state.get("last_evaluation"), "report": state.get("report")}


def register_live_routes(app, owner_key, fail):

    def owned(live_id):
        if not re.fullmatch(r"[a-f0-9]{32}", live_id):
            return None
        return live_store.load(live_id, owner_key())

    def save(state, revision, owner):
        if not live_store.save(state, owner, revision):
            raise Conflict()
        return revision + 1

    def archive(state, owner):
        if not state.get("engine"):
            return
        engine = InterviewSession.restore(state["engine"])
        report = engine.saved_report()
        saved = database.load_session(engine.interview_id, owner)
        database.save_session(engine.interview_id, owner, engine.snapshot(), saved[1] if saved else None, report)

    class Conflict(Exception):
        pass

    @app.errorhandler(Conflict)
    def changed(_):
        return fail("This live interview changed in another request. Refresh its saved state.", 409)

    @app.get("/api/live/health")
    def live_health():
        return jsonify(version=agora.HEALTH_VERSION)

    @app.get("/api/live/config")
    def live_config():
        ready, message = agora.readiness()
        return jsonify(ok=True, ready=ready, message=message, topics=TOPICS,
                       sessions=[public_state(item) for item in live_store.list_owned(owner_key())])

    @app.post("/api/live/start")
    def live_start():
        data = request.get_json(silent=True) or {}
        topic, request_id = data.get("topic"), data.get("request_id")
        if topic not in TOPICS or not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,80}", request_id):
            return fail("Choose a subject and retry starting the interview.")
        owner = owner_key()
        live_id = hashlib.sha256((owner + ":live:" + request_id).encode()).hexdigest()[:32]
        existing = owned(live_id)
        if existing:
            state = existing[0]
            if state["phase"] == "preparing":
                return fail("Your interview is still being prepared. Please retry shortly.", 409)
            return jsonify(ok=True, session=public_state(state))
        ready, message = agora.readiness()
        if not ready:
            return fail(message, 503)
        state = {"id": live_id, "topic": topic, "created_at": datetime.now(timezone.utc).isoformat(),
                 "expires_at": time.time() + agora.VOICE_SECONDS, "channel": "cp_" + live_id,
                 "phase": "preparing", "voice": "new", "engine": None, "agent_id": None,
                 "uid": int(live_id[:8], 16) % 2147483647 + 1,
                 "agent_uid": int(live_id[8:16], 16) % 2147483647 + 2147483648,
                 "last_turn": -1, "transcript": "", "error": ""}
        if not live_store.save(state, owner):
            return fail("This interview is already starting. Please retry shortly.", 409)
        try:
            engine = InterviewSession(topic)
            if not engine.current_question().get("ok"):
                raise ValueError()
            state.update(engine=engine.snapshot(), phase="question")
        except Exception:
            state.update(phase="ended", error="Could not prepare a question. Your existing practice is unchanged.")
        save(state, 0, owner)
        return jsonify(ok=not bool(state["error"]), session=public_state(state), message=state["error"])

    @app.get("/api/live/<live_id>")
    def live_get(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        # A crashed worker's operation can be retried without losing its last saved answer.
        if state.get("busy_until", 0) and state["busy_until"] < time.time():
            state.update(phase="received" if state.get("transcript") else "question", busy_until=0,
                         error="The last operation timed out. Retry the saved step.")
            save(state, revision, owner)
        return jsonify(ok=True, session=public_state(state))

    @app.post("/api/live/<live_id>/credentials")
    def live_credentials(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state = row[0]
        if state["phase"] == "ended" or state["expires_at"] <= time.time():
            return fail("This voice session has ended. Start a new interview.", 409)
        if state["voice"] == "stopped":
            return fail("This voice connection has closed. You can still view its saved answers.", 409)
        response = jsonify(ok=True, connection=agora.browser_credentials(state))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/live/<live_id>/connect")
    def live_connect(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        if state["phase"] == "ended" or state["expires_at"] <= time.time():
            return fail("This voice session has ended.", 409)
        if state["voice"] == "active":
            return jsonify(ok=True, session=public_state(state))
        if state["voice"] != "new":
            return fail("This voice connection is not available. End the session and start again.", 409)
        state["voice"] = "connecting"
        revision = save(state, revision, owner)
        try:
            state["agent_id"] = agora.start(state)
            state["voice"] = "active"
        except agora.VoiceError as error:
            # A join timeout is ambiguous. Do not create another potentially billed agent.
            state.update(voice="stopped", error=str(error))
        try:
            save(state, revision, owner)
        except Conflict:
            agora.stop(state)
            raise
        return jsonify(ok=state["voice"] == "active", session=public_state(state), message=state["error"])

    @app.post("/api/live/<live_id>/speak")
    def live_speak(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        number = (request.get_json(silent=True) or {}).get("question_number")
        current = public_state(state)
        if number != current["question_number"] or state["phase"] not in {"question", "awaiting_answer"} or state["voice"] != "active" or state["expires_at"] <= time.time():
            return fail("This question is not ready to speak.", 409)
        if state["phase"] == "awaiting_answer":
            return jsonify(ok=True, session=current)  # replayed HTTP request
        state.update(phase="speaking", error="", busy_until=time.time() + 90)
        revision = save(state, revision, owner)
        try:
            agora.speak(state, current["question"])
            state["phase"] = "awaiting_answer"
        except agora.VoiceError as error:
            state.update(phase="question", error=str(error))
        state["busy_until"] = 0
        save(state, revision, owner)
        return jsonify(ok=not bool(state["error"]), session=public_state(state), message=state["error"])

    @app.post("/api/live/<live_id>/listen")
    def live_listen(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        if state["phase"] not in {"awaiting_answer", "listening"} or state["voice"] != "active" or state["expires_at"] <= time.time():
            return fail("The interview is not ready for an answer.", 409)
        state["phase"] = "listening"
        save(state, revision, owner)
        return jsonify(ok=True, session=public_state(state))

    @app.post("/api/live/<live_id>/completions")
    def live_callback(live_id):
        # Agora has no browser cookie. Its per-session bearer credential is the authority.
        if not re.fullmatch(r"[a-f0-9]{32}", live_id):
            return fail("Invalid callback.", 401)
        supplied = request.headers.get("Authorization", "")
        if not agora.configuration()[3] or not hmac.compare_digest(supplied, "Bearer " + agora.callback_key(live_id)):
            return fail("Invalid callback.", 401)
        row = live_store.load(live_id)
        if not row or row[0]["expires_at"] <= time.time() or row[0]["phase"] == "ended":
            return fail("Voice session has ended.", 410)
        state, revision, owner = row
        data = request.get_json(silent=True) or {}
        messages = data.get("messages", [])
        users = [item for item in messages if isinstance(item, dict) and item.get("role") == "user"] if isinstance(messages, list) else []
        if not users:
            return fail("No final user transcript.")
        user = users[-1]
        transcript, turn_id = user.get("content"), user.get("turn_id", data.get("turn_id"))
        if type(turn_id) is not int or not isinstance(transcript, str) or not 1 <= len(transcript.strip()) <= 30000:
            return fail("Invalid final user transcript.")
        if turn_id > state["last_turn"]:
            # Remember ignored turns too: a delayed retry must never answer a later question.
            state["last_turn"] = turn_id
            if state["phase"] == "listening":
                state.update(transcript=transcript.strip(), phase="received", error="")
            save(state, revision, owner)
        # No second LLM, no greeting, no paraphrase. Speech is a separate explicit operation.
        chunk = {"id": "cp-" + live_id, "object": "chat.completion.chunk", "created": int(time.time()),
                 "model": "crackproof-transport", "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": "stop"}]}
        return Response("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n", mimetype="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/api/live/<live_id>/process")
    def live_process(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        if state["phase"] not in {"received", "evaluated"} or state.get("busy_until", 0) > time.time():
            return fail("There is no completed answer waiting for evaluation.", 409)
        if state["expires_at"] <= time.time():
            return fail("Voice session expired. End it to preserve your saved answers.", 409)
        state.update(phase="processing", busy_until=time.time() + 150, error="")
        revision = save(state, revision, owner)
        engine = InterviewSession.restore(state["engine"])
        try:
            evaluation = engine.evaluate(state["transcript"], "agora")
            if not evaluation.get("ok"):
                raise ValueError(evaluation.get("message"))
            state.update(engine=engine.snapshot(), last_evaluation=evaluation, phase="processing")
            revision = save(state, revision, owner)  # Persist evaluation before generating anything else.
            if evaluation["batch_complete"]:
                engine.report()
                state.update(phase="ended", report=engine.saved_report())
            else:
                next_question = engine.next_question()
                if not next_question.get("ok"):
                    raise ValueError()
                state.update(phase="question", transcript="")
        except Conflict:
            raise
        except Exception:
            state.update(phase="received", error="Could not complete the next step. Your transcript and completed evaluation are saved. Retry this step.")
        state.update(engine=engine.snapshot(), busy_until=0)
        save(state, revision, owner)
        if state["phase"] == "ended":
            archive(state, owner)
        return jsonify(ok=not bool(state["error"]), session=public_state(state), message=state["error"])

    @app.post("/api/live/<live_id>/stop")
    def live_stop(live_id):
        row = owned(live_id)
        if not row:
            return fail("Live interview not found.", 404)
        state, revision, owner = row
        if state.get("busy_until", 0) > time.time():
            # Voice stops immediately; the in-flight operation retains its DB revision.
            try:
                agora.stop(state)
            except agora.VoiceError:
                pass
            return fail("Voice stopped. The current answer is still processing; retry ending shortly.", 409)
        try:
            agora.stop(state)
        except agora.VoiceError as error:
            return fail(str(error), 502)
        state.update(phase="ended", voice="stopped")
        if state.get("engine"):
            engine = InterviewSession.restore(state["engine"])
            engine.finished = True
            state.update(engine=engine.snapshot(), report=engine.saved_report())
        save(state, revision, owner)
        archive(state, owner)
        return jsonify(ok=True, session=public_state(state))
