"""The interview transcript the dashboard reads back after a mock interview.

The interviewer already turns the candidate's speech into text with Groq
Whisper, so it writes the transcript itself from those final results instead
of a second agent running its own speech to text stream. Lines keep the format
the old Deepgram transcriber used, one per line:

    [2026-11-29 12:00:05] USER: I build data pipelines.
    [2026-11-29 12:00:09] AI transcribed: What tools do you use?

This module has no LiveKit imports, so the tests can run it without the agent
packages installed.
"""

import datetime
from pathlib import Path


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class TranscriptLog:
    def __init__(self, path, clock=utc_now):
        self.path = Path(path)
        self.clock = clock
        self.entries = []
        self.path.touch(exist_ok=True)

    def start(self):
        """Begin a new interview with an empty file."""
        self.entries = []
        self.path.write_text("", encoding="utf-8")

    def _write(self, role, label, text):
        timestamp = self.clock().strftime("%Y-%m-%d %H:%M:%S")
        self.entries.append({"timestamp": timestamp, "role": role, "text": text})
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(f"[{timestamp}] {label}: {text}\n")

    def on_user_transcribed(self, event):
        """Record a final Whisper transcript of the candidate and skip partial ones."""
        if not getattr(event, "is_final", False):
            return
        text = (getattr(event, "transcript", "") or "").strip()
        if text:
            self._write("user", "USER", text)

    def on_conversation_item(self, event):
        """Record the interviewer's replies. The candidate's lines come from Whisper."""
        item = getattr(event, "item", None)
        if getattr(item, "role", None) != "assistant":
            return
        text = (getattr(item, "text_content", None) or "").strip()
        if text:
            self._write("ai", "AI transcribed", text)

    def summary(self):
        lines = ["=== FULL CONVERSATION ==="]
        lines += [f"[{e['timestamp']}] {e['role'].upper()}: {e['text']}" for e in self.entries]
        return "\n".join(lines)
