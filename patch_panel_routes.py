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
                config[p] = val"""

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
            config[persona] = 3  # Legacy 1-on-1 mode expects 6 turns (3 main, 3 probe)"""

content = content.replace(start_panel_old, start_panel_new)

with open("panel_routes.py", "w") as f:
    f.write(content)
