"""Covers how the interviewer learns which job it is interviewing for."""

import sys
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent.parent / "interview_agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import job_context  # noqa: E402


def test_without_a_job_the_interview_stays_general():
    text = job_context.interview_instructions({})
    assert text == job_context.BASE_INSTRUCTIONS
    assert "Job description" not in text


def test_the_job_title_and_description_join_the_instructions():
    text = job_context.interview_instructions(
        {"CAREERPILOT_JOB_TITLE": "Data Analyst", "CAREERPILOT_JOB_DESCRIPTION": "Build SQL dashboards."}
    )
    assert text.startswith(job_context.BASE_INSTRUCTIONS)
    assert "for the Data Analyst role" in text
    assert "Job description: Build SQL dashboards." in text


def test_a_title_alone_is_enough():
    text = job_context.interview_instructions({"CAREERPILOT_JOB_TITLE": "Data Analyst"})
    assert "for the Data Analyst role" in text
    assert "Job description" not in text


def test_long_or_messy_text_is_cut_and_flattened():
    text = job_context.interview_instructions(
        {
            "CAREERPILOT_JOB_TITLE": "  Senior\n\nEngineer  ",
            "CAREERPILOT_JOB_DESCRIPTION": "word " * 1000,
        }
    )
    assert "for the Senior Engineer role" in text
    description = text.split("Job description: ", 1)[1]
    assert len(description) <= job_context.DESCRIPTION_LIMIT
    assert "\n" not in description


def test_the_interviewer_uses_these_instructions():
    source = (AGENT_DIR / "interviewer.py").read_text(encoding="utf-8")
    assert "job_settings(os.environ, ctx.job.metadata)" in source
    assert "interview_instructions(job)" in source
