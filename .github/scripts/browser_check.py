"""Open the hosted Next.js pages in a real browser and check they work.

live_check.py only reads the HTML, so it cannot see the dashboard's call from
the room's address to the backend, which needs the backend's CORS setting and
the backend address built into the room. This script loads the dashboard and
the search page in headless Chromium at desktop and phone width, waits for the
dashboard to list jobs from the backend, and fails on page errors, failed
backend calls or a page wider than the screen.

    python .github/scripts/browser_check.py https://careerpilot-meet.vercel.app

With ``--backend`` it also searches the way a visitor does. It uploads a small
made up resume, follows the link to the dashboard and expects the openings from
that search there instead of the samples. Those openings live only in the
browser, so nothing is saved. The search is skipped when the backend is in live
mode, where it would write to MongoDB and spend Groq tokens.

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
    page.on(
        "console",
        lambda message: message.type == "error"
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


SEARCH_CHECK = ("own search", "/jobs", own_search_reaches_dashboard)

CHECKS = [
    ("dashboard", "/dashboard", dashboard_lists_jobs),
    ("search", "/jobs", search_form_ready),
]


def run(room, backend=None):
    from playwright.sync_api import sync_playwright

    room = room.rstrip("/")
    failed = []
    checks = list(CHECKS)
    if backend:
        mode = backend_mode(backend)
        if mode == "mock":
            checks.append(SEARCH_CHECK)
        elif mode == "live":
            print("      search skipped, because the backend is in live mode")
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
    args = parser.parse_args(argv)
    if not args.room.strip():
        parser.error("the room address is empty")
    if args.backend is not None and not args.backend.strip("/ "):
        parser.error("--backend is empty")
    return 1 if run(args.room.strip(), args.backend) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
