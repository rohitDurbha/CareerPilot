"""Checks for the hosted demo: static pages plus the backend function at /api."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys

import pytest

from conftest import PROJECT, ROOT

import config

VERCEL_JSON = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))


def _names(path):
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.add(re.split(r"[<>=~!\[ ]", line, maxsplit=1)[0].lower())
    return names


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    """Load api/index.py the way Vercel does, with the backend in mock mode."""
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.setenv("CAREERPILOT_MOCK", "1")
    monkeypatch.delenv("CAREERPILOT_ALLOWED_ORIGINS", raising=False)
    sys.modules.pop("backend", None)
    spec = importlib.util.spec_from_file_location("vercel_entry", ROOT / "api" / "index.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.app.config["TESTING"] = True
    return module.app.test_client()


def test_function_answers_under_api(api_client):
    response = api_client.get("/api/")
    assert response.status_code == 200
    assert b"mock mode" in response.data
    assert api_client.get("/api").status_code == 200


def test_function_serves_the_sample_jobs(api_client):
    response = api_client.get("/api/latest_jobs")
    assert response.status_code == 200
    body = response.get_json()
    assert body["count"] == len(body["jobs"]) > 0


def test_prefix_is_only_stripped_at_the_start(api_client):
    assert api_client.get("/latest_jobs").status_code == 200
    assert api_client.get("/apilatest_jobs").status_code == 404


def test_root_requirements_cover_the_backend():
    hosted = _names(ROOT / "requirements.txt")
    local = _names(PROJECT / "requirements.txt")
    # The function needs every backend package except the local server, and
    # nothing the backend does not use.
    assert hosted == local - {"gunicorn"}


def test_vercel_routes_api_to_the_function_and_serves_the_pages():
    assert VERCEL_JSON["outputDirectory"] == "site"
    assert "scripts/build-site.mjs" in VERCEL_JSON["buildCommand"]
    rewrites = {r["source"]: r["destination"] for r in VERCEL_JSON["rewrites"]}
    assert rewrites["/api/(.*)"] == "/api/index"
    assert "Project/**" in VERCEL_JSON["functions"]["api/index.py"]["includeFiles"]


def test_secrets_are_never_uploaded():
    ignored = (ROOT / ".vercelignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored and "Project/.env" in ignored


def _build(tmp_path, env=None):
    out = tmp_path / "site"
    subprocess.run(
        ["node", str(ROOT / "scripts" / "build-site.mjs"), str(out)],
        check=True,
        capture_output=True,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin", **(env or {})},
    )
    return out


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_hosted_pages_send_visitors_to_the_next_pages(tmp_path):
    out = _build(tmp_path, {"CAREERPILOT_MEET_URL": "https://meet.example.test/"})
    # The plain HTML pages are gone, so the site holds only the two redirects.
    assert sorted(p.name for p in out.iterdir()) == ["dashboard.html", "index.html"]
    index = (out / "index.html").read_text(encoding="utf-8")
    dashboard = (out / "dashboard.html").read_text(encoding="utf-8")
    assert 'location.replace("https://meet.example.test/jobs" + location.search)' in index
    assert 'location.replace("https://meet.example.test/dashboard" + location.search)' in dashboard
    assert 'href="https://meet.example.test/jobs"' in index


@needs_node
@pytest.mark.parametrize("meet", [None, "http://localhost:3000", "javascript:alert(1)"])
def test_pages_explain_where_to_go_without_a_hosted_room(tmp_path, meet):
    out = _build(tmp_path, {"CAREERPILOT_MEET_URL": meet} if meet else None)
    for page, target in (("index.html", "/jobs"), ("dashboard.html", "/dashboard")):
        html = (out / page).read_text(encoding="utf-8")
        assert "location.replace" not in html
        assert "npm run dev" in html and f"<code>{target}</code>" in html


def test_plain_pages_are_gone():
    for name in ("index.html", "dashboard.html", "job_openings.js", "job_scores.js", "settings.js"):
        assert not (PROJECT / name).exists(), name
