"""Checks for the static GitHub Pages demo, the Next.js pages replaying recorded backend answers."""

import importlib.util
import json
import shutil
import subprocess
import sys

import pytest

import config
from conftest import ROOT

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def recorder(monkeypatch):
    for name in ("CAREERPILOT_MOCK", "MONGO_URI", "ACTIVEPIECES_JOB_SEARCH_WEBHOOK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_real_key_must_not_leak")
    # The recorder points config at a missing .env file; put it back afterwards.
    monkeypatch.setattr(config, "ENV_FILE", config.ENV_FILE)
    module = _load(ROOT / "scripts" / "record_demo_api.py", "record_demo_api")
    yield module
    sys.modules.pop("backend", None)


@pytest.fixture
def recorded(recorder, tmp_path):
    out = tmp_path / "demo-api.json"
    recorder.main([str(out)])
    return out


def test_recorder_covers_every_call_the_pages_make(recorded):
    answers = json.loads(recorded.read_text(encoding="utf-8"))
    assert set(answers) == {
        "GET /",
        "GET /health",
        "GET /latest_jobs",
        "POST /trigger",
        "POST /upload_resume",
        "POST /run_agents",
        "GET /cancel_file1",
    }
    assert all(answer["status"] == 200 for answer in answers.values())
    jobs = answers["GET /latest_jobs"]["body"]
    assert jobs["count"] == len(jobs["jobs"]) > 0
    assert answers["GET /health"]["body"]["mode"] == "mock"


def test_recorder_never_writes_a_real_setting(recorded):
    text = recorded.read_text(encoding="utf-8")
    assert "gsk_real_key_must_not_leak" not in text
    assert "mongodb+srv" not in text and "mongodb://" not in text


STATIC_BUILD = ROOT / "scripts" / "build-static-demo.mjs"

PLAN = """
import(process.argv[1]).then((m) => {
  const paths = ['app/api/health/route.ts', 'app/rooms/[roomName]/page.tsx', 'app/page.tsx',
    'app/jobs/page.tsx', 'app/dashboard/DashboardClient.tsx', 'lib/staticDemo.ts',
    'public/avatars/interviewer.glb', 'public/favicon.ico', 'node_modules/next/package.json',
    'apps.tsx'];
  const env = m.exportEnv({ PATH: '/bin', CAREERPILOT_BASE_PATH: '/CareerPilot/' });
  console.log(JSON.stringify({
    kept: paths.filter(m.keepInCopy),
    notices: m.NOTICE_PAGES,
    env,
    defaultBase: m.exportEnv({}).CAREERPILOT_BASE_PATH,
  }));
});
"""


@needs_node
def test_static_build_keeps_only_the_pages_that_need_no_server():
    result = json.loads(
        subprocess.run(
            [NODE, "-e", PLAN, STATIC_BUILD.as_uri()],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    assert result["kept"] == [
        "app/jobs/page.tsx",
        "app/dashboard/DashboardClient.tsx",
        "lib/staticDemo.ts",
        "public/favicon.ico",
        "apps.tsx",
    ]
    assert result["notices"] == {
        "static-demo/home-page.tsx": "app/page.tsx",
        "static-demo/room-page.tsx": "app/rooms/test-room/page.tsx",
    }
    for notice in result["notices"]:
        assert (ROOT / "meet" / notice).is_file()
    env = result["env"]
    assert env["CAREERPILOT_STATIC_EXPORT"] == "1"
    assert env["CAREERPILOT_BASE_PATH"] == "/CareerPilot"
    assert env["NEXT_PUBLIC_CAREERPILOT_STATIC_DEMO"] == "1"
    assert env["NEXT_PUBLIC_CAREERPILOT_API_URL"] == "demo-api"
    assert env["PATH"] == "/bin"
    assert result["defaultBase"] == "/CareerPilot"


@needs_node
def test_static_build_refuses_to_run_without_recordings(tmp_path):
    result = subprocess.run(
        [NODE, str(STATIC_BUILD), str(tmp_path / "out")],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin:/usr/local/bin"},
    )
    assert result.returncode == 1
    assert "CAREERPILOT_DEMO_RESPONSES" in result.stderr
    assert not (tmp_path / "out").exists()


def test_next_config_exports_files_only_for_the_static_copy():
    config_js = (ROOT / "meet" / "next.config.js").read_text(encoding="utf-8")
    assert "process.env.CAREERPILOT_STATIC_EXPORT === '1'" in config_js
    assert "output: 'export'" in config_js
    assert "trailingSlash: true" in config_js
    assert "if (staticExport) delete nextConfig.headers;" in config_js


live_check = _load(ROOT / ".github" / "scripts" / "live_check.py", "live_check_static")
PAGES = "https://rohitdurbha.github.io/CareerPilot"


def _static_answers(recordings):
    return {
        PAGES + "/": (200, "<p>This is the static demo of CareerPilot, so the live room</p>"),
        PAGES + "/jobs/": (200, "<h1>Tell us what you are looking for</h1>"),
        PAGES + "/dashboard/": (200, "<h1>Your job matches</h1>"),
        PAGES + "/practice/": (200, "<h1>Interview practice</h1>"),
        PAGES + "/demo-api.json": (200, recordings),
        PAGES + "/rooms/test-room/": (200, "<h1>Mock interview room</h1>"),
    }


def test_static_live_check_passes_for_the_pages_site():
    answers = _static_answers('{"GET /latest_jobs": {}, "POST /trigger": {}}')
    assert live_check.run(PAGES + "/", attempts=1, pause=0, fetch=answers.__getitem__, static=True) == []


def test_static_live_check_fails_without_the_recordings():
    answers = _static_answers("<h1>404</h1>")
    failed = live_check.run(PAGES, attempts=1, pause=0, fetch=answers.__getitem__, static=True)
    assert failed == ["recorded backend"]


def test_pages_workflow_records_builds_and_checks_without_secrets():
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "secrets." not in workflow
    assert "python -m pytest -q" in workflow
    assert "scripts/record_demo_api.py" in workflow
    assert "CAREERPILOT_DEMO_RESPONSES" in workflow
    assert "node scripts/build-static-demo.mjs" in workflow
    assert "npm ci" in workflow
    # The copy is checked in a browser before it is published.
    assert workflow.index("browser_check.py") < workflow.index("publish_gh_pages.sh")
    assert "build.txt" in workflow
    assert "publish_gh_pages.sh" in workflow
    assert "contents: write" in workflow
    assert "live_check.py" in workflow and "--static" in workflow


def test_pages_workflow_only_warns_while_github_pages_is_off():
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "pages: read" in workflow
    live = workflow[workflow.index("- name: Check the live pages"):]
    # The Pages setting is read before the live address is checked, and an
    # unpublished site ends the step with a warning instead of a failure.
    assert live.index('gh api "repos/$GITHUB_REPOSITORY/pages"') < live.index("live_check.py")
    assert "::warning::GitHub Pages is off" in live
    off = live[live.index("::warning::GitHub Pages is off"):live.index("fi\n")]
    assert "exit 0" in off
    # A site that is switched on but broken still fails the run.
    assert "exit 1" in live[live.index("live_check.py"):]


GIT = shutil.which("git")


def _git(*args, cwd=None):
    return subprocess.run(
        [GIT, *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _publish(site, remote, sha):
    subprocess.run(
        ["bash", str(ROOT / ".github" / "scripts" / "publish_gh_pages.sh"), str(site)],
        check=True,
        capture_output=True,
        env={
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "HOME": str(site.parent),
            "GH_PAGES_REMOTE": str(remote),
            "GITHUB_SHA": sha,
        },
    )


@pytest.mark.skipif(GIT is None, reason="git is not installed")
def test_publish_adds_one_commit_per_build_without_forcing(tmp_path):
    remote = tmp_path / "remote.git"
    _git("init", "--quiet", "--bare", str(remote))
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("first", encoding="utf-8")
    (site / "settings.js").write_text("// settings", encoding="utf-8")
    (site / "old.html").write_text("gone soon", encoding="utf-8")

    _publish(site, remote, "a" * 40)
    (site / "old.html").unlink()
    (site / "index.html").write_text("second", encoding="utf-8")
    _publish(site, remote, "b" * 40)

    log = _git("log", "--format=%s|%an", "gh-pages", cwd=remote).splitlines()
    assert log == [
        "Publish the static demo built from bbbbbbb|Rohit Durbha",
        "Publish the static demo built from aaaaaaa|Rohit Durbha",
    ]
    files = _git("ls-tree", "--name-only", "gh-pages", cwd=remote).splitlines()
    assert files == ["build.txt", "index.html", "settings.js"]
    assert _git("show", "gh-pages:index.html", cwd=remote) == "second"
    assert _git("show", "gh-pages:build.txt", cwd=remote) == "b" * 40
    assert _git("show", "gh-pages:settings.js", cwd=remote) == "// settings"
