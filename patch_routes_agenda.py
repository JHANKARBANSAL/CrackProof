import sys

with open("panel_routes.py", "r") as f:
    content = f.read()

import_stat = """import re
import time
from datetime import datetime, timezone"""

import_stat_new = """import re
import time
from datetime import datetime, timezone
from agenda_planner import generate_agenda"""

content = content.replace(import_stat, import_stat_new)

start_stat = """        profile = database.load_profile(owner)
        if not profile:
            return fail("Save your target role and skills in My Profile first.", 400)
        state = panel_session.new_session(panel_id, profile, persona, config)"""

start_stat_new = """        profile = database.load_profile(owner)
        if not profile:
            return fail("Save your target role and skills in My Profile first.", 400)
            
        agenda = generate_agenda(profile, config)
        agenda_dump = agenda.model_dump() if agenda else None
        
        state = panel_session.new_session(panel_id, profile, persona, config, agenda_dump)"""

content = content.replace(start_stat, start_stat_new)

with open("panel_routes.py", "w") as f:
    f.write(content)
