import sys

with open("panel_routes.py", "r") as f:
    content = f.read()

eval_old = """        needs_evaluation = bool(state.get("selected_persona") and state["turns"] and
            state["turns"][-1]["persona"] == "technical" and "evaluation" not in state["turns"][-1])"""

eval_new = """        needs_evaluation = bool(state["turns"] and "evaluation" not in state["turns"][-1])"""

content = content.replace(eval_old, eval_new)

with open("panel_routes.py", "w") as f:
    f.write(content)
