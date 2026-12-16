"""Covers the interview agent routes and the latest jobs route of the Flask backend."""

import pytest
from bson import ObjectId


class FakeProcess:
    _next_pid = 1000

    def __init__(self, args, running=True, fail_terminate=False):
        FakeProcess._next_pid += 1
        self.pid = FakeProcess._next_pid
        self.args = args
        self.running = running
        self.fail_terminate = fail_terminate
        self.terminated = False

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        if self.fail_terminate:
            raise OSError("permission denied")
        self.terminated = True
        self.running = False

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def launched(monkeypatch, backend):
    started = []

    def fake_popen(args, env=None):
        proc = FakeProcess(args)
        proc.env = env
        started.append(proc)
        return proc

    monkeypatch.setattr(backend.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(backend, "agent_procs", {})
    return started


def test_run_agents_starts_the_interviewer_in_the_named_room(backend, launched):
    response = backend.app.test_client().post(
        "/run_agents",
        json={"job_title": "Data Analyst", "job_description": "SQL", "room_name": "interview-ab12cd34ef"},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "started"
    assert body["room_name"] == "interview-ab12cd34ef"
    assert body["received"] == {"job_title": "Data Analyst", "job_description": "SQL"}
    assert body["pids"] == {"agent1": launched[0].pid}
    assert len(launched) == 1
    assert launched[0].args[1] == backend.INTERVIEWER_SCRIPT
    assert launched[0].args[2:] == ["connect", "--room", "interview-ab12cd34ef"]
    assert backend.agent_procs == {"interview-ab12cd34ef": launched[0]}


def test_run_agents_hands_the_job_to_the_interviewer(backend, launched):
    backend.app.test_client().post(
        "/run_agents",
        json={"job_title": "  Data Analyst ", "job_description": "x" * 5000, "room_name": "interview-one"},
    )

    env = launched[0].env
    assert env["CAREERPILOT_JOB_TITLE"] == "Data Analyst"
    assert len(env["CAREERPILOT_JOB_DESCRIPTION"]) == backend.JOB_DESCRIPTION_LIMIT
    # The rest of the environment, such as the Groq key, still reaches the agent.
    assert "PATH" in env


def test_run_agents_names_a_room_when_none_is_given(backend, launched):
    body = backend.app.test_client().post("/run_agents", json={}).get_json()

    room = body["room_name"]
    assert room.startswith("interview-")
    assert backend.ROOM_NAME.fullmatch(room)
    assert launched[0].args[2:] == ["connect", "--room", room]


@pytest.mark.parametrize("room", ["../etc", "Room One", "a" * 80, "x", "-starts-with-dash", 42])
def test_run_agents_refuses_an_unsafe_room_name(backend, launched, room):
    response = backend.app.test_client().post("/run_agents", json={"room_name": room})

    assert response.status_code == 400
    assert "room_name" in response.get_json()["error"]
    assert launched == []


def test_two_interviews_run_side_by_side(backend, launched):
    client = backend.app.test_client()
    client.post("/run_agents", json={"room_name": "interview-one"})
    client.post("/run_agents", json={"room_name": "interview-two"})

    assert [proc.args[-1] for proc in launched] == ["interview-one", "interview-two"]
    assert not any(proc.terminated for proc in launched)
    assert set(backend.agent_procs) == {"interview-one", "interview-two"}


def test_restarting_a_room_stops_its_old_interviewer(backend, launched):
    client = backend.app.test_client()
    client.post("/run_agents", json={"room_name": "interview-one"})
    client.post("/run_agents", json={"room_name": "interview-one"})

    assert launched[0].terminated
    assert not launched[1].terminated
    assert backend.agent_procs == {"interview-one": launched[1]}


def test_run_agents_reports_a_launch_failure(monkeypatch, backend):
    def failing_popen(args, env=None):
        raise FileNotFoundError("python not found")

    monkeypatch.setattr(backend.subprocess, "Popen", failing_popen)
    response = backend.app.test_client().post("/run_agents", json={})

    assert response.status_code == 500
    assert response.get_json() == {"status": "error", "error": "python not found"}


def test_cancel_stops_only_the_room_that_was_left(backend, launched):
    client = backend.app.test_client()
    client.post("/run_agents", json={"room_name": "interview-one"})
    client.post("/run_agents", json={"room_name": "interview-two"})
    response = client.get("/cancel_file1?room=interview-one")

    assert response.status_code == 200
    assert response.get_json()["details"] == {"interview-one": "terminated"}
    assert launched[0].terminated
    assert not launched[1].terminated
    assert backend.agent_procs == {"interview-two": launched[1]}


def test_cancel_without_a_room_stops_every_agent(backend, launched):
    client = backend.app.test_client()
    client.post("/run_agents", json={"room_name": "interview-one"})
    client.post("/run_agents", json={"room_name": "interview-two"})
    response = client.get("/cancel_file1")

    assert response.get_json()["details"] == {
        "interview-one": "terminated",
        "interview-two": "terminated",
    }
    assert all(proc.terminated for proc in launched)
    assert backend.agent_procs == {}


def test_cancel_refuses_an_unsafe_room_name(backend, launched):
    response = backend.app.test_client().get("/cancel_file1?room=../x")
    assert response.status_code == 400


def test_cancel_reports_a_room_without_an_agent(backend, launched):
    response = backend.app.test_client().get("/cancel_file1?room=interview-gone")
    assert response.get_json()["details"] == {"interview-gone": "not running"}


def test_cancel_reports_agents_that_were_not_running(monkeypatch, backend):
    finished = FakeProcess(["done"], running=False)
    monkeypatch.setattr(backend, "agent_procs", {"interview-one": finished})
    response = backend.app.test_client().get("/cancel_file1")

    assert response.get_json()["details"] == {"interview-one": "not running"}
    assert not finished.terminated


def test_cancel_reports_an_agent_that_will_not_stop(monkeypatch, backend):
    stuck = FakeProcess(["stuck"], fail_terminate=True)
    monkeypatch.setattr(backend, "agent_procs", {"interview-one": stuck})
    response = backend.app.test_client().get("/cancel_file1")

    details = response.get_json()["details"]
    assert details["interview-one"] == "error terminating: permission denied"
    assert backend.agent_procs == {}


class FakeCursor:
    def __init__(self, docs):
        self.docs = docs
        self.sort_keys = None
        self.limit_value = None

    def sort(self, keys):
        self.sort_keys = keys
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def __iter__(self):
        return iter(self.docs[: self.limit_value])


class FakeCollection:
    def __init__(self, docs=None, error=None):
        self.cursor = FakeCursor(docs or [])
        self.error = error

    def find(self):
        if self.error:
            raise self.error
        return self.cursor


def test_latest_jobs_returns_newest_first_without_anyones_scores(monkeypatch, backend):
    first_id = ObjectId()
    docs = [
        {"_id": first_id, "title": "Data Analyst", "resumeScore": 91, "matchedSkills": ["SQL"],
         "scoreSummary": "Five years of SQL.", "scoreBreakdown": {"skills": 90}},
        {"_id": ObjectId(), "title": "BI Engineer", "resumeScore": 77},
        {"_id": ObjectId(), "title": "ML Intern", "resumeScore": 60},
    ]
    collection = FakeCollection(docs)
    monkeypatch.setattr(backend, "pymongo_collection", collection)
    response = backend.app.test_client().get("/latest_jobs?limit=2")

    assert response.status_code == 200
    body = response.get_json()
    assert body["count"] == 2
    assert body["jobs"][0] == {"_id": str(first_id), "title": "Data Analyst"}
    assert collection.cursor.sort_keys == [("lastUpdatedTime", -1), ("publishedAt", -1)]
    assert collection.cursor.limit_value == 2


def test_latest_jobs_defaults_to_twenty(monkeypatch, backend):
    collection = FakeCollection([])
    monkeypatch.setattr(backend, "pymongo_collection", collection)
    response = backend.app.test_client().get("/latest_jobs")

    assert response.get_json() == {"count": 0, "jobs": []}
    assert collection.cursor.limit_value == 20


@pytest.mark.parametrize("limit", ["abc", "0", "-5"])
def test_latest_jobs_rejects_a_bad_limit(monkeypatch, backend, limit):
    collection = FakeCollection([])
    monkeypatch.setattr(backend, "pymongo_collection", collection)
    response = backend.app.test_client().get(f"/latest_jobs?limit={limit}")

    assert response.status_code == 400
    assert "limit" in response.get_json()["error"]
    assert collection.cursor.limit_value is None


def test_latest_jobs_reports_a_database_failure(monkeypatch, backend):
    monkeypatch.setattr(
        backend, "pymongo_collection", FakeCollection(error=RuntimeError("timed out"))
    )
    response = backend.app.test_client().get("/latest_jobs")

    assert response.status_code == 500
    assert response.get_json()["details"] == "timed out"
