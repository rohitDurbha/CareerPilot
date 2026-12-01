"""Checks the live openings list on the search page, run through node."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "Project"
SCRIPT = PROJECT / "job_openings.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

# A tiny stand-in for the DOM, enough for render() and to read back what it built.
NODE_RUNNER = r"""
const openings = require(process.argv[1]);
const input = JSON.parse(process.argv[2]);

function makeNode(tag) {
  return {
    tagName: tag, className: '', textContent: '', attributes: {}, childNodes: [],
    get firstChild() { return this.childNodes[0] || null; },
    appendChild(child) { this.childNodes.push(child); return child; },
    removeChild(child) { this.childNodes.splice(this.childNodes.indexOf(child), 1); return child; },
    setAttribute(name, value) { this.attributes[name] = String(value); },
  };
}
const doc = { createElement: makeNode };
function dump(node) {
  return { tag: node.tagName, cls: node.className, text: node.textContent,
           attrs: node.attributes, children: node.childNodes.map(dump) };
}

const container = makeNode('div');
container.appendChild(makeNode('p'));
const shown = openings.render(container, input.data, {
  document: doc, keyword: input.keyword, location: input.location, now: Date.parse(input.now),
});
console.log(JSON.stringify({
  shown,
  tree: dump(container),
  path: openings.openingsPath(input.keyword, input.location),
  labels: input.labels.map((iso) => openings.postedLabel(iso, Date.parse(input.now))),
}));
"""

NOW = "2026-12-01T17:00:00Z"


def run(data, keyword="engineer", location="", labels=()):
    payload = {"data": data, "keyword": keyword, "location": location, "now": NOW, "labels": list(labels)}
    output = subprocess.run(
        ["node", "-e", NODE_RUNNER, str(SCRIPT), json.dumps(payload)],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(output)


JOB = {
    "jobTitle": "Backend Engineer",
    "companyName": "Linear",
    "location": "Remote",
    "companyUrl": "https://jobs.ashbyhq.com/linear/1",
    "publishedAt": "2026-11-28T12:00:00Z",
}


@needs_node
def test_render_lists_each_job_with_a_safe_link():
    result = run({"count": 1, "total": 1, "jobs": [JOB]})
    assert result["shown"] == 1
    summary, listing = result["tree"]["children"]
    assert summary["text"] == "1 live engineer openings from public company job boards."
    (item,) = listing["children"]
    title, meta = item["children"]
    assert title["tag"] == "a" and title["text"] == "Backend Engineer"
    assert title["attrs"] == {
        "href": "https://jobs.ashbyhq.com/linear/1",
        "target": "_blank",
        "rel": "noopener noreferrer",
    }
    assert meta["text"] == "Linear · Remote · Posted 3 days ago"


@needs_node
def test_render_keeps_markup_as_text_and_drops_unsafe_links():
    job = dict(JOB, jobTitle="<img src=x onerror=alert(1)>", companyUrl="javascript:alert(1)")
    result = run({"count": 1, "total": 1, "jobs": [job]})
    title = result["tree"]["children"][1]["children"][0]["children"][0]
    assert title["tag"] == "span" and title["attrs"] == {}
    assert title["text"] == "<img src=x onerror=alert(1)>"


@needs_node
def test_render_says_when_nothing_matches_and_shows_at_most_ten():
    empty = run({"count": 0, "total": 0, "jobs": []}, keyword="pilot", location="Oslo")
    assert empty["tree"]["children"][0]["text"] == (
        "No live pilot openings in Oslo on the job boards we search right now."
    )
    many = run({"count": 12, "total": 40, "jobs": [JOB] * 12})
    assert many["shown"] == 10
    assert many["tree"]["children"][0]["text"].startswith("12 of 40 live engineer openings")
    remote = run({"count": 0, "total": 0, "jobs": []}, keyword="", location=" remote ")
    assert remote["tree"]["children"][0]["text"] == (
        "No live openings that are remote on the job boards we search right now."
    )


@needs_node
def test_path_and_dates():
    result = run({"count": 0, "jobs": []}, keyword=" data & ml ", location="San Jose, CA",
                 labels=["2026-12-01T09:00:00Z", "2026-11-30T10:00:00Z", "2026-08-01T00:00:00Z", "soon"])
    assert result["path"] == "/job_boards?keyword=data%20%26%20ml&location=San%20Jose%2C%20CA&limit=10"
    assert result["labels"] == ["Posted today", "Posted yesterday", "Posted 2026-08-01", ""]


def test_search_page_loads_the_openings_script_after_the_settings():
    html = (PROJECT / "index.html").read_text(encoding="utf-8")
    settings = html.find('<script src="settings.js"></script>')
    openings = html.find('<script src="job_openings.js"></script>')
    assert -1 < settings < openings < html.find("<script>")
    assert "CareerPilotOpenings.load(" in html
    # Job text from other sites must never be written as HTML.
    assert "innerHTML" not in SCRIPT.read_text(encoding="utf-8")
