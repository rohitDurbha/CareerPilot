"""Checks the single Flask backend that replaced app.py and backend.py."""

import io
from types import SimpleNamespace

from conftest import GROQ_KEY, PROJECT, FakeReader


def stub_groq(monkeypatch, status=200, scores=None):
    """Answer every Groq request with ``scores`` (or an error status)."""
    import json

    import resume_scoring

    calls = []

    def fake_call(api_key, messages):
        calls.append((api_key, messages))
        if status != 200:
            raise resume_scoring.ScoringError(f"Groq answered {status}", status=status)
        body = scores
        if body is None:
            ids = [json.loads(line)["jobId"] for line in messages[1]["content"].splitlines() if line.startswith("{")]
            body = [
                {"jobId": job_id, "skills": 80, "experience": 70, "education": 60,
                 "matchedSkills": ["SQL"], "missingSkills": ["dbt"], "summary": "Close fit."}
                for job_id in ids
            ]
        return json.dumps({"scores": body}), {"prompt_tokens": 900, "completion_tokens": 200, "total_tokens": 1100}

    monkeypatch.setattr(resume_scoring, "call_groq", fake_call)
    return calls


def post_trigger(backend):
    data = {
        "keyword": "data analyst",
        "location": "San Jose",
        "resume": (io.BytesIO(b"%PDF-1.4"), "resume.pdf"),
    }
    return backend.app.test_client().post(
        "/trigger", data=data, content_type="multipart/form-data"
    )


def test_only_one_flask_app_remains():
    assert not (PROJECT / "app.py").exists()
    assert (PROJECT / "backend.py").is_file()


def test_backend_does_not_import_supabase():
    source = (PROJECT / "backend.py").read_text(encoding="utf-8")
    assert "supabase" not in source
    assert "motor" not in source


class FakeCollection:
    """Stands in for the MongoDB collections and keeps every write it is sent."""

    def __init__(self):
        self.operations = []
        self.usage = {}

    def bulk_write(self, operations, ordered=True):
        self.operations.extend(operations)
        upserts = sum(1 for op in operations if op._upsert)
        return SimpleNamespace(upserted_count=upserts, modified_count=len(operations) - upserts)

    def find_one(self, query):
        return self.usage.get(query["_id"])

    def update_one(self, query, update, upsert=False):
        doc = self.usage.setdefault(query["_id"], {"requests": 0, "tokens": 0})
        for name, amount in update["$inc"].items():
            doc[name] += amount


BOARD_JOBS = {
    "jobs": [
        {"jobId": "ashby-linear-1", "jobTitle": "Data Analyst", "location": "San Jose, CA",
         "publishedAt": "2026-11-30T10:00:00Z"},
        {"jobId": "ashby-linear-2", "jobTitle": "Senior Data Analyst", "location": "San Jose, CA",
         "publishedAt": "2026-11-29T10:00:00Z"},
    ]
}


def stub_boards(monkeypatch, backend, answer):
    """Point the live search at one Ashby board that gives ``answer``."""
    import dataclasses
    import job_boards

    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_boards="ashby:linear"))
    asked = []

    def fetch(url):
        asked.append(url)
        if isinstance(answer, Exception):
            raise answer
        return {"jobs": [dict(job, id=job["jobId"][-1], title=job["jobTitle"]) for job in answer["jobs"]]}

    monkeypatch.setattr(job_boards, "fetch_json", fetch)
    collection = FakeCollection()
    monkeypatch.setattr(backend, "jobs_collection", lambda: collection)
    monkeypatch.setattr(backend, "usage_collection", lambda: collection)
    monkeypatch.setattr(backend, "scoring_window", __import__("resume_scoring").MinuteWindow())
    return asked, collection


def test_trigger_saves_board_jobs_then_scores_them(monkeypatch, backend):
    calls = stub_groq(monkeypatch)
    asked, collection = stub_boards(monkeypatch, backend, BOARD_JOBS)
    response = post_trigger(backend)

    assert response.status_code == 200
    body = response.get_json()
    assert body["message"] == "Both workflows succeeded"
    search, scoring = body["results"]
    assert search["data"]["source"] == "job_boards"
    assert search["data"]["found"] == search["data"]["saved"] == 2
    assert asked == ["https://api.ashbyhq.com/posting-api/job-board/linear?includeCompensation=false"]
    # Both jobs go to Groq in one request with the resume and the key.
    assert len(calls) == 1 and calls[0][0] == GROQ_KEY
    assert "analytics" in calls[0][1][1]["content"]
    saved = [op._filter for op in collection.operations[:2]]
    assert saved == [{"jobId": "ashby-linear-1"}, {"jobId": "ashby-linear-2"}]
    update = collection.operations[0]._doc["$set"]
    assert update["jobTitle"] == "Data Analyst" and update["companyName"] == "Linear"
    assert update["lastUpdatedTime"].endswith("Z")
    assert collection.operations[0]._upsert is True

    assert scoring["data"]["source"] == "groq"
    assert scoring["data"]["scored"] == 2 and scoring["data"]["unscored"] == 0
    scored = scoring["data"]["scores"][0]
    assert scored["jobId"] == "ashby-linear-1"
    # 80 * 0.5 + 70 * 0.35 + 60 * 0.15 = 73.5, rounded half up.
    assert scored["resumeScore"] == 74
    assert scored["scoreBreakdown"] == {"skills": 80, "experience": 70, "education": 60}
    assert scored["matchedSkills"] == ["SQL"] and scored["missingSkills"] == ["dbt"]
    # The score goes back to this visitor and never onto the shared jobs.
    assert len(collection.operations) == 2
    # The day's Groq usage is counted in MongoDB for every serverless call.
    assert list(collection.usage.values()) == [{"requests": 1, "tokens": 1100}]


def test_live_search_scores_the_best_matches_rather_than_the_newest(monkeypatch, backend):
    """Groq scores only a few jobs, so a good older match must come first."""
    import json

    import resume_scoring

    newest = [
        {"jobId": f"ashby-linear-{n}", "jobTitle": "Data Analyst", "location": "San Jose, CA",
         "publishedAt": f"2026-11-{30 - n:02d}T10:00:00Z", "descriptionPlain": "Salesforce and SEO."}
        for n in range(1, 8)
    ]
    best = {"jobId": "ashby-linear-9", "jobTitle": "Data Analyst", "location": "San Jose, CA",
            "publishedAt": "2026-10-01T10:00:00Z", "descriptionPlain": "Python and SQL every day."}
    calls = stub_groq(monkeypatch)
    _, collection = stub_boards(monkeypatch, backend, {"jobs": newest + [best]})
    assert post_trigger(backend).status_code == 200

    sent = [json.loads(line)["jobId"] for call in calls
            for line in call[1][1]["content"].splitlines() if line.startswith("{")]
    assert sent[0] == "ashby-linear-9"
    assert len(sent) == resume_scoring.JOBS_PER_SEARCH
    # The match belongs to this resume, so it is not saved on the shared job.
    saved = collection.operations[0]._doc["$set"]
    assert saved["jobId"] == "ashby-linear-9" and "skillMatch" not in saved


def test_trigger_no_longer_needs_the_job_search_webhook(monkeypatch, backend):
    stub_groq(monkeypatch)
    stub_boards(monkeypatch, backend, BOARD_JOBS)
    import dataclasses

    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_search_webhook=""))
    assert post_trigger(backend).status_code == 200


def test_unreachable_boards_skip_scoring_and_report_an_error(monkeypatch, backend):
    calls = stub_groq(monkeypatch)
    _, collection = stub_boards(monkeypatch, backend, OSError("down"))
    response = post_trigger(backend)

    assert response.status_code == 502
    body = response.get_json()
    assert body["message"] == "Job search workflow failed"
    assert body["results"][0]["data"]["boards"][0]["ok"] is False
    assert calls == [] and collection.operations == []


def test_groq_rate_limit_reports_an_error_without_retrying(monkeypatch, backend):
    calls = stub_groq(monkeypatch, status=429)
    _, collection = stub_boards(monkeypatch, backend, BOARD_JOBS)
    response = post_trigger(backend)

    assert response.status_code == 502
    body = response.get_json()
    assert body["message"] == "Resume match workflow failed"
    scoring = body["results"][1]["data"]
    assert scoring["stopped"] == "rate_limited" and scoring["unscored"] == 2
    assert len(calls) == 1
    # The jobs are saved, but no score is written.
    assert len(collection.operations) == 2


def test_a_used_up_daily_share_stops_scoring_before_calling_groq(monkeypatch, backend):
    import resume_scoring

    calls = stub_groq(monkeypatch)
    _, collection = stub_boards(monkeypatch, backend, BOARD_JOBS)
    caps = resume_scoring.daily_caps()
    collection.usage[resume_scoring.today()] = {"requests": 1, "tokens": caps["tokens"] - 100}
    response = post_trigger(backend)

    assert response.status_code == 502
    assert response.get_json()["results"][1]["data"]["stopped"] == "daily_share"
    assert calls == []


def test_save_board_jobs_with_no_jobs_touches_nothing(monkeypatch, backend):
    monkeypatch.setattr(backend, "jobs_collection", lambda: (_ for _ in ()).throw(AssertionError("opened")))
    assert backend.save_board_jobs([]) == 0


def test_trigger_explains_a_bad_board_setting(monkeypatch, backend):
    import dataclasses

    stub_groq(monkeypatch)
    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_boards="workday:x"))
    response = post_trigger(backend)
    assert response.status_code == 503
    assert "CAREERPILOT_JOB_BOARDS" in response.get_json()["error"]


def test_trigger_needs_a_resume(monkeypatch, backend):
    stub_groq(monkeypatch)
    response = backend.app.test_client().post(
        "/trigger", data={"keyword": "data analyst"}, content_type="multipart/form-data"
    )
    assert response.status_code == 400


def test_trigger_rejects_a_word_resume_with_a_clear_message(monkeypatch, backend):
    # The real reader, so a .docx upload fails the way it does on the live site.
    from PyPDF2 import PdfReader

    calls = stub_groq(monkeypatch)
    monkeypatch.setattr(backend, "PdfReader", PdfReader)
    docx = io.BytesIO(b"PK\x03\x04 word/document.xml Jane Doe SQL Python")
    response = backend.app.test_client().post(
        "/trigger",
        data={"keyword": "data analyst", "location": "Remote", "resume": (docx, "resume.docx")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["error"].startswith("Upload your resume as a PDF")
    assert calls == []


def test_unreadable_resume_is_rejected(monkeypatch, backend):
    calls = stub_groq(monkeypatch)
    monkeypatch.setattr(backend, "PdfReader", lambda f: FakeReader(f, text="   "))
    response = post_trigger(backend)

    assert response.status_code == 400
    assert calls == []
