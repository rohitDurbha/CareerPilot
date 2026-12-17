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


class SearchPage(FakePage):
    """Records the form a visitor fills in and then shows the dashboard."""

    def __init__(self, shown, titles=()):
        super().__init__("jobs", titles)
        self.shown = shown
        self.filled = {}
        self.clicked = []

    def fill(self, selector, value):
        self.filled[selector] = value

    def set_input_files(self, selector, upload):
        self.filled[selector] = upload

    def click(self, selector, timeout=None):
        self.clicked.append(selector)

    def get_attribute(self, selector, name):
        return self.shown if name == "data-matches" else super().get_attribute(selector, name)


def test_own_search_passes_when_the_dashboard_lists_its_openings():
    page = SearchPage("own", ["Backend Engineer"])
    assert browser_check.own_search_reaches_dashboard(page) == []
    assert page.filled["#resume"]["buffer"].startswith(b"%PDF")
    assert page.clicked == ["form button[type=submit]", "[data-search=dashboard]"]


def test_own_search_fails_when_the_dashboard_still_shows_samples():
    problems = browser_check.own_search_reaches_dashboard(SearchPage("samples", ["Data Analyst"]))
    assert len(problems) == 1 and "'samples'" in problems[0]


def test_own_search_fails_without_openings():
    assert browser_check.own_search_reaches_dashboard(SearchPage("own")) != []


@pytest.mark.parametrize(
    "answer, mode",
    [
        ((200, '{"mode": "mock"}'), "mock"),
        ((200, '{"mode": "live"}'), "live"),
        ((200, "<html>"), None),
        ((0, "timed out"), None),
    ],
)
def test_backend_mode_is_read_from_health(answer, mode):
    asked = []

    def fetch(url):
        asked.append(url)
        return answer

    assert browser_check.backend_mode("https://demo.example/api/", fetch) == mode
    assert asked == ["https://demo.example/api/health"]


def test_search_markers_are_in_the_pages():
    dashboard = (ROOT / "meet" / "app" / "dashboard" / "DashboardClient.tsx").read_text(encoding="utf-8")
    assert 'data-matches="own"' in dashboard and 'data-matches="samples"' in dashboard
    search = (ROOT / "meet" / "app" / "jobs" / "SearchClient.tsx").read_text(encoding="utf-8")
    assert 'data-search="dashboard"' in search


class PracticePage:
    """A practice round that asks ``questions`` questions about ``title``."""

    def __init__(self, questions=6, title="Data Analyst", trained="Data Analyst"):
        self.left = questions
        self.title = title
        self.trained = trained
        self.answers = []

    def wait_for_selector(self, selector, timeout):
        return True

    def fill(self, selector, value):
        self.answers.append(value)

    def click(self, selector, timeout=None):
        if selector == "[data-practice-next]":
            self.left -= 1

    def locator(self, selector):
        texts = {
            "#question": [f"What makes you a fit for the {self.trained} role?"],
            "[data-dashboard=jobs] h2": [self.title],
        }.get(selector, [])
        located = FakeLocator(texts)
        located.count = lambda: 1 if self.left > 0 else 0
        return located


def test_practice_answers_every_question():
    page = PracticePage()
    assert browser_check.answer_every_question(page) == []
    assert len(page.answers) == 6


def test_practice_fails_when_questions_go_missing_or_never_end():
    assert "asked 4 questions" in browser_check.answer_every_question(PracticePage(4))[0]
    assert browser_check.answer_every_question(PracticePage(99)) == ["the practice round never ended"]


def test_train_must_ask_about_the_job_it_was_pressed_on():
    assert browser_check.train_opens_practice(PracticePage()) == []
    assert "Train on" in browser_check.train_opens_practice(PracticePage(trained="Nurse"))[0]


def test_practice_markers_are_in_the_page():
    page = (ROOT / "meet" / "app" / "practice" / "PracticeClient.tsx").read_text(encoding="utf-8")
    for marker in ("setup", "question", "summary"):
        assert f'data-practice="{marker}"' in page
    for marker in ("data-practice-check", "data-practice-next", "data-practice-feedback"):
        assert marker in page


def test_an_empty_room_address_is_refused():
    with pytest.raises(SystemExit):
        browser_check.main([""])
    with pytest.raises(SystemExit):
        browser_check.main(["https://room.example", "--backend", "/"])


def test_deploy_runs_the_browser_check_on_the_room():
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "pip install playwright==1.63.0" in workflow
    assert 'browser_check.py "${{ steps.meet.outputs.url }}"' in workflow
    assert '--backend "${{ steps.site.outputs.url }}/api"' in workflow
    assert workflow.index("live_check.py") < workflow.index("browser_check.py")
