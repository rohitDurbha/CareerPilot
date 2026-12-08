"""Checks for the keyless resume to job skill match used by the hosted demo."""

import skill_match

RESUME = """
Jane Doe, Software Engineer
Built REST APIs in Python with Flask and FastAPI, stored data in PostgreSQL,
and shipped React and TypeScript front ends. Deployed with Docker on AWS.
"""

JOB = """
We are hiring an engineer who knows Python, Go, and Kubernetes. You will work
with PostgreSQL, Kafka and React. Experience with AWS is a plus.
"""


def test_finds_skills_in_order_of_first_mention():
    assert skill_match.find_skills(JOB) == [
        "Python", "Go", "Kubernetes", "PostgreSQL", "Kafka", "React", "AWS",
    ]


def test_match_counts_the_share_of_the_jobs_skills_the_resume_names():
    result = skill_match.match(RESUME, JOB)
    assert result["skillsWanted"] == 7
    assert result["matchedSkills"] == ["Python", "PostgreSQL", "React", "AWS"]
    assert result["missingSkills"] == ["Go", "Kubernetes", "Kafka"]
    assert result["skillMatch"] == 57


def test_a_job_naming_no_listed_skill_has_no_score():
    result = skill_match.match(RESUME, "Join our friendly team and help customers.")
    assert result == {"skillMatch": None, "skillsWanted": 0, "matchedSkills": [], "missingSkills": []}


def test_words_inside_other_words_do_not_count():
    # Java is not JavaScript, SQL is not PostgreSQL, Go is not Google.
    assert skill_match.find_skills("JavaScript and PostgreSQL at Google") == ["JavaScript", "PostgreSQL"]


def test_symbols_are_part_of_a_skill_name():
    assert skill_match.find_skills("C++, C#, ASP.NET, CI/CD and Node.js.") == [
        "C++", "C#", ".NET", "CI/CD", "Node.js",
    ]


def test_everyday_words_are_not_skills():
    text = "You excel at writing, react quickly, move swiftly, and we raised a Series C, with security in mind."
    assert skill_match.find_skills(text) == []


def test_case_sensitive_names_still_match_the_language():
    assert skill_match.find_skills("Experience with Swift, Rust and Excel") == ["Swift", "Rust", "Excel"]


def test_lists_are_capped_at_six():
    job = "Python, Java, TypeScript, Ruby, PHP, Kotlin, Scala, Docker"
    result = skill_match.match("", job)
    assert result["skillMatch"] == 0
    assert len(result["missingSkills"]) == skill_match.MAX_SKILLS


def test_rank_openings_puts_the_best_matches_first_and_unscored_jobs_last():
    jobs = [
        {"jobId": "a", "companyName": "Acme", "jobDescription": "Kubernetes and Kafka"},
        {"jobId": "b", "companyName": "Acme", "jobDescription": "Nothing technical here"},
        {"jobId": "c", "companyName": "Acme", "jobDescription": "Python and React"},
        {"jobId": "d", "companyName": "Acme", "jobDescription": "Python and Kafka"},
    ]
    ranked = skill_match.rank_openings(RESUME, jobs)
    assert [job["jobId"] for job in ranked["jobs"]] == ["c", "d", "a", "b"]
    assert ranked["jobs"][0]["skillMatch"] == 100
    assert ranked["jobs"][-1]["skillMatch"] is None
    assert "Flask" in ranked["resumeSkills"]
    # The job fields the page already reads are kept.
    assert ranked["jobs"][0]["companyName"] == "Acme"


def test_the_hiring_companys_own_name_is_not_a_required_skill():
    jobs = [{"jobId": "f", "companyName": "Figma", "jobDescription": "Help Figma grow. Python required."}]
    job = skill_match.rank_openings(RESUME, jobs)["jobs"][0]
    assert job["missingSkills"] == []
    assert job["skillMatch"] == 100
