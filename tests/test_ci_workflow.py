"""Checks that the CI workflow runs every test suite without secrets."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _workflow():
    return CI.read_text(encoding="utf-8")


def test_ci_runs_on_every_push_and_pull_request():
    workflow = _workflow()
    head = workflow[: workflow.index("jobs:")]
    assert "\n  push:\n" in head and "\n  pull_request:\n" in head
    # No branch filter, so feature branches and pull requests are tested too.
    assert "branches:" not in head
    assert "secrets." not in workflow
    assert "contents: read" in workflow


def test_ci_runs_the_backend_tests_the_deploy_runs():
    workflow = _workflow()
    deploy = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    install = "pip install -r Project/requirements.txt -r scripts/requirements.txt pytest"
    assert install in workflow and install in deploy
    assert "python -m pytest -q" in workflow and "python -m pytest -q" in deploy


def test_ci_typechecks_tests_and_builds_the_next_app():
    workflow = _workflow()
    meet = workflow[workflow.index("  meet:"): workflow.index("  static-demo:")]
    assert "npm ci" in meet
    assert meet.index("npx tsc --noEmit") < meet.index("npm test") < meet.index("npm run build")
    assert meet.count("working-directory: meet") >= 4


def test_ci_builds_and_checks_the_static_demo():
    workflow = _workflow()
    static = workflow[workflow.index("  static-demo:"):]
    assert static.index("record_demo_api.py") < static.index("build-static-demo.mjs")
    assert "CAREERPILOT_DEMO_RESPONSES" in static and "CAREERPILOT_BASE_PATH: /CareerPilot" in static
    assert "live_check.py http://localhost:8765/CareerPilot --static" in static


def test_next_app_scripts_used_by_ci_exist():
    import json

    scripts = json.loads((ROOT / "meet" / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert scripts["test"].startswith("vitest")
    assert scripts["build"] == "next build"


def test_ci_builds_the_interviewer_worker_image():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "docker build -t careerpilot-interviewer interview_agent" in workflow
    dockerfile = (ROOT / "interview_agent" / "Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["python", "interviewer.py", "start"]' in dockerfile
    assert "download-files" in dockerfile
    assert ".env" in (ROOT / "interview_agent" / ".dockerignore").read_text(encoding="utf-8").split()
