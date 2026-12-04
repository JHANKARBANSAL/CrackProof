import sys

with open("panel_routes.py", "r") as f:
    content = f.read()

start_panel_old = """        config = {"technical": 1, "project": 1, "hiring": 1}
        if "config" in data:
            user_config = data["config"]
            if not isinstance(user_config, dict):
                return fail("Invalid configuration format.", 400)
            for p in ["technical", "project", "hiring"]:
                val = user_config.get(p)
                if val is None or type(val) is not int or val < 1 or val > 5:
                    return fail(f"Invalid question count for {p}. Must be an integer between 1 and 5.", 400)
                config[p] = val
        elif persona is not None:
            config[persona] = 3  # Legacy 1-on-1 mode expects 6 turns (3 main, 3 probe)
                
        if persona is not None and persona not in {item["id"] for item in panel_session.PERSONAS}:"""

start_panel_new = """        config = {"technical": 1, "project": 1, "hiring": 1}
        if "config" in data:
            user_config = data["config"]
            if not isinstance(user_config, dict):
                return fail("Invalid configuration format.", 400)
            for p in ["technical", "project", "hiring"]:
                val = user_config.get(p)
                if val is None or type(val) is not int or val < 1 or val > 5:
                    return fail(f"Invalid question count for {p}. Must be an integer between 1 and 5.", 400)
                config[p] = val
        elif persona is not None:
            config = {persona: 3}  # Upgrade legacy 1-on-1 to smart mode (3 main, max 1 probe each = max 6 turns)
            
        if persona is not None and persona not in {item["id"] for item in panel_session.PERSONAS}:"""

content = content.replace(start_panel_old, start_panel_new)

answer_panel_old = """        state["turns"].append({**state["current"], "answer": answer.strip()})
        state["current"] = None
        total_planned_turns = sum(state.get("config", {"technical": 1, "project": 1, "hiring": 1}).values()) * 2
        if state.get("selected_persona"):
            total_planned_turns = state.get("config", {}).get(state["selected_persona"], 1) * 2
            
        if len(state["turns"]) >= total_planned_turns:
            state["status"] = "report_pending"
        return commit(state, revision)"""

answer_panel_new = """        state["turns"].append({**state["current"], "answer": answer.strip()})
        state["current"] = None
        
        # Determine if the interview is complete based on persona progression
        config = state.get("config", {"technical": 1, "project": 1, "hiring": 1})
        if not panel_session.get_active_persona(state, config):
            state["status"] = "report_pending"
            
        return commit(state, revision)"""

content = content.replace(answer_panel_old, answer_panel_new)

with open("panel_routes.py", "w") as f:
    f.write(content)
