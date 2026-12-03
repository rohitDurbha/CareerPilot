"""Checks for Project/resume_scoring.py, which scores resumes on the Groq free tier."""

import json

import pytest

import mock_workflows
import resume_scoring as rs

LONG_RESUME = "Python SQL dashboards " * 2_000
LONG_JOB = "Build pipelines and reports " * 500


def jobs(count, description=LONG_JOB):
    return [
        {"jobId": f"job-{n}", "jobTitle": "Senior Data Analyst " * 20, "jobDescription": description}
        for n in range(count)
    ]


def answer_for(messages, **overrides):
    ids = [json.loads(line)["jobId"] for line in messages[1]["content"].splitlines() if line.startswith("{")]
    entry = {"skills": 90, "experience": 80, "education": 70, "matchedSkills": ["SQL"],
             "missingSkills": [], "summary": "Good fit."}
    entry.update(overrides)
    return json.dumps({"scores": [dict(entry, jobId=job_id) for job_id in ids]})


class Sender:
    def __init__(self, error=None, tokens=1_000):
        self.calls = []
        self.error = error
        self.tokens = tokens

    def __call__(self, api_key, messages):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return answer_for(messages), {"prompt_tokens": 800, "completion_tokens": 200, "total_tokens": self.tokens}


def quiet(_line):
    pass


def test_weights_add_up_and_the_overall_score_follows_them():
    assert sum(rs.WEIGHTS.values()) == 100
    assert rs.overall_score({"skills": 100, "experience": 0, "education": 0}) == 50
    assert rs.overall_score({"skills": 80, "experience": 70, "education": 60}) == 74


def test_sample_scores_match_their_breakdown():
    for score in mock_workflows.load_sample("resume_match.json")["scores"]:
        assert rs.overall_score(score["scoreBreakdown"]) == score["resumeScore"]
        assert score["scoreSummary"]


def test_a_worst_case_search_fits_the_free_tier_minute_and_day():
    batch = jobs(rs.JOBS_PER_REQUEST)
    estimate = rs.estimate_tokens(rs.build_messages(LONG_RESUME, batch))
    requests_per_search = -(-rs.JOBS_PER_SEARCH // rs.JOBS_PER_REQUEST)
    # Every request of one search fits in one minute's share, so a search
    # never has to wait.
    assert estimate * requests_per_search <= rs.minute_token_cap()
    assert requests_per_search <= rs.PUBLISHED_LIMITS["rpm"]
    # Scoring and the interviews (50%) together leave headroom in the day.
    assert rs.DAILY_SHARE + 0.5 <= 0.8
    assert rs.daily_caps()["tokens"] // (estimate * requests_per_search) >= 5


def test_long_text_is_trimmed_on_a_word_boundary():
    messages = rs.build_messages(LONG_RESUME, jobs(1))
    user = messages[1]["content"]
    resume = user.split("\nJobs:")[0].removeprefix("Resume:\n")
    assert len(resume) <= rs.RESUME_CHAR_LIMIT and not resume.endswith(" ")
    job = json.loads(user.splitlines()[-1])
    assert len(job["description"]) <= rs.JOB_CHAR_LIMIT
    assert len(job["title"]) <= 120


def test_parse_scores_drops_unknown_repeated_and_incomplete_entries():
    content = json.dumps({"scores": [
        {"jobId": "a", "skills": 150, "experience": "70", "education": -5,
         "matchedSkills": ["x" * 80] + [f"s{n}" for n in range(10)], "missingSkills": "dbt",
         "summary": "y" * 500},
        {"jobId": "a", "skills": 1, "experience": 1, "education": 1},
        {"jobId": "made-up", "skills": 50, "experience": 50, "education": 50},
        {"jobId": "b", "skills": 50, "experience": None, "education": 50},
        "not an object",
    ]})
    scores = rs.parse_scores(content, ["a", "b"])
    assert [s["jobId"] for s in scores] == ["a"]
    score = scores[0]
    assert score["scoreBreakdown"] == {"skills": 100, "experience": 70, "education": 0}
    assert score["resumeScore"] == 75
    assert len(score["matchedSkills"]) == rs.MAX_SKILLS
    assert len(score["matchedSkills"][0]) <= rs.SKILL_CHAR_LIMIT
    assert score["missingSkills"] == []
    assert len(score["scoreSummary"]) <= rs.SUMMARY_CHAR_LIMIT
    assert score["scoredBy"] == "groq:openai/gpt-oss-20b"


@pytest.mark.parametrize("content", ["not json", "[]", json.dumps({"scores": "none"})])
def test_parse_scores_rejects_answers_without_a_scores_list(content):
    with pytest.raises(rs.ScoringError):
        rs.parse_scores(content, ["a"])


def test_score_jobs_batches_requests_and_counts_usage():
    sender = Sender()
    ledger = rs.MemoryLedger()
    lines = []
    result = rs.score_jobs("resume", jobs(8, "short"), "key", ledger=ledger, send=sender,
                           day="2026-12-03", log=lines.append)

    assert [len(call[1]["content"].splitlines()) - 3 for call in sender.calls] == [3, 3]
    assert len(result["scores"]) == rs.JOBS_PER_SEARCH == 6
    assert result["requests"] == 2 and result["tokens"] == 2_000
    assert result["stopped"] is None and result["unscored"] == 0
    assert ledger.used("2026-12-03") == {"requests": 2, "tokens": 2_000}
    # Each request logs the tokens it used so overuse shows in the logs.
    assert all("tokens prompt=800 completion=200 total=1000" in line for line in lines)


def test_score_jobs_stops_at_the_daily_share_without_calling_groq():
    sender = Sender()
    ledger = rs.MemoryLedger()
    caps = rs.daily_caps()
    ledger.add("d", 0, caps["tokens"] - 10)
    result = rs.score_jobs("resume", jobs(4, "short"), "key", ledger=ledger, send=sender, day="d", log=quiet)
    assert sender.calls == []
    assert result["stopped"] == "daily_share" and result["unscored"] == 4

    ledger = rs.MemoryLedger()
    ledger.add("d", caps["requests"], 0)
    result = rs.score_jobs("resume", jobs(1, "short"), "key", ledger=ledger, send=sender, day="d", log=quiet)
    assert sender.calls == [] and result["stopped"] == "daily_share"


def test_score_jobs_waits_for_the_minute_window_instead_of_overspending():
    now = [0.0]
    window = rs.MinuteWindow(cap=4_000, clock=lambda: now[0])
    window.add(3_500)
    sender = Sender()
    result = rs.score_jobs("resume", jobs(3, "short"), "key", window=window, send=sender, log=quiet)
    assert sender.calls == [] and result["stopped"] == "minute_limit"

    now[0] = 61.0
    result = rs.score_jobs("resume", jobs(3, "short"), "key", window=window, send=sender, log=quiet)
    assert len(sender.calls) == 1 and result["stopped"] is None


def test_a_429_stops_scoring_and_is_not_retried():
    sender = Sender(error=rs.ScoringError("Groq answered 429: slow down", status=429))
    ledger = rs.MemoryLedger()
    result = rs.score_jobs("resume", jobs(6, "short"), "key", ledger=ledger, send=sender, day="d", log=quiet)
    assert len(sender.calls) == 1
    assert result["stopped"] == "rate_limited" and result["unscored"] == 6
    assert ledger.used("d") == {"requests": 0, "tokens": 0}


def test_jobs_without_an_id_are_skipped():
    sender = Sender()
    result = rs.score_jobs("resume", [{"jobTitle": "x"}], "key", send=sender, log=quiet)
    assert sender.calls == [] and result["scores"] == []


def test_call_groq_sends_a_capped_low_effort_json_request(monkeypatch):
    sent = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 5}}).encode()

    def fake_urlopen(request, timeout):
        sent["body"] = json.loads(request.data)
        sent["headers"] = dict(request.header_items())
        return Response()

    monkeypatch.setattr(rs.urllib.request, "urlopen", fake_urlopen)
    content, usage = rs.call_groq("key", [{"role": "user", "content": "hi"}])
    assert content == "{}" and usage == {"total_tokens": 5}
    body = sent["body"]
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "low"
    assert body["max_completion_tokens"] == rs.MAX_COMPLETION_TOKENS
    assert sent["headers"]["User-agent"] == rs.USER_AGENT
    assert sent["headers"]["Authorization"] == "Bearer key"


def test_mongo_ledger_counts_with_one_document_a_day():
    class Collection:
        def __init__(self):
            self.docs = {}

        def find_one(self, query):
            return self.docs.get(query["_id"])

        def update_one(self, query, update, upsert):
            assert upsert is True
            doc = self.docs.setdefault(query["_id"], {})
            for key, amount in update["$inc"].items():
                doc[key] = doc.get(key, 0) + amount

    ledger = rs.MongoLedger(Collection())
    assert ledger.used("d") == {"requests": 0, "tokens": 0}
    ledger.add("d", 1, 900)
    ledger.add("d", 1, 100)
    assert ledger.used("d") == {"requests": 2, "tokens": 1_000}
