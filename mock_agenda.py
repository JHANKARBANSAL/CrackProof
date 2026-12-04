import sys

with open("test_panel.py", "r") as f:
    content = f.read()

setup_old = """    def setUp(self):
        test_web.WebRegressionTests.setUp(self)
        self.eval_patcher = patch.object(panel_session, "evaluate_answer", return_value=test_web.EVALUATION)"""

setup_new = """    def setUp(self):
        test_web.WebRegressionTests.setUp(self)
        from agenda_planner import InterviewAgenda, AgendaItem
        DUMMY = InterviewAgenda(overlap_skills=["Python"], resume_only_skills=[], jd_only_skills=[], items=[
            AgendaItem(persona="technical", topic="Python", rationale="Overlap"),
            AgendaItem(persona="technical", topic="Python2", rationale="Overlap"),
            AgendaItem(persona="technical", topic="Python3", rationale="Overlap"),
            AgendaItem(persona="project", topic="Python", rationale="Overlap"),
            AgendaItem(persona="project", topic="Python2", rationale="Overlap"),
            AgendaItem(persona="project", topic="Python3", rationale="Overlap"),
            AgendaItem(persona="hiring", topic="Python", rationale="Overlap"),
            AgendaItem(persona="hiring", topic="Python2", rationale="Overlap"),
            AgendaItem(persona="hiring", topic="Python3", rationale="Overlap"),
        ])
        import panel_routes
        self.agenda_patcher = patch.object(panel_routes, "generate_agenda", return_value=DUMMY)
        self.agenda_patcher.start()
        self.addCleanup(self.agenda_patcher.stop)
        self.eval_patcher = patch.object(panel_session, "evaluate_answer", return_value=test_web.EVALUATION)"""

content = content.replace(setup_old, setup_new)

with open("test_panel.py", "w") as f:
    f.write(content)
