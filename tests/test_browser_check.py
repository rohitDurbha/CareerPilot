"""Covers .github/scripts/browser_check.py without opening a browser."""

import importlib.util

import pytest

from conftest import ROOT


def _load():
    path = ROOT / ".github" / "scripts" / "browser_check.py"
    spec = importlib.util.spec_from_file_location("browser_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


browser_check = _load()


class FakeLocator:
    def __init__(self, texts):
        self.texts = texts

    def all_inner_texts(self):
        return self.texts


class FakePage:
    """Answers the few calls the checks make, like a loaded page would."""

    def __init__(self, state, titles=(), accept=".pdf,application/pdf"):
        self.state = state
        self.titles = list(titles)
        self.accept = accept

    def wait_for_selector(self, selector, timeout):
        return True

    def get_attribute(self, selector, name):
        return self.state if name == "data-dashboard" else self.accept

    def locator(self, selector):
        return FakeLocator(self.titles)


def test_dashboard_with_jobs_passes():
    page = FakePage("jobs", titles=["Data Analyst", "Junior Data Engineer"])
    assert browser_check.dashboard_lists_jobs(page) == []


def test_dashboard_that_could_not_reach_the_backend_fails():
    assert browser_check.dashboard_lists_jobs(FakePage("error")) == [
        "the dashboard could not load jobs from the backend"
    ]


def test_empty_dashboard_passes_so_a_fresh_live_database_is_not_an_outage():
    assert browser_check.dashboard_lists_jobs(FakePage("empty")) == []


def test_dashboard_list_without_jobs_fails():
    assert browser_check.dashboard_lists_jobs(FakePage("jobs")) == ["the dashboard list has no jobs"]


def test_search_form_must_ask_for_a_pdf():
    assert browser_check.search_form_ready(FakePage("jobs")) == []
    assert browser_check.search_form_ready(FakePage("jobs", accept=".docx")) == [
        "the resume field accepts '.docx'"
    ]


def test_markers_the_check_relies_on_are_in_the_pages():
    dashboard = (ROOT / "meet" / "app" / "dashboard" / "DashboardClient.tsx").read_text(encoding="utf-8")
    for state in ("jobs", "empty", "error"):
        assert f'data-dashboard="{state}"' in dashboard
    search = (ROOT / "meet" / "app" / "jobs" / "SearchClient.tsx").read_text(encoding="utf-8")
    assert 'id="keyword"' in search and 'id="resume"' in search


def test_an_empty_room_address_is_refused():
    with pytest.raises(SystemExit):
        browser_check.main([""])


def test_deploy_runs_the_browser_check_on_the_room():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "pip install playwright==1.63.0" in workflow
    assert 'browser_check.py "${{ steps.meet.outputs.url }}"' in workflow
    assert workflow.index("live_check.py") < workflow.index("browser_check.py")
