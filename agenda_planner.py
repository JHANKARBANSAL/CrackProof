import json
from pydantic import BaseModel, Field
from llm_client import ask_llm

class AgendaItem(BaseModel):
    persona: str = Field(description="The persona ID: 'technical', 'project', or 'hiring'")
    topic: str = Field(description="Specific topic or dimension to test")
    rationale: str = Field(description="Why this was chosen (e.g., JD overlap, Resume project)")

class InterviewAgenda(BaseModel):
    overlap_skills: list[str]
    resume_only_skills: list[str]
    jd_only_skills: list[str]
    items: list[AgendaItem]

AGENDA_PROMPT = """You are an Interview Planner. Your job is to match a candidate's Resume against a Job Description (JD) and create a structured Interview Agenda.

Step 1: MATCH + CLASSIFY
Analyze the provided candidate profile (skills, projects, experience) and the job description (if provided).
Identify:
- Overlap: Skills/tech found in BOTH resume and JD.
- Resume-only: Skills in the resume but NOT in JD.
- JD-only: Requirements in JD but NOT in resume.

Step 2: PRIORITY RULES
Allocate topics for the interview based on the requested question limits per persona.
- Technical Interviewer: Focus on Overlap skills, JD-only (hypothetical), and Resume-only (deep technical).
- Project Reviewer: Focus on actual resume projects. Vary dimensions (architecture, trade-offs, debugging). Do NOT invent projects. If no projects exist, use hypothetical design scenarios based on overlap skills.
- Hiring Manager: Focus on experience, teamwork, ownership, and role fit.

Step 3: AGENDA GENERATION
Create EXACTLY the number of agenda items requested for each persona in the Config.
Do NOT pre-generate exact questions. Generate TOPIC TARGETS (e.g., "Authentication implementation", "DBMS scaling trade-offs").

Config Limits (exact number of items required per persona):
{config}

Candidate Profile (Resume + JD + Role):
{profile}

Return ONLY the JSON schema.
"""

def generate_agenda(profile, config):
    prompt = AGENDA_PROMPT.format(
        config=json.dumps(config, indent=2),
        profile=json.dumps(profile, indent=2)
    )
    return ask_llm(prompt, schema=InterviewAgenda, retries=2)
