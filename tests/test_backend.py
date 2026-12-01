"""Checks the single Flask backend that replaced app.py and backend.py."""

import io
from types import SimpleNamespace

from conftest import MATCH_URL, PROJECT, FakeReader


def stub_workflows(monkeypatch, backend, statuses):
    calls = []

    async def fake_trigger(url, payload):
        calls.append((url, payload))
        return {"status": statuses[url], "data": {"ok": statuses[url] == 200}}

    monkeypatch.setattr(backend, "trigger_workflow", fake_trigger)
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
    """Stands in for the MongoDB collection and keeps every upsert it is sent."""

    def __init__(self):
        self.operations = []

    def bulk_write(self, operations, ordered=True):
        self.operations.extend(operations)
        return SimpleNamespace(upserted_count=len(operations), modified_count=0)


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
    return asked, collection


def test_trigger_saves_board_jobs_then_scores_them(monkeypatch, backend):
    calls = stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    asked, collection = stub_boards(monkeypatch, backend, BOARD_JOBS)
    response = post_trigger(backend)

    assert response.status_code == 200
    body = response.get_json()
    assert body["message"] == "Both workflows succeeded"
    search = body["results"][0]
    assert search["data"]["source"] == "job_boards"
    assert search["data"]["found"] == search["data"]["saved"] == 2
    assert asked == ["https://api.ashbyhq.com/posting-api/job-board/linear?includeCompensation=false"]
    # Only the resume match still goes to an Activepieces webhook.
    assert [url for url, _ in calls] == [MATCH_URL]
    assert "analytics" in calls[0][1]["resume_text"]
    saved = [op._filter for op in collection.operations]
    assert saved == [{"jobId": "ashby-linear-1"}, {"jobId": "ashby-linear-2"}]
    update = collection.operations[0]._doc["$set"]
    assert update["jobTitle"] == "Data Analyst" and update["companyName"] == "Linear"
    assert update["lastUpdatedTime"].endswith("Z")
    assert collection.operations[0]._upsert is True


def test_trigger_no_longer_needs_the_job_search_webhook(monkeypatch, backend):
    stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    stub_boards(monkeypatch, backend, BOARD_JOBS)
    import dataclasses

    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_search_webhook=""))
    assert post_trigger(backend).status_code == 200


def test_unreachable_boards_skip_the_match_and_report_an_error(monkeypatch, backend):
    calls = stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    _, collection = stub_boards(monkeypatch, backend, OSError("down"))
    response = post_trigger(backend)

    assert response.status_code == 502
    body = response.get_json()
    assert body["message"] == "Job search workflow failed"
    assert body["results"][0]["data"]["boards"][0]["ok"] is False
    assert calls == [] and collection.operations == []


def test_failed_resume_match_reports_an_error(monkeypatch, backend):
    stub_workflows(monkeypatch, backend, {MATCH_URL: 404})
    stub_boards(monkeypatch, backend, BOARD_JOBS)
    response = post_trigger(backend)

    assert response.status_code == 502
    body = response.get_json()
    assert body["message"] == "Resume match workflow failed"
    assert [r["status"] for r in body["results"]] == [200, 404]


def test_save_board_jobs_with_no_jobs_touches_nothing(monkeypatch, backend):
    monkeypatch.setattr(backend, "jobs_collection", lambda: (_ for _ in ()).throw(AssertionError("opened")))
    assert backend.save_board_jobs([]) == 0


def test_trigger_explains_a_bad_board_setting(monkeypatch, backend):
    import dataclasses

    stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_boards="workday:x"))
    response = post_trigger(backend)
    assert response.status_code == 503
    assert "CAREERPILOT_JOB_BOARDS" in response.get_json()["error"]


def test_trigger_needs_a_resume(monkeypatch, backend):
    stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    response = backend.app.test_client().post(
        "/trigger", data={"keyword": "data analyst"}, content_type="multipart/form-data"
    )
    assert response.status_code == 400


def test_unreadable_resume_is_rejected(monkeypatch, backend):
    calls = stub_workflows(monkeypatch, backend, {MATCH_URL: 200})
    monkeypatch.setattr(backend, "PdfReader", lambda f: FakeReader(f, text="   "))
    response = post_trigger(backend)

    assert response.status_code == 400
    assert calls == []
