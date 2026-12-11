"""Covers how the backend starts hosted interviews through LiveKit agent dispatch."""

import base64
import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest

from conftest import _fresh_backend

ROOT = Path(__file__).resolve().parent.parent
for folder in (ROOT / "Project", ROOT / "interview_agent"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import livekit_dispatch  # noqa: E402

CONFIG = livekit_dispatch.LiveKitConfig("wss://careerpilot.livekit.cloud", "APIkey123", "s3cret-value")
ROOM = "interview-ab12cd34ef"


def _decode(part):
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


class FakeLiveKit:
    """Records each Twirp call and answers from a table of (status, body)."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, url, body, headers):
        method = url.rsplit("/", 1)[-1]
        self.calls.append({"url": url, "method": method, "body": body, "headers": headers})
        return self.answers.get(method, (200, {"id": "AD_dispatch1"} if method == "CreateDispatch" else {}))


def test_the_api_address_comes_from_the_websocket_url():
    assert CONFIG.api_base == "https://careerpilot.livekit.cloud"
    assert livekit_dispatch.LiveKitConfig("https://x.livekit.cloud/", "k", "s").api_base == "https://x.livekit.cloud"
    assert livekit_dispatch.LiveKitConfig("ws://localhost:7880", "k", "s").api_base == "http://localhost:7880"
    assert livekit_dispatch.LiveKitConfig("x.livekit.cloud", "k", "s").api_base == "https://x.livekit.cloud"


def test_the_token_is_signed_for_one_room_and_expires():
    token = livekit_dispatch.access_token(CONFIG, ROOM, now=1_000_000)
    header, claims, signature = token.split(".")
    assert _decode(header) == {"alg": "HS256", "typ": "JWT"}
    body = _decode(claims)
    assert body["iss"] == "APIkey123"
    assert body["nbf"] == 1_000_000
    assert body["exp"] == 1_000_000 + livekit_dispatch.TOKEN_TTL_SECONDS
    assert body["video"] == {"room": ROOM, "roomAdmin": True, "roomCreate": True}
    expected = hmac.new(b"s3cret-value", f"{header}.{claims}".encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)) == expected
    assert "s3cret-value" not in token


def test_start_makes_the_room_then_sends_the_named_interviewer():
    fake = FakeLiveKit()
    dispatch_id = livekit_dispatch.start_interview(CONFIG, ROOM, "Data Analyst", "Build SQL dashboards.", post=fake)

    assert dispatch_id == "AD_dispatch1"
    assert [c["method"] for c in fake.calls] == ["CreateRoom", "CreateDispatch"]
    create_room, dispatch = fake.calls
    assert create_room["url"] == "https://careerpilot.livekit.cloud/twirp/livekit.RoomService/CreateRoom"
    assert create_room["body"]["name"] == ROOM
    assert create_room["body"]["max_participants"] == 2
    assert dispatch["url"] == "https://careerpilot.livekit.cloud/twirp/livekit.AgentDispatchService/CreateDispatch"
    assert dispatch["body"]["agent_name"] == "careerpilot-interviewer"
    assert dispatch["body"]["room"] == ROOM
    assert json.loads(dispatch["body"]["metadata"]) == {
        "job_title": "Data Analyst",
        "job_description": "Build SQL dashboards.",
    }
    for call in fake.calls:
        assert call["headers"]["Authorization"].startswith("Bearer ")
        assert call["headers"]["Content-Type"] == "application/json"


def test_a_refused_dispatch_raises_with_livekits_reason():
    fake = FakeLiveKit({"CreateDispatch": (401, {"code": "unauthenticated", "msg": "invalid token"})})
    with pytest.raises(livekit_dispatch.LiveKitError) as caught:
        livekit_dispatch.start_interview(CONFIG, ROOM, post=fake)
    assert caught.value.status == 401
    assert "unauthenticated: invalid token" in str(caught.value)


def test_end_closes_the_room_and_a_missing_room_is_not_an_error():
    fake = FakeLiveKit()
    assert livekit_dispatch.end_interview(CONFIG, ROOM, post=fake) == "room closed"
    assert fake.calls[0]["url"].endswith("/twirp/livekit.RoomService/DeleteRoom")
    assert fake.calls[0]["body"] == {"room": ROOM}

    gone = FakeLiveKit({"DeleteRoom": (404, {"code": "not_found", "msg": "room not found"})})
    assert livekit_dispatch.end_interview(CONFIG, ROOM, post=gone) == "not running"


def test_the_backend_and_the_worker_agree_on_the_agent_name():
    source = (ROOT / "interview_agent" / "interviewer.py").read_text(encoding="utf-8")
    assert f'AGENT_NAME = "{livekit_dispatch.AGENT_NAME}"' in source
    assert "agent_name=AGENT_NAME" in source


# --- The backend routes ---


@pytest.fixture
def livekit_backend(backend, monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", CONFIG.url)
    monkeypatch.setenv("LIVEKIT_API_KEY", CONFIG.api_key)
    monkeypatch.setenv("LIVEKIT_API_SECRET", CONFIG.api_secret)
    monkeypatch.setenv("VERCEL", "1")
    module = _fresh_backend(monkeypatch, keep_livekit=True)
    fake = FakeLiveKit()
    monkeypatch.setattr(module.livekit_dispatch, "_post", fake)
    # start_interview and end_interview captured the default at import, so
    # route their calls through the fake as well.
    for name in ("start_interview", "end_interview"):
        original = getattr(livekit_dispatch, name)
        monkeypatch.setattr(
            module.livekit_dispatch, name, lambda *a, _f=original, **k: _f(*a, post=fake, **k)
        )

    def refuse(*args, **kwargs):
        raise AssertionError("a hosted backend must not start a local interviewer")

    monkeypatch.setattr(module.subprocess, "Popen", refuse)
    module.fake_livekit = fake
    module.fake_starts = FakeStarts()
    monkeypatch.setattr(module, "interview_starts_collection", lambda: module.fake_starts)
    return module


class FakeStarts:
    """The interview_starts collection, one count per day."""

    def __init__(self):
        self.counts = {}

    def find_one_and_update(self, query, update, upsert, return_document):
        assert upsert
        day = query["_id"]
        self.counts[day] = self.counts.get(day, 0) + update["$inc"]["count"]
        return {"_id": day, "count": self.counts[day]}

    def update_one(self, query, update):
        self.counts[query["_id"]] += update["$inc"]["count"]


def test_run_agents_dispatches_the_interviewer_when_livekit_is_set(livekit_backend):
    response = livekit_backend.app.test_client().post(
        "/run_agents",
        json={"job_title": "Data Analyst", "job_description": "SQL " * 500, "room_name": ROOM},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "started"
    assert body["room_name"] == ROOM
    assert body["dispatch_id"] == "AD_dispatch1"
    dispatch = livekit_backend.fake_livekit.calls[-1]
    metadata = json.loads(dispatch["body"]["metadata"])
    assert metadata["job_title"] == "Data Analyst"
    assert len(metadata["job_description"]) <= livekit_backend.JOB_DESCRIPTION_LIMIT
    assert "s3cret-value" not in response.get_data(as_text=True)


def test_run_agents_reports_a_livekit_refusal_as_502(livekit_backend):
    livekit_backend.fake_livekit.answers["CreateRoom"] = (401, {"code": "unauthenticated", "msg": "bad key"})
    response = livekit_backend.app.test_client().post("/run_agents", json={"room_name": ROOM})
    assert response.status_code == 502
    assert response.get_json()["error"] == "The interview room could not be started"


def test_a_failed_dispatch_does_not_use_up_one_of_todays_interviews(livekit_backend):
    livekit_backend.fake_livekit.answers["CreateDispatch"] = (503, {"code": "unavailable", "msg": "busy"})
    livekit_backend.app.test_client().post("/run_agents", json={"room_name": ROOM})
    assert set(livekit_backend.fake_starts.counts.values()) == {0}


def test_dispatch_stops_once_the_days_interviews_are_used(livekit_backend):
    client = livekit_backend.app.test_client()
    limit = livekit_backend.settings.interviews_per_day
    assert limit == 2
    for n in range(limit):
        assert client.post("/run_agents", json={"room_name": f"interview-room{n}"}).status_code == 200
    response = client.post("/run_agents", json={"room_name": "interview-one-more"})
    assert response.status_code == 429
    assert "used up" in response.get_json()["error"]
    # The refused start leaves the count at the limit and makes no LiveKit call.
    assert list(livekit_backend.fake_starts.counts.values()) == [limit]
    assert sum(c["method"] == "CreateDispatch" for c in livekit_backend.fake_livekit.calls) == limit


def test_the_daily_interview_count_follows_the_setting(backend, monkeypatch):
    monkeypatch.setenv("CAREERPILOT_INTERVIEWS_PER_DAY", "5")
    assert _fresh_backend(monkeypatch).settings.interviews_per_day == 5
    monkeypatch.setenv("CAREERPILOT_INTERVIEWS_PER_DAY", "0")
    import config

    with pytest.raises(config.MissingSettingError):
        config.load_settings()


def test_leaving_a_dispatched_interview_closes_its_room(livekit_backend):
    response = livekit_backend.app.test_client().get(f"/cancel_file1?room={ROOM}")
    assert response.status_code == 200
    assert response.get_json()["details"] == {ROOM: "room closed"}
    assert livekit_backend.fake_livekit.calls[-1]["method"] == "DeleteRoom"


def test_a_serverless_live_backend_without_livekit_says_what_is_missing(backend, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("LIVEKIT_URL", CONFIG.url)
    module = _fresh_backend(monkeypatch, keep_livekit=True)

    def refuse(*args, **kwargs):
        raise AssertionError("a serverless backend must not start a local interviewer")

    monkeypatch.setattr(module.subprocess, "Popen", refuse)
    response = module.app.test_client().post("/run_agents", json={"room_name": ROOM})
    assert response.status_code == 503
    details = response.get_json()["details"]
    assert "LIVEKIT_API_KEY" in details and "LIVEKIT_API_SECRET" in details
    assert "LIVEKIT_URL," not in details


def test_mock_mode_on_vercel_still_answers_with_the_stand_in(mock_backend, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    module = _fresh_backend(monkeypatch, keep_livekit=True)
    response = module.app.test_client().post("/run_agents", json={"room_name": ROOM})
    assert response.status_code == 200
    assert response.get_json()["mock"] is True


@pytest.mark.parametrize(
    "env, start, missing",
    [
        ({"CAREERPILOT_MOCK": "1"}, "mock", ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"]),
        ({}, "local_process", ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"]),
        ({"VERCEL": "1"}, "unavailable", ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"]),
        (
            {"VERCEL": "1", "LIVEKIT_URL": "wss://x", "LIVEKIT_API_KEY": "k", "LIVEKIT_API_SECRET": "hidden"},
            "livekit_dispatch",
            [],
        ),
    ],
)
def test_health_says_how_the_interviewer_starts(backend, monkeypatch, env, start, missing):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    module = _fresh_backend(monkeypatch, keep_livekit=True)
    response = module.app.test_client().get("/health")
    body = response.get_json()
    assert body["interviewer"] == {"start": start, "missing": missing}
    assert "hidden" not in response.get_data(as_text=True)


# --- The worker reads the job from the dispatch metadata ---

import job_context  # noqa: E402


def test_dispatch_metadata_names_the_job():
    job = job_context.job_settings({}, livekit_dispatch.interview_metadata("Data Analyst", "Build SQL dashboards."))
    text = job_context.interview_instructions(job)
    assert "for the Data Analyst role" in text
    assert "Job description: Build SQL dashboards." in text


@pytest.mark.parametrize("metadata", ["", None, "not json", "[1, 2]", '{"job_title": 5}'])
def test_missing_or_odd_metadata_falls_back_to_the_environment(metadata):
    env = {"CAREERPILOT_JOB_TITLE": "Engineer", "CAREERPILOT_JOB_DESCRIPTION": "Go services"}
    assert job_context.job_settings(env, metadata) == env
    assert job_context.job_settings({}, metadata) == {
        "CAREERPILOT_JOB_TITLE": "",
        "CAREERPILOT_JOB_DESCRIPTION": "",
    }
