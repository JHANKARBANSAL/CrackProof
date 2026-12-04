import sys

with open("test_panel.py", "r") as f:
    content = f.read()

setup_old = """    def setUp(self):
        super().setUp()
        self.eval_patcher = patch.object(panel_session, "evaluate_answer", return_value=test_web.EVALUATION)
        self.eval_patcher.start()
        self.addCleanup(self.eval_patcher.stop)"""

setup_new = """    def setUp(self):
        test_web.WebRegressionTests.setUp(self)
        self.eval_patcher = patch.object(panel_session, "evaluate_answer", return_value=test_web.EVALUATION)
        self.eval_patcher.start()
        self.addCleanup(self.eval_patcher.stop)"""

content = content.replace(setup_old, setup_new)

with open("test_panel.py", "w") as f:
    f.write(content)
