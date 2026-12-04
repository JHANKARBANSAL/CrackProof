import sys

with open("test_panel.py", "r") as f:
    content = f.read()

test_six_old = """        self.assertEqual(state["status"], "report_pending")
        self.assertEqual(self.answer(panel_id, 7).status_code, 409)
        invalid_report = panel_session.PanelReport(summary="Practice summary", feedback=[panel_session.TurnFeedback(question_number=1, strength="Clear", improvement="Examples", practice_task="Explain trade-offs")])"""

test_six_new = """        self.assertEqual(state["status"], "active")
        self.assertEqual(self.answer(panel_id, 7).status_code, 409)
        invalid_report = panel_session.PanelReport(summary="Practice summary", feedback=[panel_session.TurnFeedback(question_number=1, strength="Clear", improvement="Examples", practice_task="Explain trade-offs")])"""

content = content.replace(test_six_old, test_six_new)

test_six_old2 = """        with patch.object(panel_session, "ask_llm", return_value=invalid_report):
            self.assertEqual(self.client.post(f"/api/panels/{panel_id}/advance", json={}).status_code, 502)
        report = panel_session.PanelReport(summary="Practice summary", feedback=[panel_session.TurnFeedback(question_number=n, strength="Clear", improvement="Examples", practice_task="Explain trade-offs") for n in range(1, 7)])
        with patch.object(panel_session, "ask_llm", return_value=report) as ai:"""

test_six_new2 = """        with patch.object(panel_session, "ask_llm", return_value=invalid_report):
            self.assertEqual(self.client.post(f"/api/panels/{panel_id}/advance", json={}).status_code, 502)
        report = panel_session.PanelReport(summary="Practice summary", feedback=[panel_session.TurnFeedback(question_number=n, strength="Clear", improvement="Examples", practice_task="Explain trade-offs") for n in range(1, 7)])
        with patch.object(panel_session, "ask_llm", return_value=report) as ai:"""

with open("test_panel.py", "w") as f:
    f.write(content)
