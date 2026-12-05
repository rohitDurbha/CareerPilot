"""Check that the hosted CareerPilot demo serves its pages and its backend.

Run it with the site address, and optionally the interview room address,
for example

    python .github/scripts/live_check.py https://careerpilot-demo.vercel.app \
        --meet https://careerpilot-meet.vercel.app

For the static GitHub Pages demo, which answers backend calls from the
recorded demo-api.json, add --static instead

    python .github/scripts/live_check.py https://rohitdurbha.github.io/CareerPilot --static

Every request is read only, so it is safe to run at any time. The script prints
one line per check, retries a few times while a fresh deploy warms up, and
exits with status 1 when any check still fails.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def fetch(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "careerpilot-live-check"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")
    except OSError as error:
        return 0, str(error)


def jobs_listed(body):
    try:
        data = json.loads(body)
    except ValueError:
        return False
    return data.get("count", 0) > 0 and len(data.get("jobs") or []) == data["count"]


def backend_ready(body):
    try:
        return json.loads(body).get("ready") is True
    except (ValueError, AttributeError):
        return False


CHECKS = [
    ("search page", "/", lambda s, b: s == 200 and "settings.js" in b),
    ("dashboard page", "/dashboard.html", lambda s, b: s == 200 and "latest_jobs" in b),
    ("openings script", "/job_openings.js", lambda s, b: s == 200 and "CareerPilotOpenings" in b),
    ("scores script", "/job_scores.js", lambda s, b: s == 200 and "CareerPilotScores" in b),
    ("hosted settings", "/settings.js", lambda s, b: s == 200 and '"apiUrl":"/api"' in b),
    ("backend", "/api/", lambda s, b: s == 200 and "Backend is running" in b),
    ("sample jobs", "/api/latest_jobs", lambda s, b: s == 200 and jobs_listed(b)),
    ("backend health", "/api/health", lambda s, b: s == 200 and backend_ready(b)),
    # Real postings from the public Greenhouse, Lever and Ashby boards.
    ("job boards", "/api/job_boards?keyword=engineer&limit=5", lambda s, b: s == 200 and jobs_listed(b)),
]


def board_summary(body):
    """Describe how each job board answered, so a wrong board name shows up."""
    try:
        boards = json.loads(body).get("boards") or []
    except (ValueError, AttributeError):
        return ""
    return ", ".join(
        f"{b.get('board')} {b.get('jobs')} jobs" if b.get("ok") else f"{b.get('board')} failed with {b.get('error')}"
        for b in boards
    )


NOTES = {"job boards": board_summary}


def health_ok(body):
    try:
        return json.loads(body).get("ok") is True
    except (ValueError, AttributeError):
        return False


MEET_CHECKS = [
    ("room home", "/", lambda s, b: s == 200),
    ("room health", "/api/health", lambda s, b: s == 200 and health_ok(b)),
    ("interview room", "/rooms/test-room", lambda s, b: s == 200),
    # The Next.js search page and dashboard, which call the backend from the room's address.
    ("room search", "/jobs", lambda s, b: s == 200 and 'id="keyword"' in b),
    ("room dashboard", "/dashboard", lambda s, b: s == 200 and "Your job matches" in b),
    # A glTF binary file starts with the bytes "glTF".
    ("room avatar", "/avatars/interviewer.glb", lambda s, b: s == 200 and b.startswith("glTF")),
]


# The static copy is the Next.js search page and dashboard exported as files
# by scripts/build-static-demo.mjs, with the recorded backend answers beside them.
STATIC_CHECKS = [
    ("home page", "/", lambda s, b: s == 200 and "static demo of CareerPilot" in b),
    ("search page", "/jobs/", lambda s, b: s == 200 and "Tell us what you are looking for" in b),
    ("dashboard page", "/dashboard/", lambda s, b: s == 200 and "Your job matches" in b),
    (
        "recorded backend",
        "/demo-api.json",
        lambda s, b: s == 200 and '"GET /latest_jobs"' in b and '"POST /trigger"' in b,
    ),
    ("room notice", "/rooms/test-room/", lambda s, b: s == 200 and "Mock interview room" in b),
]


def plan(site, meet=None, static=False):
    """List (name, url, check) for the site and, when given, the interview room."""
    site = site.rstrip("/")
    if static:
        return [(name, site + path, passes) for name, path, passes in STATIC_CHECKS]
    checks = [(name, site + path, passes) for name, path, passes in CHECKS]
    if meet:
        meet = meet.rstrip("/")
        checks.append(
            ("room link", site + "/settings.js", lambda s, b: s == 200 and meet in b)
        )
        checks += [(name, meet + path, passes) for name, path, passes in MEET_CHECKS]
    return checks


def run(site, meet=None, attempts=5, pause=10, fetch=fetch, static=False):
    failed = []
    for name, url, passes in plan(site, meet, static):
        for attempt in range(1, attempts + 1):
            status, body = fetch(url)
            if passes(status, body):
                print(f"ok    {name:16} {url} answered {status}")
                if name in NOTES:
                    print(f"      {NOTES[name](body)}")
                break
            if attempt == attempts:
                print(f"FAIL  {name:16} {url} answered {status}: {body[:200]!r}")
                failed.append(name)
            else:
                time.sleep(pause)
    return failed


USAGE = "usage: live_check.py https://site.example [--meet https://room.example | --static]"


def parse_args(argv):
    """Return (site, meet, static) from the command line arguments."""
    static = "--static" in argv
    args = [arg for arg in argv if arg != "--static"]
    meet = None
    if len(args) == 3 and args[1] == "--meet":
        meet = args[2].strip()
        if not meet:
            # An empty address means the room failed to publish, so the room
            # checks must fail rather than be skipped.
            sys.exit("the interview room address is empty, so the room was not published")
        args = args[:1]
    if len(args) != 1:
        sys.exit(USAGE)
    return args[0], meet, static


if __name__ == "__main__":
    site, meet, static = parse_args(sys.argv[1:])
    sys.exit(1 if run(site, meet, static=static) else 0)
