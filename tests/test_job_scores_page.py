"""Checks the dashboard's score breakdown rows in Project/job_scores.js, run through node."""

import json
import shutil
import subprocess

import pytest

from conftest import PROJECT

import mock_workflows
import resume_scoring

SCRIPT = PROJECT / "job_scores.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

NODE_RUNNER = r"""
const scores = require(process.argv[1]);
const input = JSON.parse(process.argv[2]);

function makeNode(tag) {
  return {
    tagName: tag, className: '', textContent: '', attributes: {}, childNodes: [],
    appendChild(child) { this.childNodes.push(child); return child; },
    setAttribute(name, value) { this.attributes[name] = String(value); },
  };
}
const doc = { createElement: makeNode };
function dump(node) {
  return { tag: node.tagName, cls: node.className, text: node.textContent,
           attrs: node.attributes, children: node.childNodes.map(dump) };
}
const sorted = input.jobs.slice().sort(scores.byScore).map((job) => job.jobId);
console.log(JSON.stringify({
  rows: input.jobs.map((job) => dump(scores.renderRow(job, { document: doc }))),
  sorted,
  parts: scores.PARTS,
}));
"""


def run(jobs):
    output = subprocess.run(
        ["node", "-e", NODE_RUNNER, str(SCRIPT), json.dumps({"jobs": jobs})],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(output)


def find(node, cls):
    """Every node under ``node`` whose class list holds ``cls``."""
    found = [node] if cls in node["cls"].split() else []
    for child in node["children"]:
        found += find(child, cls)
    return found


def test_weights_match_the_backend():
    parts = run([])["parts"]
    assert {part["key"]: part["weight"] for part in parts} == resume_scoring.WEIGHTS


def test_sample_jobs_show_the_score_with_its_breakdown():
    jobs = mock_workflows.latest_jobs(10)
    result = run(jobs)
    first = next(row for row, job in zip(result["rows"], jobs) if job["jobId"] == "mock-1001")
    score_cell = first["children"][3]
    assert "score-high" in score_cell["cls"]
    assert find(score_cell, "score-total")[0]["text"] == "91%"
    parts = find(score_cell, "score-part")
    assert [p["children"][0]["text"] for p in parts] == ["Skills", "Experience", "Education"]
    assert [p["children"][2]["text"] for p in parts] == ["95", "88", "85"]
    assert find(score_cell, "score-bar-fill")[0]["attrs"]["style"] == "width:95%"
    assert parts[0]["attrs"]["title"] == "Skills counts for 50% of the score"
    assert find(score_cell, "skills-matched")[0]["text"] == "Has SQL, Python, dashboards, reporting"
    assert find(score_cell, "skills-missing")[0]["text"] == "Missing A/B testing"
    assert find(score_cell, "score-summary")[0]["text"].startswith("Strong SQL")


def test_unscored_jobs_say_so_and_sort_last_instead_of_a_made_up_score():
    jobs = [
        {"jobId": "none", "jobTitle": "No score"},
        {"jobId": "low", "resumeScore": 40},
        {"jobId": "zero", "resumeScore": 0},
        {"jobId": "high", "resumeScore": 95},
    ]
    result = run(jobs)
    assert result["sorted"] == ["high", "low", "zero", "none"]
    cell = result["rows"][0]["children"][3]
    assert "score-none" in cell["cls"]
    assert find(cell, "score-total")[0]["text"] == "Not scored"
    assert find(cell, "score-parts") == []
    assert find(result["rows"][2]["children"][3], "score-total")[0]["text"] == "0%"


def test_job_text_stays_text_and_unsafe_links_are_dropped():
    markup = '<img src=x onerror="alert(1)">'
    result = run([{
        "jobId": "x", "jobTitle": markup, "companyName": markup, "jobDescription": markup * 10,
        "resumeScore": 80, "scoreSummary": markup, "matchedSkills": [markup, 5, ""],
        "scoreBreakdown": {"skills": "250", "experience": None, "education": "abc"},
        "companyUrl": "javascript:alert(1)",
    }])
    row = result["rows"][0]
    assert row["children"][0]["children"][0]["text"] == markup
    score_cell = row["children"][3]
    parts = find(score_cell, "score-part")
    assert [(p["children"][0]["text"], p["children"][2]["text"]) for p in parts] == [("Skills", "100")]
    assert find(score_cell, "skills-matched")[0]["text"] == "Has " + markup
    assert find(row, "apply-btn") == find(row, "train-btn")
    train = find(row, "train-btn")[0]
    assert train["attrs"]["data-title"] == "%3Cimg%20src%3Dx%20onerror%3D%22alert(1)%22%3E"


def test_description_toggle_and_apply_link():
    long_text = "word " * 60
    result = run([{"jobId": "a", "jobDescription": long_text.strip(), "companyUrl": "https://jobs.example/a"}])
    row = result["rows"][0]
    short = find(row, "desc-short")[0]["text"]
    assert short.endswith("...") and len(short) <= 113
    assert find(row, "desc-full")[0]["attrs"]["style"] == "display:none;"
    assert find(row, "toggle-desc")[0]["text"].endswith("Show more")
    apply = [node for node in find(row, "apply-btn") if node["tag"] == "a"][0]
    assert apply["attrs"]["href"] == "https://jobs.example/a"
    assert apply["attrs"]["rel"] == "noopener noreferrer"

    short_job = run([{"jobId": "b", "jobDescription": "Short."}])["rows"][0]
    assert find(short_job, "toggle-desc") == []


def test_dashboard_loads_the_script_and_no_longer_invents_scores():
    html = (PROJECT / "dashboard.html").read_text(encoding="utf-8")
    assert '<script src="job_scores.js"></script>' in html
    assert "CareerPilotScores.renderRow(job)" in html
    assert "Math.random" not in html
    assert "insertAdjacentHTML" not in html
