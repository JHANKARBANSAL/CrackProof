import pytest
with open("test_panel.py", "r") as f:
    text = f.read()
text = text.replace('state = self.advance(panel_id)', 'print("ITERATION:", number); state = self.advance(panel_id)')
with open("test_panel.py", "w") as f:
    f.write(text)
