"""Checks the interview transcript that replaced the separate Deepgram transcriber."""

import ast
import datetime
import sys
from types import SimpleNamespace

from conftest import ROOT

AGENT_DIR = ROOT / "interview_agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import transcript_log as tl  # noqa: E402

NOON = datetime.datetime(2026, 11, 29, 12, 0, 5)


def clock():
    return NOON


def test_final_candidate_lines_are_written_in_the_old_transcriber_format(tmp_path):
    path = tmp_path / "user_transcribed_log.txt"
    log = tl.TranscriptLog(path, clock=clock)

    log.on_user_transcribed(SimpleNamespace(is_final=True, transcript="  I build data pipelines. "))

    assert path.read_text(encoding="utf-8") == "[2026-11-29 12:00:05] USER: I build data pipelines.\n"
    assert log.entries == [
        {"timestamp": "2026-11-29 12:00:05", "role": "user", "text": "I build data pipelines."}
    ]


def test_partial_and_empty_candidate_transcripts_are_skipped(tmp_path):
    path = tmp_path / "log.txt"
    log = tl.TranscriptLog(path, clock=clock)

    log.on_user_transcribed(SimpleNamespace(is_final=False, transcript="I build"))
    log.on_user_transcribed(SimpleNamespace(is_final=True, transcript="   "))
    log.on_user_transcribed(SimpleNamespace(transcript="no final flag"))

    assert path.read_text(encoding="utf-8") == ""
    assert log.entries == []


def test_interviewer_lines_are_written_but_the_candidate_is_not_logged_twice(tmp_path):
    path = tmp_path / "log.txt"
    log = tl.TranscriptLog(path, clock=clock)

    log.on_conversation_item(SimpleNamespace(item=SimpleNamespace(role="assistant", text_content=" Hello there. ")))
    # The candidate's chat item repeats a line already logged from Whisper.
    log.on_conversation_item(SimpleNamespace(item=SimpleNamespace(role="user", text_content="Hi")))
    log.on_conversation_item(SimpleNamespace(item=SimpleNamespace(role="assistant", text_content=None)))

    assert path.read_text(encoding="utf-8") == "[2026-11-29 12:00:05] AI transcribed: Hello there.\n"
    assert [entry["role"] for entry in log.entries] == ["ai"]


def test_a_new_interview_starts_an_empty_log(tmp_path):
    path = tmp_path / "log.txt"
    path.write_text("[old] USER: last interview\n", encoding="utf-8")

    log = tl.TranscriptLog(path, clock=clock)
    log.start()

    assert path.read_text(encoding="utf-8") == ""


def test_summary_lists_the_whole_conversation_in_order(tmp_path):
    log = tl.TranscriptLog(tmp_path / "log.txt", clock=clock)
    log.on_conversation_item(SimpleNamespace(item=SimpleNamespace(role="assistant", text_content="Tell me about yourself.")))
    log.on_user_transcribed(SimpleNamespace(is_final=True, transcript="I am Rohit."))

    assert log.summary() == (
        "=== FULL CONVERSATION ===\n"
        "[2026-11-29 12:00:05] AI: Tell me about yourself.\n"
        "[2026-11-29 12:00:05] USER: I am Rohit."
    )


def test_interviewer_writes_the_transcript_from_its_own_whisper_stream():
    source = (AGENT_DIR / "interviewer.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    assert "transcript_log" in imported
    assert '"user_input_transcribed"' in source
    assert '"conversation_item_added"' in source
    assert "user_transcribed_log.txt" in source


def test_deepgram_and_the_second_agent_are_gone():
    assert not (AGENT_DIR / "transcriber.py").exists()
    for name in ("requirements.txt", ".env.example", "README.md", "interviewer.py"):
        text = (AGENT_DIR / name).read_text(encoding="utf-8").lower()
        assert "deepgram" not in text, f"{name} still mentions Deepgram"
