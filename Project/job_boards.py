"""Read open jobs from the public Greenhouse, Lever and Ashby job board APIs.

These three boards publish every company's open roles as plain JSON with no
key, account or scraping, which is what replaces the old LinkedIn crawler.
A board is named ``kind:slug`` (``greenhouse:stripe``, ``lever:palantir``,
``ashby:linear``), optionally followed by ``=Display Name``. The slug is the
part of the company's careers address after the board's host, for example
``jobs.ashbyhq.com/linear`` or ``boards.greenhouse.io/stripe``.

Every job comes back in the shape the dashboard already reads from MongoDB
and from ``Project/mock_data/job_search.json``.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser

import locations
import roles

BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=false",
}

# Public boards the hosted demo searches when CAREERPILOT_JOB_BOARDS is not set.
DEFAULT_JOB_BOARDS = (
    "greenhouse:stripe=Stripe,greenhouse:figma=Figma,"
    "lever:palantir=Palantir,ashby:linear=Linear,ashby:ramp=Ramp"
)

# Descriptions are cut to this many characters, which keeps responses small
# and leaves room in a free tier prompt when a job is scored against a resume.
MAX_DESCRIPTION_CHARS = 4000
MAX_LIMIT = 100
TIMEOUT_SECONDS = 20
# The fetch timeout above only limits each socket read, so a board that keeps
# sending slowly could hold a search past the Vercel function's 60 seconds.
# A search stops waiting at this deadline and reports the boards it left out.
SEARCH_DEADLINE_SECONDS = 25
USER_AGENT = "CareerPilot job search (+https://github.com/rohitDurbha/CareerPilot)"

SLUG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class BoardConfigError(ValueError):
    """Raised when a job board name cannot be understood."""


@dataclass(frozen=True)
class Board:
    kind: str
    slug: str
    name: str

    @property
    def label(self):
        return f"{self.kind}:{self.slug}"

    @property
    def url(self):
        return BOARD_URLS[self.kind].format(slug=self.slug)


def parse_boards(text):
    """Turn ``"greenhouse:stripe=Stripe, ashby:linear"`` into Board values."""
    boards = []
    seen = set()
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        spec, _, name = part.partition("=")
        kind, sep, slug = spec.strip().partition(":")
        kind, slug = kind.strip().lower(), slug.strip()
        if not sep or kind not in BOARD_URLS:
            raise BoardConfigError(
                f"{part!r} should look like greenhouse:slug, lever:slug or ashby:slug"
            )
        if not SLUG_PATTERN.match(slug):
            raise BoardConfigError(f"{part!r} has an invalid board slug")
        if (kind, slug.lower()) in seen:
            continue
        seen.add((kind, slug.lower()))
        boards.append(Board(kind, slug, name.strip() or _title_from_slug(slug)))
    return tuple(boards)


def _title_from_slug(slug):
    return " ".join(word.capitalize() for word in re.split(r"[-_.]+", slug) if word)


class _TextExtractor(HTMLParser):
    BREAKS = {"p", "br", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(markup):
    """Strip tags from a job description and tidy the white space."""
    if not markup:
        return ""
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    lines = (re.sub(r"[ \t ]+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def _trim(text):
    text = (text or "").strip()
    if len(text) <= MAX_DESCRIPTION_CHARS:
        return text
    return text[: MAX_DESCRIPTION_CHARS - 3].rstrip() + "..."


def _iso_utc(value):
    """Return an ISO time in UTC ending in Z, from ISO text or epoch milliseconds."""
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)):
            moment = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        else:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return ""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _job(board, job_id, title, location, description, url, published, remote=False):
    return {
        "jobId": f"{board.kind}-{board.slug.lower()}-{job_id}",
        "jobTitle": (title or "").strip(),
        "companyName": board.name,
        "location": (location or "").strip() or ("Remote" if remote else ""),
        "jobDescription": _trim(description),
        "companyUrl": url or "",
        "publishedAt": _iso_utc(published),
        "remote": bool(remote),
        "source": board.kind,
    }


def normalise_greenhouse(board, payload):
    jobs = []
    for item in (payload or {}).get("jobs") or []:
        location = (item.get("location") or {}).get("name", "")
        jobs.append(
            _job(
                board,
                item.get("id"),
                item.get("title"),
                location,
                # Greenhouse escapes the description HTML once more.
                html_to_text(html.unescape(item.get("content") or "")),
                item.get("absolute_url"),
                item.get("first_published") or item.get("updated_at"),
                remote="remote" in location.lower(),
            )
        )
    return jobs


def normalise_lever(board, payload):
    jobs = []
    for item in payload if isinstance(payload, list) else []:
        categories = item.get("categories") or {}
        location = categories.get("location") or ""
        sections = [item.get("descriptionPlain") or html_to_text(item.get("description"))]
        for block in item.get("lists") or []:
            sections.append((block.get("text") or "").strip())
            sections.append(html_to_text(block.get("content")))
        sections.append(item.get("additionalPlain") or "")
        workplace = (item.get("workplaceType") or "").lower()
        jobs.append(
            _job(
                board,
                item.get("id"),
                item.get("text"),
                location,
                "\n".join(section for section in sections if section),
                item.get("hostedUrl"),
                item.get("createdAt"),
                remote=workplace == "remote" or "remote" in location.lower(),
            )
        )
    return jobs


def normalise_ashby(board, payload):
    jobs = []
    for item in (payload or {}).get("jobs") or []:
        if item.get("isListed") is False:
            continue
        location = item.get("location") or ""
        workplace = (item.get("workplaceType") or "").lower()
        jobs.append(
            _job(
                board,
                item.get("id"),
                item.get("title"),
                location,
                item.get("descriptionPlain") or html_to_text(item.get("descriptionHtml")),
                item.get("jobUrl") or item.get("applyUrl"),
                item.get("publishedAt"),
                remote=bool(item.get("isRemote")) or workplace == "remote",
            )
        )
    return jobs


NORMALISERS = {
    "greenhouse": normalise_greenhouse,
    "lever": normalise_lever,
    "ashby": normalise_ashby,
}


def fetch_json(url, timeout=TIMEOUT_SECONDS):
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def matches(job, keyword="", location=""):
    """True when the title fits the typed role and the location fits.

    The role is read by Project/roles.py, which knows that "SWE" and "Software
    Developer" are software engineers and that "front-end" is "frontend".
    The location is read by Project/locations.py, which knows that "SF" is in
    the Bay Area, that "Remote (US)" fits "Remote, US" and that "London,
    United Kingdom" fits "London, UK". A remote search also matches jobs the
    board marks as remote.
    """
    if not roles.title_fits(job, keyword):
        return False
    return locations.location_fits(job, location)


def _load_board(board, fetch):
    started = time.monotonic()
    board, jobs, error = _read_board(board, fetch)
    return board, jobs, error, round(time.monotonic() - started, 2)


def _read_board(board, fetch):
    try:
        payload = fetch(board.url)
    except urllib.error.HTTPError as error:
        return board, None, f"HTTP {error.code}"
    except (OSError, ValueError) as error:
        return board, None, type(error).__name__
    return board, NORMALISERS[board.kind](board, payload), None


def _load_all(boards, fetch, deadline):
    """Load every board at once, giving up on any still loading at the deadline."""
    pool = ThreadPoolExecutor(max_workers=min(len(boards), 8))
    futures = [pool.submit(_load_board, board, fetch) for board in boards]
    wait(futures, timeout=deadline)
    # Leave a slow board's thread to finish on its own instead of waiting for it.
    pool.shutdown(wait=False, cancel_futures=True)
    return [
        future.result() if future.done() else (board, None, "timed out", deadline)
        for board, future in zip(boards, futures)
    ]


def search(boards, keyword="", location="", limit=20, fetch=None, deadline=None):
    """Search every board at once and return matching jobs, newest first.

    One board failing never fails the search. Its problem is reported under
    ``boards`` next to the job count of every board that answered, with the
    seconds each board took so slow boards show up in the deploy logs. A board
    still loading after ``deadline`` seconds is reported as timed out.
    """
    fetch = fetch or fetch_json
    deadline = SEARCH_DEADLINE_SECONDS if deadline is None else deadline
    limit = max(1, min(int(limit), MAX_LIMIT))
    found = []
    report = []
    if boards:
        for board, jobs, error, seconds in _load_all(boards, fetch, deadline):
            if error:
                report.append({"board": board.label, "ok": False, "error": error, "seconds": seconds})
                continue
            hits = [job for job in jobs if matches(job, keyword, location)]
            report.append(
                {
                    "board": board.label,
                    "ok": True,
                    "jobs": len(jobs),
                    "matches": len(hits),
                    "seconds": seconds,
                }
            )
            found.extend(hits)
    found.sort(key=lambda job: job["publishedAt"], reverse=True)
    return {"count": len(found[:limit]), "total": len(found), "jobs": found[:limit], "boards": report}
