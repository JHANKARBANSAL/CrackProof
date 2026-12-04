import sys

with open("panel_session.py", "r") as f:
    content = f.read()

new_session_old = """def new_session(panel_id, profile, persona=None, config=None):
    if config is None:
        config = {"technical": 1, "project": 1, "hiring": 1}
    return {"id": panel_id, "created_at": datetime.now(timezone.utc).isoformat(),
            "selected_persona": persona, "config": config,"""

new_session_new = """def new_session(panel_id, profile, persona=None, config=None, agenda=None):
    if config is None:
        config = {"technical": 1, "project": 1, "hiring": 1}
    return {"id": panel_id, "created_at": datetime.now(timezone.utc).isoformat(),
            "selected_persona": persona, "config": config, "agenda": agenda,"""

content = content.replace(new_session_old, new_session_new)

next_question_old = """    is_probe = has_pending_probe(turns)
    q_type = "probe" if is_probe else "main"
    
    probe_instruction = (
        "This is a follow-up probe. Probe the previous answer, including gaps or trade-offs. "
        "Use the latest saved probe strategy and target when supplied to address a knowledge gap. "
        "For project/hiring answers use concrete gaps in the conversation, not technical correctness scores."
    ) if is_probe else (
        "This is a new main question. Do not probe the previous answer, start a new topic within your focus."
    )"""

next_question_new = """    is_probe = has_pending_probe(turns)
    q_type = "probe" if is_probe else "main"
    
    target_topic = None
    target_rationale = None
    main_count = len([t for t in turns if t.get("type") == "main"])
    
    if state.get("agenda") and not is_probe:
        persona_items = [item for item in state["agenda"].get("items", []) if item.get("persona") == active_persona]
        if main_count < len(persona_items):
            target_topic = persona_items[main_count].get("topic")
            target_rationale = persona_items[main_count].get("rationale")
    
    if is_probe:
        probe_instruction = (
            "This is a follow-up probe. Probe the previous answer, including gaps or trade-offs. "
            "Use the latest saved probe strategy and target when supplied to address a knowledge gap. "
            "For project/hiring answers use concrete gaps in the conversation, not technical correctness scores."
        )
    elif target_topic:
        probe_instruction = (
            f"This is a new main question. Do not probe the previous answer. "
            f"YOUR ASSIGNED TOPIC FOR THIS QUESTION IS: '{target_topic}'. RATIONALE: '{target_rationale}'. "
            f"Focus exactly on testing this specific topic based on the rationale."
        )
    else:
        probe_instruction = (
            "This is a new main question. Do not probe the previous answer, start a new topic within your focus."
        )"""

content = content.replace(next_question_old, next_question_new)

with open("panel_session.py", "w") as f:
    f.write(content)
