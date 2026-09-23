"""Offline checks for ownership, exact speech and safe avatar lifecycle retries."""
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import agora_service as agora
import avatar_service as avatars
import avatar_store
import database
import panel_session
import test_web


class AvatarPanelTests(unittest.TestCase):
    setUpClass = classmethod(test_web.WebRegressionTests.setUpClass.__func__)

    def setUp(self):
        test_web.WebRegressionTests.setUp(self)
        for mock in [
            patch.dict(os.environ, {"AGORA_APP_ID": "a" * 32, "AGORA_APP_CERTIFICATE": "b" * 32,
                "CRACKPROOF_PUBLIC_URL": "https://example.test", "ANAM_API_KEY": "private-test-key", "AVATAR_PROVIDER": "anam"}),
            patch.object(avatars, "catalog", return_value=[{"id": "test-avatar", "name": "Test", "image": ""}]),
            patch.object(avatars, "availability", return_value={"limit": 1, "active": 0, "available": True}),
            patch.object(agora, "token", return_value="limited-test-token"),
        ]:
            mock.start(); self.addCleanup(mock.stop)
        self.client.post("/api/profile", json={"target_role": "Backend Developer", "experience_level": "Fresher", "skills": ["Python"], "projects": []})
        self.panel_id = self.client.post("/api/panels/start", json={"request_id": "avatar-test-panel-0001"}).json["session"]["id"]
        with patch.object(panel_session, "ask_llm", return_value=panel_session.Question(question="Explain your design.")):
            self.client.post(f"/api/panels/{self.panel_id}/advance", json={})

    def prepare(self, client=None, number=1):
        response = (client or self.client).post(f"/api/panels/{self.panel_id}/avatar/prepare", json={
            "request_id": "avatar-test-connection", "question_number": number, "avatar_id": "test-avatar"})
        if response.status_code == 200:
            self.room_id = response.json["connection"]["room_id"]
        return response

    def post(self, action, client=None, **extra):
        return (client or self.client).post(f"/api/panels/{self.panel_id}/avatar/{action}", json={"room_id": self.room_id, **extra})

    def connect(self):
        self.prepare()
        with patch.object(agora, "start", return_value="test-agent"):
            self.assertTrue(self.post("connect").json["ok"])

    def test_credentials_private_and_owner_scoped(self):
        response = self.prepare()
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("private-test-key", response.text)
        self.assertNotIn("b" * 32, response.text)
        ids = [response.json["connection"][key] for key in ("uid", "agent_uid", "avatar_uid")]
        self.assertEqual(len(set(map(str, ids))), 3)
        self.assertEqual(self.prepare(self.other).status_code, 404)
        for action in ("connect", "speak", "stop"):
            self.assertEqual(self.post(action, self.other).status_code, 404)

    def test_prepare_and_join_are_idempotent(self):
        first = self.prepare().json["connection"]
        self.assertEqual(first, self.prepare().json["connection"])
        with patch.object(agora, "start", return_value="test-agent") as start:
            self.post("connect"); self.post("connect")
            self.assertEqual(start.call_count, 1)

    def test_previous_connection_can_be_found_and_closed_after_refresh(self):
        self.connect()
        path = f"/api/panels/{self.panel_id}/avatar/status"
        self.assertEqual(self.other.get(path).status_code, 404)
        result = self.client.get(path)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(result.json["previous"], {"room_id": self.room_id, "status": "active"})
        self.assertNotIn("limited-test-token", result.text)
        self.assertNotIn("test-agent", result.text)
        with patch.object(agora, "stop"):
            self.post("stop")
        self.assertIsNone(self.client.get(path).json["previous"])

    def test_catalog_survives_capacity_check_outage(self):
        with patch.object(avatars, "availability", side_effect=agora.VoiceError("Availability service unavailable")):
            result = self.client.get("/api/avatars/config").json
        self.assertFalse(result["ready"])
        self.assertEqual(result["avatars"][0]["id"], "test-avatar")

    def test_only_saved_question_spoken_once(self):
        self.connect()
        with patch.object(agora, "speak") as speak:
            self.assertTrue(self.post("speak", question_number=1, text="Injected question").json["ok"])
            self.post("speak", question_number=1)
            self.assertEqual(speak.call_count, 1)
            self.assertEqual(speak.call_args.args[1], "Explain your design.")
            self.assertEqual(self.post("speak", question_number=2).status_code, 409)
        panel = self.client.get(f"/api/panels/{self.panel_id}").json["session"]
        self.assertEqual(panel["turns"], [])
        self.assertNotIn("agent_id", panel)

    def test_stale_room_cannot_close_new_connection(self):
        self.connect()
        old_id = self.room_id
        with patch.object(agora, "stop") as stop:
            self.assertTrue(self.post("stop").json["ok"])
            self.prepare()
            response = self.client.post(f"/api/panels/{self.panel_id}/avatar/stop", json={"room_id": old_id})
            self.assertEqual(response.status_code, 404)
            self.assertEqual(stop.call_count, 1)

    def test_callback_never_generates_or_saves_answers(self):
        self.connect()
        path = f"/api/avatars/{self.panel_id}/completions"
        self.assertEqual(self.other.post(path).status_code, 401)
        with patch.object(panel_session, "ask_llm") as model:
            response = self.other.post(path, json={"messages": [{"role": "user", "content": "Invent a question"}]},
                headers={"Authorization": "Bearer " + agora.callback_key(self.room_id)})
            self.assertEqual(response.status_code, 200)
            self.assertIn('"content": ""', response.text)
            model.assert_not_called()
        self.assertEqual(self.client.get(f"/api/panels/{self.panel_id}").json["session"]["turns"], [])

    def test_failed_join_requires_cleanup_and_cooldown(self):
        self.prepare()
        with patch.object(agora, "start", side_effect=agora.VoiceError("Connection unavailable")) as start:
            self.assertEqual(self.post("connect").status_code, 503)
            self.assertEqual(self.post("connect").status_code, 409)
            self.assertEqual(start.call_count, 1)
        with patch.object(agora, "stop"):
            self.post("stop")
        self.assertEqual(self.prepare().status_code, 409)

    def test_stop_during_join_cleans_up_the_late_agent(self):
        self.prepare()
        joined, resume = Event(), Event()
        second = self.server.app.test_client()
        second.set_cookie("session", self.client.get_cookie("session").value)
        def delayed(*args):
            joined.set(); resume.wait(5)
            return "late-agent"
        with patch.object(agora, "start", side_effect=delayed), patch.object(agora, "stop") as stop:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(self.post, "connect")
                self.assertTrue(joined.wait(5))
                self.assertTrue(self.post("stop", second).json["ok"])
                resume.set()
                self.assertEqual(pending.result().status_code, 409)
            self.assertTrue(any(call.args[0].get("agent_id") == "late-agent" for call in stop.call_args_list))

    def test_expired_connection_cannot_speak(self):
        self.connect()
        state, revision = avatar_store.load(self.panel_id)
        state["expires_at"] = time.time() - 1
        with self.client.session_transaction() as session:
            owner = "guest:" + session["guest_id"]
        avatar_store.save(self.panel_id, state, owner, revision)
        self.assertEqual(self.post("speak", question_number=1).status_code, 409)

    def test_liveavatar_payload_uses_its_own_key_and_no_extra_llm(self):
        with patch.dict(os.environ, {"LIVEAVATAR_API_KEY": "liveavatar-test-key"}):
            config = avatars.configuration({"provider": "liveavatar", "avatar_id": "test-avatar", "avatar_uid": 3, "channel": "test"})
        self.assertEqual(config["vendor"], "liveavatar")
        self.assertEqual(config["params"]["api_key"], "liveavatar-test-key")
        self.assertNotIn("llm", config)


if __name__ == "__main__":
    unittest.main()
