import sys

with open("test_panel.py", "r") as f:
    content = f.read()

setup_old = """    setUpClass = classmethod(test_web.WebRegressionTests.setUpClass.__func__)
    setUp = test_web.WebRegressionTests.setUp
    login = test_web.WebRegressionTests.login"""

setup_new = """    setUpClass = classmethod(test_web.WebRegressionTests.setUpClass.__func__)
    
    def setUp(self):
        super().setUp()
        self.eval_patcher = patch.object(panel_session, "evaluate_answer", return_value=test_web.EVALUATION)
        self.eval_patcher.start()
        self.addCleanup(self.eval_patcher.stop)
        
    login = test_web.WebRegressionTests.login"""

content = content.replace(setup_old, setup_new)

with open("test_panel.py", "w") as f:
    f.write(content)
