"""Checks for the scripts the deploy workflow runs, with the network stubbed out."""

import importlib.util

from conftest import ROOT


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / ".github" / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


production_url = _load("production_url")
live_check = _load("live_check")

SITE = "https://careerpilot-demo.vercel.app"
MEET = "https://careerpilot-meet.vercel.app"


def test_production_url_picks_the_shortest_vercel_alias(capsys):
    deployment = {
        "alias": [
            "careerpilot-demo-git-main-rohit.vercel.app",
            "careerpilot-demo.vercel.app",
            "careers.example.com",
        ]
    }
    seen = []

    def fake_fetch(host, token):
        seen.append((host, token))
        return deployment

    code = production_url.main(
        ["x", "https://careerpilot-demo-abc123.vercel.app/\n"], {"VERCEL_TOKEN": "t"}, fake_fetch
    )
    assert code == 0
    assert seen == [("careerpilot-demo-abc123.vercel.app", "t")]
    assert capsys.readouterr().out.strip() == SITE


def test_production_url_falls_back_to_the_deployment_address(capsys):
    def broken_fetch(host, token):
        raise OSError("network down")

    production_url.main(["x", "https://one-off.vercel.app"], {}, broken_fetch)
    assert capsys.readouterr().out.strip() == "https://one-off.vercel.app"


class Answers(dict):
    """Canned answers by URL that also stand in for live_check.fetch.

    A POST must carry the sample resume form, so a check that forgets to send
    it fails instead of passing on a GET.
    """

    def __call__(self, url, form=None):
        if url.endswith("/api/match_openings") and form is not live_check.MATCH_FORM:
            return 405, "Method Not Allowed"
        return self[url]


MATCH_ANSWER = (
    '{"count": 2, "total": 9, "ranked": 9, "resumeSkills": ["Python", "SQL"], "jobs": ['
    '{"jobTitle": "Backend Engineer", "skillMatch": 67}, {"jobTitle": "Recruiter", "skillMatch": null}]}'
)


def _site_answers(meet_url=MEET):
    redirect = '<script>location.replace("%s/jobs" + location.search);</script>' % meet_url
    return Answers({
        SITE + "/api/match_openings": (200, MATCH_ANSWER),
        SITE + "/": (200, redirect),
        SITE + "/dashboard.html": (200, redirect.replace("/jobs", "/dashboard")),
        SITE + "/api/": (200, "Backend is running"),
        SITE + "/api/latest_jobs": (200, '{"count": 1, "jobs": [{}]}'),
        SITE + "/api/health": (200, '{"mode": "mock", "ready": true, "missing": []}'),
        SITE + "/api/job_boards?keyword=engineer&limit=5": (
            200,
            '{"boards": [{"board": "ashby:linear", "ok": true, "jobs": 9}, '
            '{"board": "lever:x", "ok": false, "error": "HTTP 404"}], "count": 1, "jobs": [{}]}',
        ),
        SITE + live_check.ROLE_IN_SHORT: (200, '{"count": 1, "total": 230, "jobs": [{"jobTitle": "Software Engineer"}]}'),
        SITE + live_check.REMOTE_OPENINGS: (200, '{"count": 1, "jobs": [{"location": "Remote (US)"}]}'),
        MEET + "/": (200, "<h1>Mock interviews</h1>"),
        MEET + "/api/health": (200, '{"ok": true, "livekitConfigured": false}'),
        MEET + "/rooms/test-room": (200, "<html>"),
        MEET + "/jobs": (200, '<input id="keyword" name="keyword"/>'),
        MEET + "/dashboard": (200, "<h1>Your job matches</h1>"),
        MEET + "/practice": (200, "<h1>Interview practice</h1>"),
        MEET + "/avatars/interviewer.glb": (200, "glTF\x02\x00\x00\x00"),
    })


def test_live_check_passes_for_the_site_and_the_room():
    answers = _site_answers()
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == []


def test_live_check_without_a_room_skips_the_room_checks():
    answers = _site_answers()
    asked = []

    def fetch(url, form=None):
        asked.append(url)
        return answers(url, form)

    assert live_check.run(SITE + "/", attempts=1, pause=0, fetch=fetch) == []
    assert not any(url.startswith(MEET) for url in asked)


def test_live_check_fails_when_the_pages_point_at_another_room():
    answers = _site_answers(meet_url="http://localhost:3000")
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["room link"]


def test_live_check_fails_when_the_room_pages_are_missing():
    answers = _site_answers()
    answers[MEET + "/jobs"] = (404, "This page could not be found.")
    answers[MEET + "/dashboard"] = (200, "<html>an older room build</html>")
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["room search", "room dashboard"]


def test_live_check_fails_when_the_room_health_is_broken():
    answers = _site_answers()
    answers[MEET + "/api/health"] = (500, "Internal Server Error")
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["room health"]


def test_deploy_publishes_the_interview_room_and_checks_it():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert 'vercel_deploy.sh meet "$MEET_PROJECT"' in workflow
    assert "NEXT_PUBLIC_CAREERPILOT_API_URL=${{ steps.site.outputs.url }}/api" in workflow
    assert '--build-env "CAREERPILOT_MEET_URL=$meet"' in workflow
    assert '--env "CAREERPILOT_ALLOWED_ORIGINS=$meet"' in workflow
    assert '--meet "${{ steps.meet.outputs.url }}"' in workflow
    # The room's LiveKit secret must reach the server only, never the browser build.
    assert "NEXT_PUBLIC_LIVEKIT" not in workflow


def test_interview_room_uploads_no_local_secrets():
    ignored = (ROOT / "meet" / ".vercelignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored and ".env.*" in ignored and "!.env.example" in ignored
    import json

    settings = json.loads((ROOT / "meet" / "vercel.json").read_text(encoding="utf-8"))
    assert settings["framework"] == "nextjs"
    assert settings["installCommand"].startswith("npm ci")


def test_live_check_fails_when_the_backend_is_missing_a_service():
    answers = _site_answers()
    answers[SITE + "/api/health"] = (200, '{"mode": "live", "ready": false, "missing": ["MONGO_URI"]}')
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["backend health"]


def _backend_flags(env):
    import subprocess

    script = (
        f'source "{ROOT / ".github" / "scripts" / "backend_flags.sh"}"; '
        'printf "%s\\n" "$backend_mode" "${backend_flags[@]}"'
    )
    lines = subprocess.run(
        ["bash", "-c", script],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", **env},
    ).stdout.splitlines()
    return lines[0], lines[1:]


LIVE_SECRETS = {
    "MONGO_URI": "mongodb+srv://u:p a$s@cluster.example.net/?w=majority",
    "GROQ_API_KEY": "gsk_example key=with symbols",
}


def test_backend_stays_in_mock_mode_without_secrets():
    assert _backend_flags({}) == ("mock", ["--env", "CAREERPILOT_MOCK=1"])


def test_backend_stays_in_mock_mode_when_one_secret_is_missing():
    env = dict(LIVE_SECRETS)
    del env["GROQ_API_KEY"]
    mode, flags = _backend_flags(env)
    assert mode == "mock"
    assert flags[-2:] == ["--env", "CAREERPILOT_MOCK=1"]


def test_backend_goes_live_with_both_secrets_kept_intact():
    mode, flags = _backend_flags({**LIVE_SECRETS, "MONGO_DB": "careers"})
    assert mode == "live"
    assert flags == [
        "--env", "MONGO_URI=" + LIVE_SECRETS["MONGO_URI"],
        "--env", "GROQ_API_KEY=" + LIVE_SECRETS["GROQ_API_KEY"],
        "--env", "MONGO_DB=careers",
        "--env", "CAREERPILOT_MOCK=0",
    ]


def test_the_optional_webhook_is_passed_on_but_never_decides_the_mode():
    webhook = "https://cloud.activepieces.com/api/v1/webhooks/a"
    mode, flags = _backend_flags({**LIVE_SECRETS, "ACTIVEPIECES_JOB_SEARCH_WEBHOOK": webhook})
    assert mode == "live"
    assert "ACTIVEPIECES_JOB_SEARCH_WEBHOOK=" + webhook in flags
    assert _backend_flags({"ACTIVEPIECES_JOB_SEARCH_WEBHOOK": webhook})[0] == "mock"


def test_deploy_passes_the_backend_secrets_through_the_shared_flags():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert workflow.count("source .github/scripts/backend_flags.sh") == 2
    assert "CAREERPILOT_MOCK=1" not in workflow
    for name in (*LIVE_SECRETS, "ACTIVEPIECES_JOB_SEARCH_WEBHOOK"):
        assert f"{name}: ${{{{ secrets.{name} }}}}" in workflow


def test_live_check_reads_the_site_and_the_room_from_its_arguments():
    assert live_check.parse_args([SITE, "--meet", MEET]) == (SITE, MEET, False)
    assert live_check.parse_args([SITE, "--static"]) == (SITE, None, True)
    assert live_check.parse_args([SITE]) == (SITE, None, False)


def test_live_check_refuses_an_empty_room_address():
    # On November 30, 2026 the room failed to publish, the deploy passed an
    # empty --meet and the room checks were skipped without a word.
    import pytest

    with pytest.raises(SystemExit) as stopped:
        live_check.parse_args([SITE, "--meet", ""])
    assert "room" in str(stopped.value)


def test_deploy_stops_when_a_publish_step_fails_inside_a_pipe():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    # The default Actions shell has no pipefail, so "deploy | tail -n 1"
    # used to pass with an empty address when Vercel refused the build.
    assert "defaults:\n  run:\n    shell: bash" in workflow
    assert 'if [ -z "$meet" ]' in workflow
    assert 'if [ -z "$site" ]' in workflow


def test_interview_room_uses_a_patched_next_release():
    import json

    package = json.loads((ROOT / "meet" / "package.json").read_text(encoding="utf-8"))
    major, minor, patch = (int(part) for part in package["dependencies"]["next"].split("."))
    # Vercel refuses to build Next.js 15.2.0 to 15.2.5 (CVE-2025-66478).
    assert (major, minor) == (15, 2) and patch >= 6


def test_live_check_fails_when_the_room_avatar_is_missing():
    answers = _site_answers()
    answers[MEET + "/avatars/interviewer.glb"] = (404, "Not Found")
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["room avatar"]


def test_live_check_needs_real_jobs_from_the_job_boards(capsys):
    answers = _site_answers()
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == []
    assert "ashby:linear 9 jobs, lever:x failed with HTTP 404" in capsys.readouterr().out
    answers[SITE + "/api/job_boards?keyword=engineer&limit=5"] = (200, '{"count": 0, "jobs": []}')
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["job boards"]


def test_live_check_needs_openings_for_a_typed_remote_region():
    answers = _site_answers()
    answers[SITE + live_check.REMOTE_OPENINGS] = (200, '{"count": 0, "jobs": []}')
    failed = live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers)
    assert failed == ["remote openings"]


def test_live_check_needs_openings_for_a_role_typed_in_short(capsys):
    answers = _site_answers()
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == []
    assert "230 openings in all" in capsys.readouterr().out
    answers[SITE + live_check.ROLE_IN_SHORT] = (200, '{"count": 0, "total": 0, "jobs": []}')
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == ["role wording"]


def test_the_sample_resume_names_a_location_like_a_visitor():
    assert live_check.MATCH_FORM["location"] == "San Francisco, CA"


def test_live_check_posts_a_sample_resume_and_reports_the_match(capsys):
    answers = _site_answers()
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == []
    out = capsys.readouterr().out
    assert "resume skills Python, SQL; 1 of 2 openings scored from 9 ranked, best 67% for 'Backend Engineer'" in out


def test_live_check_fails_when_the_resume_match_is_missing_or_unscored():
    answers = _site_answers()
    answers[SITE + "/api/match_openings"] = (404, "Not Found")
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == ["resume match"]
    answers[SITE + "/api/match_openings"] = (200, '{"count": 1, "resumeSkills": ["Python"], "jobs": [{}]}')
    assert live_check.run(SITE, MEET, attempts=1, pause=0, fetch=answers) == ["resume match"]


def test_the_sample_resume_is_a_pdf_the_backend_can_match(monkeypatch, mock_backend):
    """Send the live check's own form through the real PDF reader and route."""
    import dataclasses
    import io

    import job_boards
    from PyPDF2 import PdfReader

    monkeypatch.setattr(mock_backend, "PdfReader", PdfReader)
    monkeypatch.setattr(
        mock_backend, "settings", dataclasses.replace(mock_backend.settings, job_boards="ashby:example=Example")
    )
    posting = {
        "jobs": [
            {
                "id": "1",
                "title": "Software Engineer",
                "location": "SF, NYC",
                "descriptionPlain": "Python, Go and Kubernetes",
                "jobUrl": "https://jobs.example/1",
                "publishedAt": "2026-12-01T00:00:00Z",
            }
        ]
    }
    monkeypatch.setattr(job_boards, "fetch_json", lambda url: posting)

    form = dict(live_check.MATCH_FORM)
    form["resume"] = (io.BytesIO(form["resume"]), "resume.pdf")
    response = mock_backend.app.test_client().post(
        "/match_openings", data=form, content_type="multipart/form-data"
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    assert live_check.resume_matched(response.get_data(as_text=True))
    job = response.get_json()["jobs"][0]
    assert job["skillMatch"] == 33
    assert job["missingSkills"] == ["Go", "Kubernetes"]


LIVEKIT_SECRETS = {
    "LIVEKIT_URL": "wss://careerpilot.livekit.cloud",
    "LIVEKIT_API_KEY": "APIkey123",
    "LIVEKIT_API_SECRET": "secret with spaces",
}


def test_backend_gets_the_livekit_values_only_when_all_three_are_saved():
    mode, flags = _backend_flags(LIVEKIT_SECRETS)
    assert mode == "mock"
    for name, value in LIVEKIT_SECRETS.items():
        assert f"{name}={value}" in flags

    partial = dict(LIVEKIT_SECRETS)
    del partial["LIVEKIT_API_SECRET"]
    _, flags = _backend_flags(partial)
    assert not any(flag.startswith("LIVEKIT_") for flag in flags)


def test_deploy_hands_the_livekit_secrets_to_the_whole_job():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    for name in LIVEKIT_SECRETS:
        assert workflow.count(f"{name}: ${{{{ secrets.{name} }}}}") == 1


def test_board_summary_shows_how_long_each_board_took():
    body = (
        '{"boards": [{"board": "greenhouse:stripe", "ok": true, "jobs": 740, "seconds": 3.21},'
        ' {"board": "lever:palantir", "ok": false, "error": "timed out", "seconds": 25}]}'
    )
    assert live_check.board_summary(body) == (
        "greenhouse:stripe 740 jobs in 3.21s, lever:palantir failed with timed out in 25s"
    )
