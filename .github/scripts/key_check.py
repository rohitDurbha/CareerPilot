"""Send one tiny prompt to each model CareerPilot uses so a dead key or model fails the run.

Reads GROQ_API_KEY and GEMINI_API_KEY from the environment. Each model gets
one short request with a capped answer, so a daily run uses a negligible share
of the free tier. The script prints the model used and the tokens or rate limit
headers each provider reported, and exits with status 1 when any check fails.

A model whose terms have not been accepted yet in the Groq console is a one
time setup step for Rohit, not a broken key, so it is printed as a warning and
leaves the run green. Otherwise the run would stay red every day until that
step is done and hide a key that really stops working in the meantime.

The interviewer's voice models are checked too. Orpheus speaks one short
sentence and Whisper transcribes that same audio, so each voice model gets one
request a day. When Orpheus fails, Whisper hears one second of silence instead
so both failures still show up separately.

Free tier limits checked on November 25 and 27, 2026
  Groq openai/gpt-oss-20b   30 requests and 8K tokens a minute,
                            1K requests and 200K tokens a day
  Groq canopylabs/orpheus-v1-english
                            10 requests and 1.2K tokens a minute,
                            100 requests and 3.6K tokens a day,
                            200 characters per request
  Groq whisper-large-v3-turbo
                            20 requests a minute, 2K requests a day,
                            7.2K audio seconds an hour, 28.8K a day
                            (console.groq.com/docs/rate-limits)
  One daily run takes 1 of the 100 Orpheus requests and about 10 tokens, and
  1 Whisper request billed as 10 audio seconds. The interviewer budget shares
  out 80% of the daily limits, so the key check fits in what is left.
  Gemini                    published only in the Google AI Studio dashboard,
                            so this check stays at one request a day

The Llama 3.1 and 3.3 models on Groq were shut down on August 16, 2026, which
is why the check uses gpt-oss-20b. Gemini 2.5 Flash-Lite answers 404 "no
longer available to new users" for this key, so the check uses the stable
Gemini 3.5 Flash-Lite. GEMINI_MODELS can list fallbacks, separated by commas,
which are tried in order when a model is refused.
"""

from __future__ import annotations

import io
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
import wave

PROMPT = "Reply with the single word ok."

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b"

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_MODELS = [
    m.strip()
    for m in (os.environ.get("GEMINI_MODELS", "") or "gemini-3.5-flash-lite").split(",")
    if m.strip()
]

GROQ_SPEECH_URL = "https://api.groq.com/openai/v1/audio/speech"
GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# The same models and voice the interviewer uses (interview_agent/groq_budget.py).
TTS_MODEL = "canopylabs/orpheus-v1-english"
TTS_VOICE = "autumn"
STT_MODEL = "whisper-large-v3-turbo"
VOICE_LINE = "CareerPilot voice check."

USER_AGENT = "careerpilot-key-check/1.0"

# Statuses that mean this model is not offered to the key, so the next model
# is worth trying. Anything else is reported as it is.
MODEL_REFUSED = {403, 404}


class CheckFailed(Exception):
    pass


def post_json(url, body, headers, timeout=60):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        # Groq sits behind Cloudflare, which refuses Python's default
        # User-Agent with "error code: 1010", so name the client instead.
        headers={
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            **headers,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "replace")
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"error": text[:300]}
    except OSError as error:
        return 0, {"error": str(error)}


def post_bytes(url, data, headers, timeout=60):
    """POST raw bytes and return the status, the raw answer and its headers."""
    request = urllib.request.Request(
        url, data=data, headers={"User-Agent": USER_AGENT, **headers}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as error:
        return error.code, error.read(), {k.lower(): v for k, v in (error.headers or {}).items()}
    except OSError as error:
        return 0, json.dumps({"error": str(error)}).encode("utf-8"), {}


def decode(raw):
    try:
        return json.loads(raw or b"{}")
    except ValueError:
        return {"error": raw[:300].decode("utf-8", "replace")}


def multipart(fields, file_field, filename, content):
    """Build a multipart/form-data body by hand, since only the standard library is used."""
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
            f'filename="{filename}"\r\nContent-Type: audio/wav\r\n\r\n'
        ).encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def silent_wav(seconds=1, rate=16000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(b"\x00\x00" * rate * seconds)
    return buffer.getvalue()


def limits(headers):
    """Groq's rate limit headers show this key's real daily request allowance."""
    left = headers.get("x-ratelimit-remaining-requests")
    total = headers.get("x-ratelimit-limit-requests")
    if left and total:
        return f", requests left today {left} of {total}"
    return ""


TERMS_REQUIRED = "needs its terms accepted once in the Groq console playground"


def explain(status, body):
    if status == 401:
        return "the key was rejected (401), so it is wrong or revoked"
    if status == 429:
        return "rate limited (429), so the free tier allowance is used up for now"
    detail = body.get("error") if isinstance(body, dict) else body
    if isinstance(detail, dict) and detail.get("code") == "model_terms_required":
        return TERMS_REQUIRED
    if isinstance(detail, dict):
        detail = detail.get("message") or detail
    return f"answered {status}: {str(detail)[:300]}"


def check_groq(key):
    status, body = post_json(
        GROQ_URL,
        {
            "model": GROQ_MODEL,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_completion_tokens": 64,
            "reasoning_effort": "low",
        },
        {"Authorization": f"Bearer {key}"},
    )
    if status != 200 or not body.get("choices"):
        raise CheckFailed(f"Groq {GROQ_MODEL} {explain(status, body)}")
    usage = body.get("usage") or {}
    return (
        f"Groq {GROQ_MODEL} ok, tokens prompt={usage.get('prompt_tokens')} "
        f"completion={usage.get('completion_tokens')} total={usage.get('total_tokens')}"
    )


def check_gemini(key):
    refused = []
    for model in GEMINI_MODELS:
        status, body = post_json(
            GEMINI_URL.format(model=model),
            {
                "contents": [{"parts": [{"text": PROMPT}]}],
                "generationConfig": {"maxOutputTokens": 64},
            },
            {"x-goog-api-key": key},
        )
        if status == 200 and body.get("candidates"):
            usage = body.get("usageMetadata") or {}
            note = f" after {', '.join(refused)} was refused" if refused else ""
            return (
                f"Gemini {model} ok{note}, tokens prompt={usage.get('promptTokenCount')} "
                f"output={usage.get('candidatesTokenCount')} total={usage.get('totalTokenCount')}"
            )
        if status in MODEL_REFUSED:
            print(f"Gemini {model} {explain(status, body)}, trying the next model")
            refused.append(model)
            continue
        raise CheckFailed(f"Gemini {model} {explain(status, body)}")
    raise CheckFailed(f"Gemini refused every model it was offered: {', '.join(refused)}")


def check_groq_voice(key):
    """Speak one line with Orpheus, then transcribe it with Whisper.

    Returns the report lines and the failures, so one model failing never hides
    the other.
    """
    auth = {"Authorization": f"Bearer {key}"}
    reports, failures = [], []

    status, raw, headers = post_bytes(
        GROQ_SPEECH_URL,
        json.dumps(
            {"model": TTS_MODEL, "voice": TTS_VOICE, "input": VOICE_LINE, "response_format": "wav"}
        ).encode("utf-8"),
        {"Content-Type": "application/json", **auth},
    )
    if status == 200 and raw:
        audio = raw
        reports.append(
            f"Groq {TTS_MODEL} ok, spoke {len(VOICE_LINE)} characters "
            f"into {len(raw)} bytes{limits(headers)}"
        )
    else:
        audio = silent_wav()
        failures.append(f"Groq {TTS_MODEL} {explain(status, decode(raw))}")

    body, content_type = multipart(
        {"model": STT_MODEL, "language": "en", "response_format": "json", "temperature": "0"},
        "file",
        "voice-check.wav",
        audio,
    )
    status, raw, headers = post_bytes(
        GROQ_TRANSCRIBE_URL, body, {"Content-Type": content_type, **auth}
    )
    answer = decode(raw)
    if status == 200 and isinstance(answer, dict) and "text" in answer:
        heard = answer["text"].strip()
        reports.append(f'Groq {STT_MODEL} ok, heard "{heard[:80]}"{limits(headers)}')
    else:
        failures.append(f"Groq {STT_MODEL} {explain(status, answer)}")
    return reports, failures


def report_voice(key):
    reports, failures = check_groq_voice(key)
    for line in reports:
        print(line)
    if failures:
        raise CheckFailed("\n".join(failures))
    return None


CHECKS = (
    ("GROQ_API_KEY", check_groq),
    ("GROQ_API_KEY", report_voice),
    ("GEMINI_API_KEY", check_gemini),
)


def main(env=os.environ):
    failures = []
    missing = set()
    for name, check in CHECKS:
        key = env.get(name, "").strip()
        if not key:
            if name not in missing:
                missing.add(name)
                failures.append(f"The {name} repository secret is missing")
            continue
        try:
            line = check(key)
            if line:
                print(line)
        except CheckFailed as error:
            failures.extend(str(error).split("\n"))
    setup = [failure for failure in failures if TERMS_REQUIRED in failure]
    errors = [failure for failure in failures if TERMS_REQUIRED not in failure]
    for line in setup:
        print(f"::warning::{line}")
    for failure in errors:
        print(f"::error::{failure}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
