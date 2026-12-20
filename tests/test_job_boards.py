"""Checks the public Greenhouse, Lever and Ashby job board search.

Every test answers the board calls from saved payloads in tests/fixtures, so
none of them reaches the network.
"""

import dataclasses
import json
import threading
import time
import urllib.error
from pathlib import Path

import pytest

import job_boards

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "job_boards"
GREENHOUSE = job_boards.Board("greenhouse", "examplecorp", "Example Corp")
LEVER = job_boards.Board("lever", "examplelever", "Example Lever")
ASHBY = job_boards.Board("ashby", "exampleashby", "Example Ashby")


def payload(kind):
    return json.loads((FIXTURES / f"{kind}.json").read_text(encoding="utf-8"))


def fake_fetch(answers):
    """Answer each board URL from ``answers``, raising any exception given."""

    calls = []

    def fetch(url):
        calls.append(url)
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    fetch.calls = calls
    return fetch


def all_boards_fetch():
    return fake_fetch(
        {
            GREENHOUSE.url: payload("greenhouse"),
            LEVER.url: payload("lever"),
            ASHBY.url: payload("ashby"),
        }
    )


def test_parse_boards_reads_kinds_slugs_and_names():
    boards = job_boards.parse_boards(" greenhouse:stripe=Stripe, LEVER:palantir ,, ashby:linear-app ")
    assert [(b.kind, b.slug, b.name) for b in boards] == [
        ("greenhouse", "stripe", "Stripe"),
        ("lever", "palantir", "Palantir"),
        ("ashby", "linear-app", "Linear App"),
    ]


def test_parse_boards_drops_repeats():
    assert len(job_boards.parse_boards("ashby:linear, ashby:Linear=Again")) == 1


@pytest.mark.parametrize("text", ["stripe", "workday:acme", "lever:", "ashby:../secret", "lever:a/b"])
def test_parse_boards_refuses_bad_names(text):
    with pytest.raises(job_boards.BoardConfigError):
        job_boards.parse_boards(text)


def test_default_boards_are_valid():
    boards = job_boards.parse_boards(job_boards.DEFAULT_JOB_BOARDS)
    assert {board.kind for board in boards} == {"greenhouse", "lever", "ashby"}


def test_board_urls_use_the_public_apis():
    assert GREENHOUSE.url == "https://boards-api.greenhouse.io/v1/boards/examplecorp/jobs?content=true"
    assert LEVER.url == "https://api.lever.co/v0/postings/examplelever?mode=json"
    assert ASHBY.url.startswith("https://api.ashbyhq.com/posting-api/job-board/exampleashby?")


def test_greenhouse_jobs_are_unescaped_and_in_utc():
    first, second = job_boards.normalise_greenhouse(GREENHOUSE, payload("greenhouse"))
    assert first == {
        "jobId": "greenhouse-examplecorp-7001",
        "jobTitle": "Senior Data Analyst",
        "companyName": "Example Corp",
        "location": "San Francisco, CA",
        "jobDescription": "Own the revenue dashboards.\nSQL & Python",
        "companyUrl": "https://boards.greenhouse.io/examplecorp/jobs/7001",
        "publishedAt": "2026-11-18T14:00:00Z",
        "remote": False,
        "source": "greenhouse",
    }
    # Without first_published the update time is used.
    assert second["publishedAt"] == "2026-11-21T12:00:00Z"
    assert second["remote"] is True


def test_lever_jobs_join_their_sections():
    first, second = job_boards.normalise_lever(LEVER, payload("lever"))
    assert first["jobTitle"] == "Data Engineer"
    assert first["location"] == "New York, NY"
    assert first["jobDescription"] == (
        "Build pipelines.\nWhat you will do\nRun Airflow\nModel data in dbt\nWe sponsor visas."
    )
    assert first["publishedAt"] == "2025-11-24T16:00:00Z"
    assert first["companyUrl"].startswith("https://jobs.lever.co/examplelever/")
    assert first["remote"] is False
    assert second["remote"] is True


def test_ashby_skips_unlisted_jobs():
    jobs = job_boards.normalise_ashby(ASHBY, payload("ashby"))
    assert [job["jobTitle"] for job in jobs] == ["Analytics Engineer"]
    assert jobs[0]["publishedAt"] == "2026-11-25T18:30:00Z"
    assert jobs[0]["remote"] is True
    assert jobs[0]["jobDescription"] == "Own the warehouse."


def test_unexpected_payloads_give_no_jobs():
    assert job_boards.normalise_greenhouse(GREENHOUSE, {"error": "nope"}) == []
    assert job_boards.normalise_lever(LEVER, {"ok": False}) == []
    assert job_boards.normalise_ashby(ASHBY, None) == []


def test_long_descriptions_are_cut():
    text = job_boards._trim("word " * 2000)
    assert len(text) == job_boards.MAX_DESCRIPTION_CHARS and text.endswith("...")


def test_bad_dates_become_empty():
    assert job_boards._iso_utc("not a date") == ""
    assert job_boards._iso_utc(None) == ""


@pytest.mark.parametrize(
    "keyword, location, expected",
    [
        ("data", "", True),
        ("DATA analyst", "", True),
        ("data scientist", "", False),
        ("", "san francisco", True),
        ("", "remote", False),
        ("analyst", "new york", False),
    ],
)
def test_matches_title_words_and_location(keyword, location, expected):
    job = {"jobTitle": "Senior Data Analyst", "location": "San Francisco, CA", "remote": False}
    assert job_boards.matches(job, keyword, location) is expected


def test_remote_matches_jobs_marked_remote():
    job = {"jobTitle": "Designer", "location": "Anywhere", "remote": True}
    assert job_boards.matches(job, "", "Remote")


def test_search_combines_boards_newest_first():
    fetch = all_boards_fetch()
    result = job_boards.search([GREENHOUSE, LEVER, ASHBY], "data", fetch=fetch)
    assert [job["jobTitle"] for job in result["jobs"]] == ["Senior Data Analyst", "Data Engineer"]
    assert result["count"] == result["total"] == 2
    assert {entry["board"]: entry["matches"] for entry in result["boards"]} == {
        "greenhouse:examplecorp": 1,
        "lever:examplelever": 1,
        "ashby:exampleashby": 0,
    }
    assert sorted(fetch.calls) == sorted([GREENHOUSE.url, LEVER.url, ASHBY.url])


def test_search_limit_keeps_the_total():
    result = job_boards.search([GREENHOUSE, LEVER, ASHBY], limit=2, fetch=all_boards_fetch())
    assert result["count"] == 2 and result["total"] == 5
    assert result["jobs"][0]["jobTitle"] == "Analytics Engineer"


def test_one_failing_board_does_not_stop_the_search():
    fetch = fake_fetch(
        {
            GREENHOUSE.url: urllib.error.HTTPError(GREENHOUSE.url, 404, "Not Found", {}, None),
            LEVER.url: TimeoutError("slow"),
            ASHBY.url: payload("ashby"),
        }
    )
    result = job_boards.search([GREENHOUSE, LEVER, ASHBY], fetch=fetch)
    assert result["count"] == 1
    assert without_seconds(result["boards"][0]) == {
        "board": "greenhouse:examplecorp", "ok": False, "error": "HTTP 404"
    }
    assert without_seconds(result["boards"][1]) == {
        "board": "lever:examplelever", "ok": False, "error": "TimeoutError"
    }
    assert result["boards"][2]["ok"] is True


def without_seconds(entry):
    return {key: value for key, value in entry.items() if key != "seconds"}


def test_search_reports_how_long_each_board_took():
    result = job_boards.search([GREENHOUSE, LEVER, ASHBY], fetch=all_boards_fetch())
    for entry in result["boards"]:
        assert isinstance(entry["seconds"], float) and 0 <= entry["seconds"] < 5


def test_a_board_that_stays_slow_is_left_out_at_the_deadline():
    """A slow download must not hold the search past the function's time limit.

    The fetch timeout only limits each socket read, so a board that keeps
    sending slowly could run past Vercel's 60 seconds without the deadline.
    """
    release = threading.Event()
    fast = all_boards_fetch()

    def fetch(url):
        if url == LEVER.url:
            release.wait(5)
            raise TimeoutError("never finished")
        return fast(url)

    started = time.monotonic()
    try:
        result = job_boards.search([GREENHOUSE, LEVER, ASHBY], fetch=fetch, deadline=0.3)
    finally:
        release.set()
    assert time.monotonic() - started < 2
    lever = [entry for entry in result["boards"] if entry["board"] == "lever:examplelever"][0]
    assert lever["ok"] is False and lever["error"] == "timed out"
    assert lever["seconds"] == 0.3
    assert [entry["board"] for entry in result["boards"]] == [
        "greenhouse:examplecorp", "lever:examplelever", "ashby:exampleashby"
    ]
    assert result["total"] == 3  # the two Lever jobs are left out


def test_the_board_deadline_leaves_room_inside_the_function_limit():
    # /match_openings and the fallback /job_boards each search once, and the
    # browser check gives a search 75 seconds, inside the function's 60.
    assert job_boards.SEARCH_DEADLINE_SECONDS <= 25
    assert job_boards.TIMEOUT_SECONDS <= job_boards.SEARCH_DEADLINE_SECONDS


def test_search_with_no_boards_is_empty():
    assert job_boards.search([], fetch=fake_fetch({})) == {
        "count": 0, "total": 0, "jobs": [], "boards": []
    }


# --- The /job_boards route ---


def use_boards(monkeypatch, backend, text, fetch):
    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_boards=text))
    monkeypatch.setattr(job_boards, "fetch_json", fetch)


BOARDS_TEXT = "greenhouse:examplecorp=Example Corp,lever:examplelever,ashby:exampleashby"


@pytest.mark.parametrize("fixture", ["backend", "mock_backend"])
def test_route_searches_in_both_modes(request, monkeypatch, fixture):
    backend = request.getfixturevalue(fixture)
    use_boards(monkeypatch, backend, BOARDS_TEXT, all_boards_fetch())
    response = backend.app.test_client().get("/job_boards?keyword=data&location=&limit=5")
    assert response.status_code == 200
    body = response.get_json()
    assert body["count"] == 2
    assert body["received"] == {"keyword": "data", "location": ""}
    assert "s-maxage=900" in response.headers["Cache-Control"]


def test_route_reports_when_every_board_fails(monkeypatch, backend):
    failing = fake_fetch({job_boards.parse_boards("ashby:exampleashby")[0].url: OSError("down")})
    use_boards(monkeypatch, backend, "ashby:exampleashby", failing)
    response = backend.app.test_client().get("/job_boards")
    assert response.status_code == 502
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("limit", ["0", "-1", "abc", "101"])
def test_route_refuses_bad_limits(backend, limit):
    assert backend.app.test_client().get(f"/job_boards?limit={limit}").status_code == 400


@pytest.mark.parametrize("text", ["workday:acme", " , "])
def test_route_explains_a_bad_board_setting(monkeypatch, backend, text):
    use_boards(monkeypatch, backend, text, fake_fetch({}))
    response = backend.app.test_client().get("/job_boards")
    assert response.status_code == 503
    assert "CAREERPILOT_JOB_BOARDS" in response.get_json()["error"]


def test_board_setting_comes_from_the_environment(monkeypatch, tmp_path):
    import config

    monkeypatch.setenv("CAREERPILOT_JOB_BOARDS", "ashby:linear")
    assert config.load_settings(env_file=tmp_path / "none.env").job_boards == "ashby:linear"
    monkeypatch.delenv("CAREERPILOT_JOB_BOARDS")
    assert config.load_settings(env_file=tmp_path / "none.env").job_boards == job_boards.DEFAULT_JOB_BOARDS


# --- The /match_openings route ---


def post_match(backend, data=None, with_resume=True):
    import io

    form = {"keyword": "", "location": "", **(data or {})}
    if with_resume:
        form["resume"] = (io.BytesIO(b"%PDF-1.4 resume"), "resume.pdf")
    return backend.app.test_client().post(
        "/match_openings", data=form, content_type="multipart/form-data"
    )


@pytest.mark.parametrize("fixture", ["backend", "mock_backend"])
def test_match_ranks_openings_by_the_resumes_skills_in_both_modes(request, monkeypatch, fixture):
    backend = request.getfixturevalue(fixture)
    use_boards(monkeypatch, backend, BOARDS_TEXT, all_boards_fetch())
    response = post_match(backend)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.get_json()
    assert body["count"] == len(body["jobs"]) > 0
    # The stand-in resume says "Python, SQL and five years of analytics".
    assert body["resumeSkills"] == ["Python", "SQL"]
    for job in body["jobs"]:
        assert {"jobId", "jobTitle", "skillMatch", "matchedSkills", "missingSkills"} <= set(job)
    scores = [job["skillMatch"] for job in body["jobs"] if job["skillMatch"] is not None]
    assert scores == sorted(scores, reverse=True)
    assert all(job["skillMatch"] is None for job in body["jobs"][len(scores):])


def test_match_needs_a_resume(monkeypatch, backend):
    use_boards(monkeypatch, backend, BOARDS_TEXT, all_boards_fetch())
    response = post_match(backend, with_resume=False)
    assert response.status_code == 400
    assert response.get_json()["error"] == "Resume file missing"


def test_match_refuses_a_file_that_is_not_a_pdf(monkeypatch, backend):
    def unreadable(_file):
        raise ValueError("EOF marker not found")

    monkeypatch.setattr(backend, "PdfReader", unreadable)
    use_boards(monkeypatch, backend, BOARDS_TEXT, all_boards_fetch())
    response = post_match(backend)
    assert response.status_code == 400
    assert response.get_json()["error"].startswith("Upload your resume as a PDF")


@pytest.mark.parametrize("limit", ["0", "abc", "21"])
def test_match_refuses_bad_limits(backend, limit):
    assert post_match(backend, {"limit": limit}).status_code == 400


def test_match_reports_when_every_board_fails(monkeypatch, backend):
    failing = fake_fetch({job_boards.parse_boards("ashby:exampleashby")[0].url: OSError("down")})
    use_boards(monkeypatch, backend, "ashby:exampleashby", failing)
    assert post_match(backend).status_code == 502


def test_match_ranks_the_whole_pool_before_cutting_to_the_limit(monkeypatch, backend):
    """A strong match that is not among the newest openings still comes back.

    The boards return hundreds of openings for a common role, so ranking only
    the newest few used to hide every better match behind them.
    """
    newest = [
        {"jobId": f"new-{n}", "jobTitle": "Sales Lead", "companyName": "Acme",
         "jobDescription": "Lead our sales team.", "publishedAt": f"2026-12-{20 - n:02d}"}
        for n in range(15)
    ]
    older = {"jobId": "old", "jobTitle": "Data Analyst", "companyName": "Acme",
             "jobDescription": "Python and SQL every day.", "publishedAt": "2026-11-01"}
    pool = newest + [older]
    asked = {}

    def search(boards, keyword="", location="", limit=20, fetch=None):
        asked["limit"] = limit
        return {"count": len(pool[:limit]), "total": len(pool), "jobs": pool[:limit],
                "boards": [{"board": "test", "ok": True, "jobs": len(pool), "matches": len(pool)}]}

    monkeypatch.setattr(backend.job_boards, "search", search)
    body = post_match(backend, {"limit": "3"}).get_json()
    assert asked["limit"] == job_boards.MAX_LIMIT
    assert body["count"] == len(body["jobs"]) == 3
    assert body["jobs"][0]["jobId"] == "old"
    assert body["jobs"][0]["skillMatch"] == 100
    assert body["ranked"] == len(pool)
