"""Open the hosted Next.js pages in a real browser and check they work.

live_check.py only reads the HTML, so it cannot see the dashboard's call from
the room's address to the backend, which needs the backend's CORS setting and
the backend address built into the room. This script loads the dashboard and
the search page in headless Chromium at desktop and phone width, waits for the
dashboard to list jobs from the backend, answers one round of interview
practice, and fails on page errors, failed backend calls or a page wider than
the screen.

    python .github/scripts/browser_check.py https://careerpilot-meet.vercel.app

With ``--backend`` it also searches the way a visitor does. It uploads a small
made up resume, follows the link to the dashboard and expects the openings from
that search there instead of the samples. Those openings live only in the
browser, so nothing is saved. It then presses Train on a sample job and answers
the practice questions. Both are skipped when the backend is in live mode, where
they would write to MongoDB, spend Groq tokens and use up an interview.

    python .github/scripts/browser_check.py https://careerpilot-meet.vercel.app \\
        --backend https://careerpilot-demo-plum.vercel.app/api
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import live_check  # noqa: E402

VIEWPORTS = [("desktop", 1280, 900), ("phone", 390, 844)]
WAIT_MS = 45_000
# A search waits for five job boards, so it may take most of the function's 60s.
SEARCH_WAIT_MS = 75_000


def problems_on_page(page, url, check):
    """Load url, run check(page) and return a list of problems found."""
    problems = []
    page.on("pageerror", lambda error: problems.append(f"page error {error}"))
    # A check of the missing page expects the browser to log its 404 answer.
    allowed = MISSING_PAGE_LOG if getattr(check, "expects_404", False) else None
    page.on(
        "console",
        lambda message: message.type == "error"
        and not (allowed and allowed in message.text)
        and problems.append(f"console error {message.text}"),
    )
    page.on(
        "requestfailed",
        lambda request: request.resource_type in ("fetch", "xhr")
        and problems.append(f"request failed {request.url} {request.failure}"),
    )
    page.goto(url, wait_until="domcontentloaded")
    try:
        problems.extend(check(page))
    except Exception as error:  # A timeout says what the page never showed.
        problems.append(f"{type(error).__name__}: {str(error).splitlines()[0]}")
    if page.evaluate("document.documentElement.scrollWidth > window.innerWidth"):
        problems.append("the page is wider than the screen")
    return problems


MISSING_PAGE_LOG = "status of 404"

# The heading's text colour and the first background colour or image behind it.
HEADING_COLOURS = """() => {
  const heading = document.querySelector('[data-not-found] h1');
  if (!heading) return null;
  let node = heading;
  while (node) {
    const style = getComputedStyle(node);
    if (style.backgroundImage !== 'none') return [getComputedStyle(heading).color, 'image'];
    if (style.backgroundColor !== 'rgba(0, 0, 0, 0)') return [getComputedStyle(heading).color, style.backgroundColor];
    node = node.parentElement;
  }
  return [getComputedStyle(heading).color, 'rgb(255, 255, 255)'];
}"""


def missing_page_is_readable(page):
    """A wrong link shows CareerPilot's own page, with readable text and a way back."""
    page.wait_for_selector("[data-not-found]", timeout=WAIT_MS)
    problems = []
    colours = page.evaluate(HEADING_COLOURS)
    if not colours:
        problems.append("the missing page has no heading")
    elif colours[0] == colours[1]:
        problems.append(f"the missing page draws its heading in {colours[0]} on the same background")
    if not page.locator("[data-not-found] a[href='/jobs']").count():
        problems.append("the missing page has no link to the job search")
    return problems


missing_page_is_readable.expects_404 = True


def dashboard_lists_jobs(page):
    # DashboardClient.tsx marks the jobs list, the empty notice and the error.
    page.wait_for_selector("[data-dashboard]", timeout=WAIT_MS)
    state = page.get_attribute("[data-dashboard]", "data-dashboard")
    if state == "error":
        return ["the dashboard could not load jobs from the backend"]
    if state == "empty":
        print("      dashboard loaded and the backend has no jobs saved yet")
        return []
    titles = page.locator("[data-dashboard=jobs] h2").all_inner_texts()
    if not titles:
        return ["the dashboard list has no jobs"]
    print(f"      dashboard lists {len(titles)} jobs, first {titles[0]!r}")
    return []


def search_form_ready(page):
    page.wait_for_selector("#keyword", timeout=WAIT_MS)
    accept = page.get_attribute("#resume", "accept") or ""
    return [] if ".pdf" in accept else [f"the resume field accepts {accept!r}"]


# Just over the 4 MB the search page and backend allow for a resume.
LARGE_RESUME_BYTES = 4_100_000
LARGE_RESUME_MESSAGE = "4 MB or less"


def large_resume_is_refused(page):
    """Choose a resume over 4 MB and expect the page to explain, not upload it.

    Vercel refuses bodies over 4.5 MB with a page that says nothing to the
    visitor, so the search page checks the size first. Nothing is sent, so the
    check is safe in live mode.
    """
    sent = []
    page.on(
        "request",
        lambda request: request.method == "POST" and sent.append(request.url),
    )
    page.wait_for_selector("#keyword", timeout=WAIT_MS)
    page.fill("#keyword", "Software Engineer")
    page.fill("#location", "Remote")
    page.set_input_files(
        "#resume",
        {
            "name": "large-resume.pdf",
            "mimeType": "application/pdf",
            "buffer": b"%PDF-1.4\n" + b"0" * LARGE_RESUME_BYTES,
        },
    )
    page.click("form button[type=submit]")
    page.wait_for_selector("form [role=status]", timeout=WAIT_MS)
    message = page.inner_text("form [role=status]")
    problems = []
    if LARGE_RESUME_MESSAGE not in message:
        problems.append(f"a resume over 4 MB got {message!r} instead of the size limit")
    if sent:
        problems.append(f"a resume over 4 MB was still sent to {sent[0]}")
    return problems


def own_search_reaches_dashboard(page):
    """Search with a resume and expect those openings on the dashboard."""
    page.wait_for_selector("#keyword", timeout=WAIT_MS)
    page.fill("#keyword", "Software Engineer")
    page.fill("#location", "San Francisco, CA")
    page.set_input_files(
        "#resume",
        {
            "name": "resume.pdf",
            "mimeType": "application/pdf",
            "buffer": live_check.resume_pdf(
                "Sample Resume. Software engineer with Python, SQL, React, AWS and Docker."
            ),
        },
    )
    page.click("form button[type=submit]")
    page.click("[data-search=dashboard]", timeout=SEARCH_WAIT_MS)
    page.wait_for_selector("[data-matches]", timeout=WAIT_MS)
    shown = page.get_attribute("[data-matches]", "data-matches")
    if shown != "own":
        return [f"after a search the dashboard shows {shown!r} jobs instead of the visitor's own"]
    titles = page.locator("[data-dashboard=jobs] h2").all_inner_texts()
    if not titles:
        return ["the dashboard has none of the openings from the search"]
    print(f"      dashboard lists {len(titles)} openings from the search, first {titles[0]!r}")
    return []


def backend_mode(backend, fetch=live_check.fetch):
    """Return the mode /health reports, or None when it gives no clear answer."""
    status, body = fetch(backend.rstrip("/") + "/health")
    if status != 200:
        return None
    try:
        return json.loads(body).get("mode")
    except (ValueError, AttributeError):
        return None


# Made up, and written to pass every check the practice page runs on it.
PRACTICE_ANSWER = (
    "When our nightly reports kept failing I rebuilt the loader in Python so it could pick up where it "
    "stopped. I started by reading a month of logs, then split the job into small steps and wrote tests "
    "for each one. The team reviewed it and we shipped it in two weeks. As a result the reports have been "
    "on time since March, and I would start the same way at the next place."
)


def answer_every_question(page):
    """Answer each practice question and expect feedback on it and a summary."""
    page.wait_for_selector("[data-practice=question]", timeout=WAIT_MS)
    first = page.locator("#question").all_inner_texts()[0]
    count = 0
    while page.locator("[data-practice=question]").count():
        if count == 10:
            return ["the practice round never ended"]
        page.fill("[data-practice=question] textarea", PRACTICE_ANSWER)
        page.click("[data-practice-check]", timeout=WAIT_MS)
        page.wait_for_selector("[data-practice-feedback] li", timeout=WAIT_MS)
        page.click("[data-practice-next]", timeout=WAIT_MS)
        count += 1
    page.wait_for_selector("[data-practice=summary]", timeout=WAIT_MS)
    print(f"      practiced {count} questions, first {first!r}")
    return [] if count == 6 else [f"the practice round asked {count} questions instead of 6"]


def practice_by_role(page):
    """Practice for a typed role, which never calls the backend."""
    page.wait_for_selector("[data-practice=setup]", timeout=WAIT_MS)
    page.fill("#role", "Software Engineer")
    page.fill("#skills", "Python, SQL")
    page.click("form button[type=submit]")
    return answer_every_question(page)


def train_opens_practice(page):
    """In mock mode Train has no interviewer to offer, so it opens the practice page."""
    page.wait_for_selector("[data-dashboard=jobs]", timeout=WAIT_MS)
    title = page.locator("[data-dashboard=jobs] h2").all_inner_texts()[0]
    page.click("[data-dashboard=jobs] li button:text-is('Train')", timeout=WAIT_MS)
    page.wait_for_selector("[data-practice=question]", timeout=WAIT_MS)
    question = page.locator("#question").all_inner_texts()[0]
    if title not in question:
        return [f"Train on {title!r} asked {question!r}"]
    return answer_every_question(page)


SEARCH_CHECK = ("own search", "/jobs", own_search_reaches_dashboard)
# Only for mock mode, because in live mode Train uses up one of the day's interviews.
TRAIN_CHECK = ("train", "/dashboard", train_opens_practice)

CHECKS = [
    ("dashboard", "/dashboard", dashboard_lists_jobs),
    ("search", "/jobs", search_form_ready),
    ("large resume", "/jobs", large_resume_is_refused),
    ("practice", "/practice", practice_by_role),
    ("missing page", "/no-such-page", missing_page_is_readable),
]


MISSING_PAGE_CHECK = CHECKS[-1]


def run(room, backend=None, static=False):
    from playwright.sync_api import sync_playwright

    room = room.rstrip("/")
    failed = []
    checks = list(CHECKS)
    if static:
        # A plain file server answers a wrong link with its own 404 page.
        checks.remove(MISSING_PAGE_CHECK)
    if backend:
        mode = backend_mode(backend)
        if mode == "mock":
            checks += [SEARCH_CHECK, TRAIN_CHECK]
        elif mode == "live":
            print("      search and Train skipped, because the backend is in live mode")
        else:
            print(f"FAIL  backend mode         {backend} did not report its mode")
            failed.append("backend mode")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for viewport, width, height in VIEWPORTS:
            for name, path, check in checks:
                page = browser.new_page(viewport={"width": width, "height": height})
                problems = problems_on_page(page, room + path, check)
                page.close()
                label = f"{name} ({viewport})"
                if problems:
                    failed.append(label)
                    print(f"FAIL  {label:20} {room + path}")
                    for problem in problems:
                        print(f"      {problem}")
                else:
                    print(f"ok    {label:20} {room + path}")
        browser.close()
    return failed


def main(argv):
    parser = argparse.ArgumentParser(description="Check the hosted pages in a browser")
    parser.add_argument("room", help="address of the web app")
    parser.add_argument("--backend", help="address of the backend, to also run a search")
    parser.add_argument(
        "--static", action="store_true", help="a static copy, so skip the missing page check"
    )
    args = parser.parse_args(argv)
    if not args.room.strip():
        parser.error("the room address is empty")
    if args.backend is not None and not args.backend.strip("/ "):
        parser.error("--backend is empty")
    return 1 if run(args.room.strip(), args.backend, args.static) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
