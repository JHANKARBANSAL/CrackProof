import sys

with open("panel_routes.py", "r") as f:
    content = f.read()

answer_panel_old = """        # Determine if the interview is complete based on persona progression
        config = state.get("config", {"technical": 1, "project": 1, "hiring": 1})
        if not panel_session.get_active_persona(state, config):
            state["status"] = "report_pending"
            
        return commit(state, revision)"""

answer_panel_new = """        # If the last turn was a probe, we know for sure if the persona is done.
        # But if it was a main question, we don't know until evaluate_latest sets needs_probe.
        # So we leave status=active and let advance_panel set report_pending if needed.
        return commit(state, revision)"""

content = content.replace(answer_panel_old, answer_panel_new)

advance_panel_old = """        if needs_evaluation:
            if not panel_session.evaluate_latest(state):
                return fail("Your answer is saved. Evaluation is unavailable; retry to continue.", 502)
            if not database.save_panel(state, owner_key(), revision):
                return fail("This interview changed. Reopen the saved session.", 409)
            revision += 1
        if state["status"] == "report_pending":
            report = panel_session.build_report(state)"""

advance_panel_new = """        if needs_evaluation:
            if not panel_session.evaluate_latest(state):
                return fail("Your answer is saved. Evaluation is unavailable; retry to continue.", 502)
            if not database.save_panel(state, owner_key(), revision):
                return fail("This interview changed. Reopen the saved session.", 409)
            revision += 1
            
        config = state.get("config", {"technical": 1, "project": 1, "hiring": 1})
        if not panel_session.get_active_persona(state, config):
            state["status"] = "report_pending"
            
        if state["status"] == "report_pending":
            report = panel_session.build_report(state)"""

content = content.replace(advance_panel_old, advance_panel_new)

with open("panel_routes.py", "w") as f:
    f.write(content)
