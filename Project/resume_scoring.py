"""Score a resume against job postings with Groq GPT-OSS 20B on the free tier.

The model rates three parts of the fit from 0 to 100, and this module turns
them into the overall ``resumeScore`` with fixed weights, so the breakdown the
dashboard shows always adds up to the number beside it.

    skills      50%  how many of the job's required skills the resume shows
    experience  35%  how close the resume's work is to the job's duties and level
    education   15%  degrees, coursework and certifications the job asks for

Free tier sizing
----------------
Groq publishes base limits for ``openai/gpt-oss-20b`` of 10 requests and 8,000
tokens a minute and 100 requests and 200,000 tokens a day
(https://console.groq.com/docs/rate-limits, December 2026, down from 30 and
1,000 requests). The free tier is never higher, so those are the upper bound,
and the daily key check fails when Groq reports less than that for the key.

* The interviewer already plans around the same model (interview_agent/
  groq_budget.py), so resume scoring takes a fixed 30% of the daily limits and
  the interviews keep 50%. The rest is headroom for the daily key check.
* The resume is cut to 3,500 characters and each job description to 800. Three
  jobs go in one request with output capped at 700 tokens and low reasoning
  effort, which comes to at most about 3,150 tokens a request counted at three
  characters a token. One search scores up to six jobs in two requests, under
  6,400 tokens, which is 80% of the per minute limit.
* The day's share (60,000 tokens and 30 requests) is about nine searches.
  Usage is kept per UTC day in a ledger, which the backend stores in MongoDB so
  every serverless call sees the same count. A search that would pass the
  share, or a 429 answer from Groq, stops scoring and leaves the rest unscored
  rather than retrying.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

MODEL = "openai/gpt-oss-20b"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Groq sits behind Cloudflare, which refuses Python's default User-Agent.
USER_AGENT = "CareerPilot-resume-scoring/1.0"

PUBLISHED_LIMITS = {"rpm": 10, "rpd": 100, "tpm": 8_000, "tpd": 200_000}
# Share of the daily limits that resume scoring may use.
DAILY_SHARE = 0.3
# Share of the per minute limits one burst of requests may use.
MINUTE_SHARE = 0.8

WEIGHTS = {"skills": 50, "experience": 35, "education": 15}

RESUME_CHAR_LIMIT = 3_500
JOB_CHAR_LIMIT = 800
JOBS_PER_REQUEST = 3
JOBS_PER_SEARCH = 6
MAX_COMPLETION_TOKENS = 700
# Counting three characters a token overestimates English, which keeps the
# estimate on the safe side of the real count.
CHARS_PER_TOKEN = 3
MAX_SKILLS = 6
SKILL_CHAR_LIMIT = 40
SUMMARY_CHAR_LIMIT = 200
REQUEST_TIMEOUT = 20

SYSTEM_PROMPT = (
    "You compare one resume with several job postings. For every job return "
    "integer scores from 0 to 100 for skills (required skills the resume shows), "
    "experience (how close past work is to the duties and level) and education "
    "(degrees, coursework or certifications the job asks for, 70 when the job "
    "asks for none). List up to six matched skills and up to six missing skills "
    "in a few words each, and one plain sentence of at most 25 words saying why. "
    'Answer with JSON only, shaped as {"scores": [{"jobId": "...", "skills": 0, '
    '"experience": 0, "education": 0, "matchedSkills": [], "missingSkills": [], '
    '"summary": ""}]}, with one entry per job and the jobId copied exactly.'
)


class ScoringError(RuntimeError):
    """Raised when Groq refuses a request or answers with something unusable."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def daily_caps():
    return {
        "requests": int(PUBLISHED_LIMITS["rpd"] * DAILY_SHARE),
        "tokens": int(PUBLISHED_LIMITS["tpd"] * DAILY_SHARE),
    }


def minute_token_cap():
    return int(PUBLISHED_LIMITS["tpm"] * MINUTE_SHARE)


def trim(text, limit):
    """Collapse whitespace and cut to ``limit`` characters on a word boundary."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    return cut[:space] if space > limit // 2 else cut


def build_messages(resume_text, jobs):
    lines = [f"Resume:\n{trim(resume_text, RESUME_CHAR_LIMIT)}", "Jobs:"]
    for job in jobs:
        lines.append(
            json.dumps(
                {
                    "jobId": str(job.get("jobId", "")),
                    "title": trim(job.get("jobTitle", ""), 120),
                    "description": trim(job.get("jobDescription", ""), JOB_CHAR_LIMIT),
                }
            )
        )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]


def estimate_tokens(messages):
    """Upper estimate of what one request counts against the token limits."""
    chars = sum(len(message["content"]) for message in messages)
    return -(-chars // CHARS_PER_TOKEN) + MAX_COMPLETION_TOKENS


def overall_score(breakdown):
    total = sum(breakdown[part] * weight for part, weight in WEIGHTS.items())
    return int(total / sum(WEIGHTS.values()) + 0.5)


def _clamp(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return int(max(0, min(100, round(number))))


def _skills(value):
    if not isinstance(value, list):
        return []
    skills = []
    for item in value:
        if isinstance(item, str) and item.strip():
            skills.append(trim(item, SKILL_CHAR_LIMIT))
        if len(skills) == MAX_SKILLS:
            break
    return skills


def parse_scores(content, job_ids):
    """Turn the model's JSON answer into score documents for the known jobs.

    Entries for unknown jobs, repeated jobs or with a missing part are dropped,
    so a bad answer can never write a made up score.
    """
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise ScoringError("Groq answered with text that is not JSON") from None
    entries = data.get("scores") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ScoringError("Groq's answer has no scores list")

    wanted = set(job_ids)
    scores = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        job_id = str(entry.get("jobId", ""))
        if job_id not in wanted or job_id in scores:
            continue
        breakdown = {part: _clamp(entry.get(part)) for part in WEIGHTS}
        if None in breakdown.values():
            continue
        scores[job_id] = {
            "jobId": job_id,
            "resumeScore": overall_score(breakdown),
            "scoreBreakdown": breakdown,
            "matchedSkills": _skills(entry.get("matchedSkills")),
            "missingSkills": _skills(entry.get("missingSkills")),
            "scoreSummary": trim(entry.get("summary", ""), SUMMARY_CHAR_LIMIT),
            "scoredBy": f"groq:{MODEL}",
        }
    return [scores[job_id] for job_id in job_ids if job_id in scores]


def today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class MemoryLedger:
    """Daily usage kept in memory, for local runs and tests."""

    def __init__(self):
        self.days = {}

    def used(self, day):
        return dict(self.days.get(day, {"requests": 0, "tokens": 0}))

    def add(self, day, requests, tokens):
        used = self.days.setdefault(day, {"requests": 0, "tokens": 0})
        used["requests"] += requests
        used["tokens"] += tokens


class MongoLedger:
    """Daily usage in a MongoDB collection, one document per UTC day.

    Serverless calls share nothing in memory, so the count has to live in the
    database for the daily share to hold across a day of searches.
    """

    def __init__(self, collection):
        self.collection = collection

    def used(self, day):
        doc = self.collection.find_one({"_id": day}) or {}
        return {"requests": int(doc.get("requests", 0)), "tokens": int(doc.get("tokens", 0))}

    def add(self, day, requests, tokens):
        self.collection.update_one(
            {"_id": day}, {"$inc": {"requests": requests, "tokens": tokens}}, upsert=True
        )


@dataclass
class MinuteWindow:
    """Tokens spent in the last sixty seconds, to stay under the minute limit."""

    cap: int = field(default_factory=minute_token_cap)
    clock: object = time.monotonic
    spent: deque = field(default_factory=deque)

    def room(self):
        now = self.clock()
        while self.spent and now - self.spent[0][0] >= 60:
            self.spent.popleft()
        return self.cap - sum(tokens for _, tokens in self.spent)

    def add(self, tokens):
        self.spent.append((self.clock(), tokens))


def call_groq(api_key, messages, timeout=REQUEST_TIMEOUT):
    """Send one chat request and return (content, usage)."""
    body = json.dumps(
        {
            "model": MODEL,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "low",
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "temperature": 0.2,
        }
    ).encode()
    request = urllib.request.Request(
        GROQ_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            answer = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:300]
        raise ScoringError(f"Groq answered {error.code}: {detail}", status=error.code) from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise ScoringError(f"Groq could not be reached: {error}") from None
    except ValueError:
        raise ScoringError("Groq answered with a body that is not JSON") from None
    try:
        content = answer["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ScoringError("Groq's answer has no message") from None
    return content, answer.get("usage") or {}


def score_jobs(
    resume_text,
    jobs,
    api_key,
    ledger=None,
    window=None,
    send=None,
    day=None,
    log=print,
):
    """Score up to JOBS_PER_SEARCH jobs, stopping at any free tier limit.

    Returns a dict with the score documents, the jobs left unscored, the
    tokens and requests used, and ``stopped`` naming why scoring ended early
    (``daily_share``, ``minute_limit``, ``rate_limited`` or ``error``) or None.
    """
    send = send or call_groq
    ledger = ledger if ledger is not None else MemoryLedger()
    window = window if window is not None else MinuteWindow()
    day = day or today()
    caps = daily_caps()
    jobs = [job for job in jobs if job.get("jobId")][:JOBS_PER_SEARCH]

    result = {"scores": [], "unscored": 0, "requests": 0, "tokens": 0, "stopped": None, "model": MODEL}
    for start in range(0, len(jobs), JOBS_PER_REQUEST):
        batch = jobs[start : start + JOBS_PER_REQUEST]
        messages = build_messages(resume_text, batch)
        estimate = estimate_tokens(messages)
        used = ledger.used(day)
        if used["requests"] + 1 > caps["requests"] or used["tokens"] + estimate > caps["tokens"]:
            result["stopped"] = "daily_share"
        elif estimate > window.room():
            result["stopped"] = "minute_limit"
        if result["stopped"]:
            result["unscored"] = len(jobs) - start
            break

        try:
            content, usage = send(api_key, messages)
        except ScoringError as error:
            result["stopped"] = "rate_limited" if error.status == 429 else "error"
            result["error"] = str(error)
            result["unscored"] = len(jobs) - start
            # A refused request may still count against the minute limit.
            window.add(estimate)
            log(f"Groq {MODEL} stopped scoring: {error}")
            break

        spent = int(usage.get("total_tokens") or estimate)
        ledger.add(day, 1, spent)
        window.add(max(spent, estimate))
        result["requests"] += 1
        result["tokens"] += spent
        try:
            scores = parse_scores(content, [str(job["jobId"]) for job in batch])
        except ScoringError as error:
            scores = []
            result["error"] = str(error)
        result["scores"].extend(scores)
        result["unscored"] += len(batch) - len(scores)
        log(
            f"Groq {MODEL} scored {len(scores)} of {len(batch)} jobs, tokens "
            f"prompt={usage.get('prompt_tokens')} completion={usage.get('completion_tokens')} "
            f"total={spent}, today {used['tokens'] + spent} of {caps['tokens']} tokens"
        )
    return result
