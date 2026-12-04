import sys

with open("panel_routes.py", "r") as f:
    content = f.read()

content = "from agenda_planner import generate_agenda\n" + content

with open("panel_routes.py", "w") as f:
    f.write(content)
