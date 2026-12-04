"""Open the hosted Next.js pages in a real browser and check they work.

live_check.py only reads the HTML, so it cannot see the dashboard's call from
the room's address to the backend, which needs the backend's CORS setting and
the backend address built into the room. This script loads the dashboard and
the search page in headless Chromium at desktop and phone width, waits for the
dashboard to list jobs from the backend, and fails on page errors, failed
backend calls or a page wider than the screen.

    python .github/scripts/browser_check.py https://careerpilot-meet.vercel.app

Every step is read only. The search form is never sent, because in live mode a
search writes to MongoDB and spends Groq tokens.
"""

from __future__ import annotations

import sys

VIEWPORTS = [("desktop", 1280, 900), ("phone", 390, 844)]
WAIT_MS = 45_000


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


CHECKS = [
    ("dashboard", "/dashboard", dashboard_lists_jobs),
    ("search", "/jobs", search_form_ready),
]


def run(room):
    from playwright.sync_api import sync_playwright

    room = room.rstrip("/")
    failed = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for viewport, width, height in VIEWPORTS:
            for name, path, check in CHECKS:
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
    if len(argv) != 1 or not argv[0].strip():
        sys.exit("usage: browser_check.py https://room.example")
    return 1 if run(argv[0].strip()) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
