"""Checks that a typed role finds the titles the job boards really use.

The titles were listed on the default boards on December 15, 2026.
"""

import pytest

import job_boards
import roles
import skill_match


def fits(title, keyword, description=""):
    return roles.title_fits({"jobTitle": title, "jobDescription": description}, keyword)


@pytest.mark.parametrize(
    "keyword, title",
    [
        ("Software Developer", "Software Engineer, Android"),
        ("SWE", "Backend Software Engineer - Infrastructure"),
        ("software engineers", "Software Engineer - Edge"),
        ("Software Engineering", "Software Engineer"),
        ("Sr Software Engineer", "Senior Software Engineer, Substrate"),
        ("Back end engineer", "Backend Engineer, Link"),
        ("Front-end Developer", "Frontend Engineer, UI Platform"),
        ("Frontend Engineer", "Senior Front End Software Engineer - Application Development"),
        ("Fullstack Developer", "Full-Stack Software Engineer, Communication Tools"),
        ("Full Stack Engineer", "Applied AI Engineer, Fullstack"),
        ("Web Developer", "Full Stack Engineer, Link"),
        ("Machine Learning Engineer", "ML Engineer Manager, AI Conversation Platform"),
        ("ML Engineer", "Machine Learning Engineer, Transaction Risk"),
        ("Data Scientists", "PhD Data Scientist, Intern"),
        ("Data Science", "Data Scientist, Marketing"),
        ("PM", "Product Manager, Billing"),
        ("Product Management", "Product Manager, Identity"),
        ("UX Designer", "Product Designer, Growth"),
        ("UI/UX Designer", "Product Designer, CMS"),
        ("SRE", "Site Reliability Engineer - US Government"),
        ("Internship", "Software Engineer Intern (Summer 2027)"),
        ("Software Engineer Intern", "Forward Deployed Software Engineer, Internship"),
        ("Entry Level Software Engineer", "Forward Deployed Software Engineer, New Grad - Commercial"),
        ("New Grad Software Engineer", "Software Engineer, Early Career — Immediate Start"),
        ("SDR", "Sales Development Representative, Japan"),
        ("Accounting", "Senior Revenue Accountant"),
        ("Data Analyst jobs", "Data Analyst"),
        # The search box suggests exactly this text.
        ("Software Engineer or Data Analyst", "Data Analyst, Intern"),
        ("Software Engineer or Data Analyst", "Software Engineer"),
    ],
)
def test_the_same_role_in_other_words(keyword, title):
    assert fits(title, keyword)


@pytest.mark.parametrize(
    "keyword, title",
    [
        ("Engineer", "Account Executive, Startups"),
        ("Engineer", "Engineering Manager, Payments"),
        ("Engineering Manager", "Software Engineer - Mission Manager"),
        ("Software Developer", "Partner Development Manager, Alliances and Channels"),
        ("Software Engineer", "Security Engineer, Privy"),
        ("Product Manager", "Product Designer"),
        ("Data Scientist", "Data Analyst"),
        ("UX Designer", "Motion Designer 3D, Stripe Identity"),
        ("Web Developer", "Backend Engineer, Link"),
        ("Software Engineer or Data Analyst", "Product Manager"),
        ("Java Developer", "Frontend Engineer, Link"),
    ],
)
def test_other_roles_stay_out(keyword, title):
    assert not fits(title, keyword)


def test_a_language_may_be_named_in_the_description():
    assert fits("Backend Engineer, Link", "Python Developer", "You write Python and SQL.")
    assert not fits("Backend Engineer, Link", "Python Developer", "You write Ruby.")
    assert not fits("Backend Engineer, Link", "Java Developer", "You write JavaScript.")
    # The rest of the role still has to be in the title.
    assert not fits("Account Executive", "Python Developer", "We sell Python hosting.")


def test_every_word_in_the_title_still_matches_and_no_role_matches_all():
    assert fits("Learning Lead, Machine Shop", "machine learning")
    assert fits("Anything", "")
    assert fits("Anything", None)


def test_a_role_of_only_filler_words_finds_nothing():
    assert not fits("Data Analyst", "jobs")


def test_every_tool_is_a_listed_skill():
    names = {name for name, _ in skill_match.SKILLS}
    assert set(roles.TOOLS.values()) <= names


def test_board_search_uses_the_role_reading():
    job = {"jobTitle": "Software Engineer", "location": "San Francisco", "jobDescription": ""}
    assert job_boards.matches(job, "Software Developer", "San Jose, CA")
    assert not job_boards.matches(job, "Software Developer", "London, UK")
