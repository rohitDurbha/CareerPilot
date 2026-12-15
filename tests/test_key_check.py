"""Checks for the daily Groq and Gemini key check, with the network stubbed out."""

import importlib.util
import io
import json
import wave

import pytest

from conftest import ROOT

spec = importlib.util.spec_from_file_location(
    "key_check", ROOT / ".github" / "scripts" / "key_check.py"
)
key_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(key_check)

GROQ_OK = (200, {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 40}})
GEMINI_OK = (200, {"candidates": [{}], "usageMetadata": {"totalTokenCount": 9}})
KEYS = {"GROQ_API_KEY": "g", "GEMINI_API_KEY": "m"}
LIMITS = {
    "x-ratelimit-limit-requests": "100",
    "x-ratelimit-remaining-requests": "99",
}
SPEECH_OK = (200, b"RIFF....WAVEfmt ", {"content-type": "audio/wav", **LIMITS})
WHISPER_OK = (200, b'{"text": " CareerPilot voice check."}', {"content-type": "application/json"})


@pytest.fixture
def audio(monkeypatch):
    """Groq speech and transcription requests, answered well unless a test says otherwise."""
    sent = []
    answers = {"audio/speech": [SPEECH_OK], "audio/transcriptions": [WHISPER_OK]}

    def fake_post_bytes(url, data, headers, timeout=60):
        sent.append((url, data, headers))
        for fragment, queue in answers.items():
            if url.endswith(fragment):
                return queue.pop(0)
        raise AssertionError(f"unexpected request to {url}")

    monkeypatch.setattr(key_check, "post_bytes", fake_post_bytes)
    return sent, answers


@pytest.fixture
def calls(monkeypatch, audio):
    sent = []
    answers = {}

    def fake_post(url, body, headers, timeout=60):
        sent.append((url, body))
        for fragment, queue in answers.items():
            if fragment in url:
                # An answer may leave out the headers when a test ignores them.
                return (*queue.pop(0), {})[:3]
        raise AssertionError(f"unexpected request to {url}")

    monkeypatch.setattr(key_check, "post_json", fake_post)
    return sent, answers


def test_both_keys_working(calls, capsys):
    sent, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    assert key_check.main(KEYS) == 0
    out = capsys.readouterr().out
    assert "Groq openai/gpt-oss-20b ok" in out and "total=40" in out
    assert "Gemini gemini-3.5-flash-lite ok" in out and "total=9" in out
    assert len(sent) == 2


def test_requests_are_small(calls):
    sent, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    key_check.main(KEYS)
    groq_body, gemini_body = sent[0][1], sent[1][1]
    assert groq_body["max_completion_tokens"] <= 64
    assert groq_body["reasoning_effort"] == "low"
    assert gemini_body["generationConfig"]["maxOutputTokens"] <= 64


def test_retired_groq_models_are_not_used():
    assert not key_check.GROQ_MODEL.startswith("llama-3")


def test_gemini_falls_back_when_the_model_is_refused(calls, capsys, monkeypatch):
    _, answers = calls
    monkeypatch.setattr(
        key_check, "GEMINI_MODELS", ["gemini-2.5-flash-lite", "gemini-3.5-flash-lite"]
    )
    answers["groq"] = [GROQ_OK]
    answers["gemini-2.5-flash-lite"] = [(404, {"error": {"message": "not found"}})]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    assert key_check.main(KEYS) == 0
    assert "Gemini gemini-3.5-flash-lite ok after gemini-2.5-flash-lite" in capsys.readouterr().out


def test_bad_key_fails_the_run(calls, capsys):
    _, answers = calls
    answers["groq"] = [(401, {"error": {"message": "Invalid API Key"}})]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    assert key_check.main(KEYS) == 1
    assert "::error::Groq openai/gpt-oss-20b the key was rejected (401)" in capsys.readouterr().out


def test_rate_limit_is_reported_without_trying_another_model(calls, capsys):
    sent, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [(429, {"error": {"message": "quota"}})]
    assert key_check.main(KEYS) == 1
    assert "rate limited (429)" in capsys.readouterr().out
    assert len(sent) == 2


def test_missing_secret_is_named(calls, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    assert key_check.main({"GROQ_API_KEY": "g"}) == 1
    assert "The GEMINI_API_KEY repository secret is missing" in capsys.readouterr().out


def test_requests_name_the_client(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 200
        headers = {"X-RateLimit-Limit-Requests": "100"}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"{}"

    def fake_urlopen(request, timeout):
        seen.update(request.headers)
        return FakeResponse()

    monkeypatch.setattr(key_check.urllib.request, "urlopen", fake_urlopen)
    answer = key_check.post_json("https://api.example.test", {}, {"Authorization": "Bearer x"})
    assert answer == (200, {}, {"x-ratelimit-limit-requests": "100"})
    assert seen["User-agent"].startswith("careerpilot-key-check")
    assert seen["Authorization"] == "Bearer x"


def test_voice_models_are_checked_with_one_request_each(calls, audio, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    sent, _ = audio

    assert key_check.main(KEYS) == 0

    out = capsys.readouterr().out
    assert len(sent) == 2
    speech_url, speech_data, speech_headers = sent[0]
    assert speech_url.endswith("/audio/speech")
    speech = json.loads(speech_data)
    assert speech["model"] == "canopylabs/orpheus-v1-english"
    assert speech["voice"] == "autumn"
    assert len(speech["input"]) <= 200
    assert speech_headers["Authorization"] == "Bearer g"

    whisper_url, whisper_data, whisper_headers = sent[1]
    assert whisper_url.endswith("/audio/transcriptions")
    assert whisper_headers["Content-Type"].startswith("multipart/form-data; boundary=")
    # Whisper hears the audio Orpheus just spoke.
    assert SPEECH_OK[1] in whisper_data
    assert b"whisper-large-v3-turbo" in whisper_data

    assert "Groq canopylabs/orpheus-v1-english ok" in out
    assert "requests left today 99 of 100" in out
    assert 'Groq whisper-large-v3-turbo ok, heard "CareerPilot voice check."' in out


def test_orpheus_terms_not_accepted_is_explained(calls, audio, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    _, audio_answers = audio
    body = b'{"error": {"message": "The model requires terms acceptance", "code": "model_terms_required"}}'
    audio_answers["audio/speech"] = [(400, body, {})]

    # Accepting the terms is a one time setup step, so it warns and stays green.
    assert key_check.main(KEYS) == 0

    out = capsys.readouterr().out
    assert "::warning::Groq canopylabs/orpheus-v1-english needs its terms accepted" in out
    assert "::error::" not in out
    # Whisper is still checked, on a short silent clip instead.
    assert 'Groq whisper-large-v3-turbo ok' in out


def test_terms_warning_does_not_hide_a_real_failure(calls, audio, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [(401, {"error": {"message": "bad key"}})]
    _, audio_answers = audio
    body = b'{"error": {"message": "The model requires terms acceptance", "code": "model_terms_required"}}'
    audio_answers["audio/speech"] = [(400, body, {})]

    assert key_check.main(KEYS) == 1

    out = capsys.readouterr().out
    assert "::warning::Groq canopylabs/orpheus-v1-english needs its terms accepted" in out
    assert "::error::Gemini gemini-3.5-flash-lite the key was rejected (401)" in out


def test_whisper_failure_fails_the_run(calls, audio, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    _, audio_answers = audio
    audio_answers["audio/transcriptions"] = [(429, b'{"error": {"message": "slow down"}}', {})]

    assert key_check.main(KEYS) == 1
    assert "::error::Groq whisper-large-v3-turbo rate limited (429)" in capsys.readouterr().out


def test_silent_clip_is_a_valid_wav():
    clip = key_check.silent_wav(seconds=1)
    with wave.open(io.BytesIO(clip)) as reader:
        assert reader.getnframes() == reader.getframerate()


def test_multipart_body_carries_the_fields_and_the_file():
    body, content_type = key_check.multipart({"model": "m"}, "file", "a.wav", b"DATA")
    boundary = content_type.split("boundary=", 1)[1]
    assert body.startswith(f"--{boundary}\r\n".encode())
    assert b'name="model"\r\n\r\nm\r\n' in body
    assert b'name="file"; filename="a.wav"' in body
    assert b"DATA" in body
    assert body.endswith(f"--{boundary}--\r\n".encode())


def test_chat_model_reports_what_is_left_today(calls, capsys):
    _, answers = calls
    answers["groq"] = [(*GROQ_OK, {**LIMITS, "x-ratelimit-limit-tokens": "8000"})]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    assert key_check.main(KEYS) == 0
    out = capsys.readouterr().out
    assert "total=40, requests left today 99 of 100" in out
    assert "::error::" not in out


def test_a_lowered_chat_limit_fails_the_run(calls, capsys):
    _, answers = calls
    low = {"x-ratelimit-limit-requests": "50", "x-ratelimit-limit-tokens": "6000"}
    answers["groq"] = [(*GROQ_OK, low)]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    assert key_check.main(KEYS) == 1
    out = capsys.readouterr().out
    assert "::error::Groq now allows 50 requests a day for openai/gpt-oss-20b" in out
    assert "::error::Groq now allows 6000 tokens a minute for openai/gpt-oss-20b" in out


def test_a_lowered_whisper_limit_fails_the_run_even_while_orpheus_waits(calls, audio, capsys):
    _, answers = calls
    answers["groq"] = [GROQ_OK]
    answers["gemini-3.5-flash-lite"] = [GEMINI_OK]
    _, audio_answers = audio
    terms = b'{"error": {"message": "terms", "code": "model_terms_required"}}'
    audio_answers["audio/speech"] = [(400, terms, {})]
    audio_answers["audio/transcriptions"] = [
        (200, b'{"text": ""}', {"x-ratelimit-limit-requests": "40", "x-ratelimit-remaining-requests": "39"})
    ]
    assert key_check.main(KEYS) == 1
    out = capsys.readouterr().out
    assert out.count("Groq now allows 40 requests a day for whisper-large-v3-turbo") == 1
    assert "::warning::Groq canopylabs/orpheus-v1-english needs its terms accepted" in out
