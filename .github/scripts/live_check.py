"""Check that the hosted CareerPilot demo serves its pages and its backend.

Run it with the site address, and optionally the interview room address,
for example

    python .github/scripts/live_check.py https://careerpilot-demo.vercel.app \
        --meet https://careerpilot-meet.vercel.app

For the static GitHub Pages demo, which answers backend calls from the
recorded demo-api.json, add --static instead

    python .github/scripts/live_check.py https://rohitdurbha.github.io/CareerPilot --static

Every request is read only, so it is safe to run at any time. The one POST
sends a tiny made up PDF resume to /api/match_openings, which saves nothing. The script prints
one line per check, retries a few times while a fresh deploy warms up, and
exits with status 1 when any check still fails.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request


def resume_pdf(text):
    """Return a one page PDF whose only content is ``text`` in Helvetica.

    The resume match check uploads it, so the live check needs no file and no
    PDF package.
    """
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def multipart(form):
    """Encode ``form`` as multipart/form-data. A bytes value is sent as resume.pdf."""
    boundary = "careerpilot-live-check-boundary"
    body = bytearray()
    for name, value in form.items():
        body += f"--{boundary}\r\n".encode()
        if isinstance(value, bytes):
            body += (
                f'Content-Disposition: form-data; name="{name}"; filename="resume.pdf"\r\n'
                "Content-Type: application/pdf\r\n\r\n"
            ).encode() + value
        else:
            body += f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}'.encode()
        body += b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def fetch(url, form=None, timeout=60):
    """GET ``url``, or POST ``form`` to it as multipart/form-data when given."""
    headers = {"User-Agent": "careerpilot-live-check"}
    data = None
    if form is not None:
        data, headers["Content-Type"] = multipart(form)
    request = urllib.request.Request(url, data=data, headers=headers)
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


def resume_matched(body):
    """The openings came back with a skill match and the resume's own skills."""
    try:
        data = json.loads(body)
    except ValueError:
        return False
    jobs = data.get("jobs") or []
    return (
        jobs_listed(body)
        and "Python" in (data.get("resumeSkills") or [])
        and all("skillMatch" in job for job in jobs)
    )


def match_summary(body):
    data = json.loads(body)
    scored = [job for job in data["jobs"] if job.get("skillMatch") is not None]
    best = scored[0] if scored else None
    top = f", best {best['skillMatch']}% for {best.get('jobTitle')!r}" if best else ""
    pool = f" from {data['ranked']} ranked" if "ranked" in data else ""
    return (
        f"resume skills {', '.join(data['resumeSkills'])}; "
        f"{len(scored)} of {len(data['jobs'])} openings scored{pool}{top}"
    )


# A made up resume, sent to /api/match_openings to prove the match works end to end.
# The search form always asks for a location, so the check sends one the way a
# visitor would type it rather than leaving it blank.
MATCH_FORM = {
    "keyword": "engineer",
    "location": "San Francisco, CA",
    "limit": "5",
    "resume": resume_pdf("Sample Resume. Software engineer with Python, SQL, React, AWS and Docker."),
}


REMOTE_OPENINGS = "/api/job_boards?keyword=engineer&location=Remote%2C+US&limit=5"
ROLE_IN_SHORT = "/api/job_boards?keyword=SWE&limit=5"


def backend_ready(body):
    try:
        return json.loads(body).get("ready") is True
    except (ValueError, AttributeError):
        return False


CHECKS = [
    # The site's own pages only send visitors to the room's /jobs and /dashboard.
    ("search page", "/", lambda s, b: s == 200 and "/jobs" in b),
    ("dashboard page", "/dashboard.html", lambda s, b: s == 200 and "/dashboard" in b),
    ("backend", "/api/", lambda s, b: s == 200 and "Backend is running" in b),
    ("sample jobs", "/api/latest_jobs", lambda s, b: s == 200 and jobs_listed(b)),
    ("backend health", "/api/health", lambda s, b: s == 200 and backend_ready(b)),
    # Real postings from the public Greenhouse, Lever and Ashby boards.
    ("job boards", "/api/job_boards?keyword=engineer&limit=5", lambda s, b: s == 200 and jobs_listed(b)),
    # A typed region the boards write in other ways ("Remote (US)", "US-Remote").
    ("remote openings", REMOTE_OPENINGS, lambda s, b: s == 200 and jobs_listed(b)),
    # A role no title spells this way, so it lists openings only when it is understood.
    ("role wording", ROLE_IN_SHORT, lambda s, b: s == 200 and jobs_listed(b)),
    # The same openings ranked against a sample resume, with no key needed.
    ("resume match", "/api/match_openings", lambda s, b: s == 200 and resume_matched(b)),
]

# Checks that POST a form instead of a plain GET.
FORMS = {"resume match": MATCH_FORM}


def board_summary(body):
    """Describe how each job board answered, so a wrong board name shows up."""
    try:
        boards = json.loads(body).get("boards") or []
    except (ValueError, AttributeError):
        return ""
    def describe(b):
        text = f"{b.get('board')} {b.get('jobs')} jobs" if b.get("ok") else f"{b.get('board')} failed with {b.get('error')}"
        # The seconds show which board is slow when a search nears the time limit.
        return f"{text} in {b['seconds']}s" if isinstance(b.get("seconds"), (int, float)) else text

    return ", ".join(describe(b) for b in boards)


def openings_total(body):
    return f"{json.loads(body).get('total')} openings in all"


NOTES = {"job boards": board_summary, "role wording": openings_total, "resume match": match_summary}


def health_ok(body):
    try:
        return json.loads(body).get("ok") is True
    except (ValueError, AttributeError):
        return False


MEET_CHECKS = [
    ("room home", "/", lambda s, b: s == 200 and "Mock interviews" in b),
    ("room health", "/api/health", lambda s, b: s == 200 and health_ok(b)),
    ("interview room", "/rooms/test-room", lambda s, b: s == 200),
    # The Next.js search page and dashboard, which call the backend from the room's address.
    ("room search", "/jobs", lambda s, b: s == 200 and 'id="keyword"' in b),
    ("room dashboard", "/dashboard", lambda s, b: s == 200 and "Your job matches" in b),
    ("room practice", "/practice", lambda s, b: s == 200 and "Interview practice" in b),
    # A glTF binary file starts with the bytes "glTF".
    ("room avatar", "/avatars/interviewer.glb", lambda s, b: s == 200 and b.startswith("glTF")),
]


# The static copy is the Next.js search page and dashboard exported as files
# by scripts/build-static-demo.mjs, with the recorded backend answers beside them.
STATIC_CHECKS = [
    ("home page", "/", lambda s, b: s == 200 and "static demo of CareerPilot" in b),
    ("search page", "/jobs/", lambda s, b: s == 200 and "Tell us what you are looking for" in b),
    ("dashboard page", "/dashboard/", lambda s, b: s == 200 and "Your job matches" in b),
    ("practice page", "/practice/", lambda s, b: s == 200 and "Interview practice" in b),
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
            ("room link", site + "/", lambda s, b: s == 200 and f'"{meet}/jobs"' in b)
        )
        checks += [(name, meet + path, passes) for name, path, passes in MEET_CHECKS]
    return checks


def run(site, meet=None, attempts=5, pause=10, fetch=fetch, static=False):
    failed = []
    for name, url, passes in plan(site, meet, static):
        for attempt in range(1, attempts + 1):
            form = FORMS.get(name)
            status, body = fetch(url, form) if form else fetch(url)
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
