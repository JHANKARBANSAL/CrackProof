"""Offline transport/state tests. All provider calls use test doubles."""
import json
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import agora_service as agora
import live_store
import test_web


class LiveInterviewTests(unittest.TestCase):
    setUpClass = classmethod(test_web.WebRegressionTests.setUpClass.__func__)

    def setUp(self):
        test_web.WebRegressionTests.setUp(self)
        for replacement in [
            patch.dict(os.environ, {"AGORA_APP_ID": "a" * 32, "AGORA_APP_CERTIFICATE": "b" * 32,
                                    "CRACKPROOF_PUBLIC_URL": "https://example.test"}),
            patch.object(agora, "readiness", return_value=(True, "Ready")),
            patch.object(agora, "start", return_value="test-agent"),
            patch.object(agora, "stop"),
            patch.object(agora, "token", return_value="short-lived-test-token"),
        ]:
            replacement.start()
            self.addCleanup(replacement.stop)
        self.speech = patch.object(agora, "speak").start()
        self.addCleanup(patch.stopall)

    def start(self, client=None, request_id="test-request-000001"):
        client = client or self.client
        response = client.post("/api/live/start", json={"topic": "DBMS", "request_id": request_id})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        self.live_id = response.json["session"]["id"]
        return response.json["session"]

    def post(self, action, body=None):
        return self.client.post(f"/api/live/{self.live_id}/{action}", json=body or {})

    def listen(self, number=1):
        self.assertTrue(self.post("connect").json["ok"])
        self.assertTrue(self.post("speak", {"question_number": number}).json["ok"])
        self.assertTrue(self.post("listen").json["ok"])

    def callback(self, turn_id, text="Definition is correct", auth=True):
        headers = {"Authorization": "Bearer " + agora.callback_key(self.live_id)} if auth else {}
        return self.other.post(f"/api/live/{self.live_id}/completions", json={
            "stream": True, "messages": [{"role": "system", "content": "untrusted"},
                                         {"role": "user", "content": text, "turn_id": turn_id}]}, headers=headers)

    def state(self):
        return live_store.load(self.live_id)[0]

    def test_exact_question_and_source_of_truth(self):
        initial = self.start()
        self.listen()
        self.assertEqual(self.speech.call_args.args[1], initial["question"])
        callback = self.callback(0)
        self.assertEqual(callback.mimetype, "text/event-stream")
        self.assertIn('"content": ""', callback.text)
        self.assertEqual(self.state()["engine"]["history"], [])
        with patch("interview_session.generate_followup", return_value="Explain the missing trade-off.") as followup:
            result = self.post("process").json
        self.assertTrue(result["ok"])
        self.assertEqual(result["session"]["question"], "Explain the missing trade-off.")
        self.assertEqual(followup.call_args.kwargs["probe"]["strategy"], "CORE_GAP_PROBE")
        self.assertEqual(self.state()["engine"]["history"][0]["transcript"], "Definition is correct")
        self.assertEqual(self.speech.call_count, 1)  # UI must explicitly request speech after rendering.

    def test_callback_auth_and_owner_isolation(self):
        self.start(); self.listen()
        self.assertEqual(self.callback(0, auth=False).status_code, 401)
        for suffix in ["", "/credentials", "/connect", "/stop", "/process", "/listen"]:
            method = self.other.get if not suffix else self.other.post
            self.assertEqual(method(f"/api/live/{self.live_id}{suffix}").status_code, 404)
        self.assertEqual(self.state()["phase"], "listening")

    def test_start_and_speech_retries_are_idempotent(self):
        first = self.start()
        self.assertEqual(self.start()["id"], first["id"])
        self.post("connect")
        self.post("speak", {"question_number": 1, "text": "Do not speak this supplied text"})
        self.post("speak", {"question_number": 1})
        self.assertEqual(self.speech.call_count, 1)
        self.assertEqual(self.speech.call_args.args[1], first["question"])
        self.assertEqual(self.post("speak", {"question_number": 99}).status_code, 409)

    def test_duplicate_and_late_transcripts_do_not_answer_next_question(self):
        self.start(); self.listen(); self.callback(0)
        self.callback(0, "Changed replay")
        self.assertEqual(self.state()["transcript"], "Definition is correct")
        self.post("process")
        self.assertEqual(self.post("process").status_code, 409)
        self.callback(1, "Ignored while question is on screen")
        self.listen(2)
        self.callback(1, "Delayed duplicate")
        self.assertEqual(self.state()["phase"], "listening")
        self.callback(2)
        self.assertEqual(self.state()["phase"], "received")

    def test_followup_retry_preserves_evaluation(self):
        self.start(); self.listen(); self.callback(0)
        with patch("interview_session.evaluate_answer", return_value=test_web.EVALUATION) as evaluate:
            with patch("interview_session.generate_followup", return_value=None):
                self.assertFalse(self.post("process").json["ok"])
            self.assertTrue(self.state()["engine"]["question_evaluated"])
            self.assertTrue(self.post("process").json["ok"])
            self.assertEqual(evaluate.call_count, 1)

    def test_only_one_worker_can_process_a_turn(self):
        self.start(); self.listen(); self.callback(0)
        entered, release = Event(), Event()
        def evaluate(**kwargs):
            entered.set(); release.wait(3)
            return test_web.EVALUATION
        # A second client with the same owner simulates another server request.
        cookie = self.client.get_cookie("session")
        same_owner = self.server.app.test_client()
        same_owner.set_cookie("session", cookie.value)
        with patch("interview_session.evaluate_answer", side_effect=evaluate), ThreadPoolExecutor() as pool:
            first = pool.submit(lambda: self.post("process"))
            self.assertTrue(entered.wait(2))
            second = same_owner.post(f"/api/live/{self.live_id}/process", json={})
            release.set()
            self.assertEqual(second.status_code, 409)
            self.assertTrue(first.result().json["ok"])
        self.assertEqual(len(self.state()["engine"]["history"]), 1)

    def test_completed_batch_uses_existing_report_and_stops(self):
        self.start()
        for index in range(5):
            self.listen(index + 1); self.callback(index); result = self.post("process").json
            self.assertTrue(result["ok"])
        self.assertEqual(result["session"]["phase"], "ended")
        self.assertEqual(result["session"]["answered"], 5)
        self.assertEqual(self.post("speak", {"question_number": 5}).status_code, 409)
        self.assertTrue(self.post("stop").json["ok"])
        self.assertEqual(self.callback(6).status_code, 410)
        self.assertEqual(len(self.client.get("/api/history").json["interviews"]), 1)

    def test_configuration_failure_does_not_start_interview(self):
        with patch.object(agora, "readiness", return_value=(False, "Not deployed")), patch("interview_session.generate_first_question") as generate:
            self.assertEqual(self.client.post("/api/live/start", json={"topic": "DBMS", "request_id": "test-request-000002"}).status_code, 503)
            generate.assert_not_called()

    def test_expired_tokens_and_callback_are_rejected(self):
        self.start()
        state, revision, owner = live_store.load(self.live_id)
        state["expires_at"] = time.time() - 1
        live_store.save(state, owner, revision)
        self.assertEqual(self.post("credentials").status_code, 409)
        self.assertEqual(self.post("connect").status_code, 409)
        self.assertEqual(self.callback(0).status_code, 410)

    def test_session_credentials_are_limited_and_not_cached(self):
        self.start()
        result = self.post("credentials")
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertNotIn("b" * 32, result.text)
        self.assertNotIn(agora.callback_key(self.live_id), result.text)
        self.assertNotEqual(result.json["connection"]["uid"], int(result.json["connection"]["agent_uid"]))


class VoiceTransportTests(unittest.TestCase):
    def test_unicode_questions_are_not_truncated_or_rewritten(self):
        question = "Why does naïve caching fail? Explain Ω, joins, and concurrent writes. " * 35
        chunks = list(agora.speech_chunks(question))
        self.assertEqual("".join(chunks), question)
        self.assertTrue(all(0 < len(chunk.encode()) <= 512 for chunk in chunks))

    def test_provider_errors_are_redacted(self):
        with patch.object(agora, "token", return_value="private-token"), patch.object(agora.httpx, "post", side_effect=RuntimeError("private-token")):
            with self.assertRaises(agora.VoiceError) as error:
                agora.call({"channel": "test", "agent_uid": 1}, "join")
            self.assertNotIn("private-token", str(error.exception))


if __name__ == "__main__":
    unittest.main()
