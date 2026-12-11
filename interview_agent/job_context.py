"""Tell the interviewer which job the candidate is practising for.

The backend starts the interviewer from the dashboard's Train button. A local
interviewer process gets the job as CAREERPILOT_JOB_TITLE and
CAREERPILOT_JOB_DESCRIPTION, and an interviewer sent by LiveKit agent dispatch
gets it as JSON job metadata with job_title and job_description, which
job_settings() folds into the same two names. GPT-OSS 20B
reads the instructions on every reply, so the description is cut to 1,200
characters (about 300 tokens) to keep each interview inside its share of the
Groq free tier in groq_budget.py.

This module has no LiveKit imports, so it can be tested on its own.
"""

from __future__ import annotations

import json
import re

BASE_INSTRUCTIONS = (
    "You are a professional AI interviewer conducting a job interview. "
    "Start with a greeting, then ask 'Their name, Tell me about yourself'. "
    "Ask one question about the resume and one behavioural question but make sure to ask one question at a time, following up when needed. "
    "End politely by asking for the candidate’s questions or any related concerns they might have. "
    "Your replies are spoken aloud, so keep each one to one or two short sentences "
    "with no lists, markdown or emoji."
)

TITLE_LIMIT = 200
DESCRIPTION_LIMIT = 1200


def _clean(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit].strip()


def interview_instructions(env) -> str:
    """The interviewer's instructions, naming the job when the backend sent one."""
    title = _clean(env.get("CAREERPILOT_JOB_TITLE"), TITLE_LIMIT)
    description = _clean(env.get("CAREERPILOT_JOB_DESCRIPTION"), DESCRIPTION_LIMIT)
    if not title and not description:
        return BASE_INSTRUCTIONS
    parts = [BASE_INSTRUCTIONS]
    role = f"the {title} role" if title else "this role"
    parts.append(
        f"The candidate is practising for {role}, so make the resume and behavioural "
        "questions fit the job."
    )
    if description:
        parts.append(f"Job description: {description}")
    return " ".join(parts)


def job_settings(env, metadata) -> dict:
    """The job for this interview, preferring dispatch metadata over the environment.

    LiveKit hands the metadata over as a string. Anything that is not a JSON
    object, such as an empty string from a plain `connect --room` start, leaves
    the environment as it is.
    """
    settings = {
        "CAREERPILOT_JOB_TITLE": env.get("CAREERPILOT_JOB_TITLE", ""),
        "CAREERPILOT_JOB_DESCRIPTION": env.get("CAREERPILOT_JOB_DESCRIPTION", ""),
    }
    try:
        data = json.loads(metadata) if isinstance(metadata, str) and metadata.strip() else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        return settings
    for key, name in (("job_title", "CAREERPILOT_JOB_TITLE"), ("job_description", "CAREERPILOT_JOB_DESCRIPTION")):
        if isinstance(data.get(key), str) and data[key].strip():
            settings[name] = data[key]
    return settings
