"""Location matching, checked against location strings the default job boards
really used on December 13, 2026."""

import pytest

import job_boards
import locations


def job(location, remote=None):
    if remote is None:
        remote = "remote" in location.lower()
    return {"jobTitle": "Software Engineer", "location": location, "remote": remote}


@pytest.mark.parametrize(
    "wanted, location",
    [
        ("San Francisco, CA", "San Francisco"),
        ("San Francisco, CA", "SF, NYC"),
        ("San Francisco, CA", "San Francisco, CA • New York, NY • United States"),
        ("San Francisco, CA", "San Francisco, California"),
        ("San Francisco, CA", "US-San Francisco"),
        ("San Jose, CA", "Palo Alto, CA"),
        ("Bay Area", "South San Francisco, CA"),
        ("New York, NY", "New York, NY (HQ)"),
        ("New York, NY", "NYC-Privy"),
        ("NYC", "New York, Chicago, Seattle, San Francisco"),
        ("Seattle, WA", "SEA, SF, NYC, CHI"),
        ("Washington, DC", "Washington, D.C."),
        ("London, UK", "London, United Kingdom"),
        ("London, UK", "London, England"),
        ("Bangalore", "Bengaluru, India"),
        ("Sao Paulo", "São Paulo, Brazil"),
        ("Toronto, Canada", "Toronto, ON"),
        ("Canada", "Toronto, CA"),
        ("Denver, CO", "Denver, CO"),
        ("United States", "New York, NY"),
        ("USA", "Chicago, IL; New York, NY; San Francisco, CA"),
        ("US", "US / Canada"),
        ("California", "SF"),
        ("CA", "Palo Alto, CA"),
        ("UK", "London"),
        ("Canada", "US-Remote; US-Chicago; US-Atlanta; CA-Toronto; CA-Remote"),
        ("Remote", "Remote (US)"),
        ("Remote, US", "Remote (US)"),
        ("Remote, US", "US-Remote"),
        ("Remote US", "Remote - US"),
        ("remote in the US", "Seattle, San Francisco, New York, Chicago, Atlanta, Remote in the US, Canada"),
        ("Remote, US", "Remote"),
        ("san francisco", "San Francisco, CA"),
    ],
)
def test_typed_locations_find_board_locations(wanted, location):
    assert locations.location_fits(job(location), wanted)


@pytest.mark.parametrize(
    "wanted, location, remote",
    [
        ("San Francisco, CA", "New York, NY", False),
        ("San Jose, CA", "Seattle, WA", False),
        ("London, UK", "Dublin", False),
        ("United States", "London OR Dublin", False),
        ("United States", "Latin America", False),
        ("USA", "Toronto, ON", False),
        ("Remote", "San Francisco, CA", False),
        ("Remote, US", "London", True),
        ("Remote, US", "Remote - Europe", True),
        ("Remote US", "New York, NY", False),
        ("UK", "Dublin, Ireland", False),
        ("California", "Toronto, CA", False),
        ("United States", "Toronto, CA", False),
        ("Denver, CO", "Chicago, IL", False),
        ("New York", "N/A", False),
    ],
)
def test_other_places_are_left_out(wanted, location, remote):
    assert not locations.location_fits(job(location, remote), wanted)


def test_blank_location_matches_everything():
    assert locations.location_fits(job("Tokyo"), "")
    assert locations.location_fits(job(""), "  ")


def test_remote_flag_counts_without_the_word():
    assert locations.location_fits({"location": "Anywhere", "remote": True}, "Remote, US")
    assert locations.location_fits({"location": "", "remote": True}, "remote")


def test_words_drop_accents_and_punctuation():
    assert locations.words("São Paulo, D.C.") == ["sao", "paulo", "d", "c"]


def test_search_uses_the_location_rules():
    jobs = [job("Remote (US)"), job("SF, NYC"), job("London")]
    assert [j["location"] for j in jobs if job_boards.matches(j, "engineer", "Remote, US")] == ["Remote (US)"]
    assert [j["location"] for j in jobs if job_boards.matches(j, "engineer", "San Francisco, CA")] == ["SF, NYC"]


def test_job_boards_route_reads_a_typed_region(monkeypatch, backend):
    """The live check's "Remote, US" query reaches the matcher intact."""
    import dataclasses

    postings = {
        "jobs": [
            {"id": str(n), "title": "Software Engineer", "location": place, "isRemote": remote,
             "jobUrl": f"https://jobs.example/{n}", "publishedAt": "2026-12-01T00:00:00Z"}
            for n, (place, remote) in enumerate([("Remote (US)", True), ("London", True), ("Dublin", False)])
        ]
    }
    monkeypatch.setattr(backend, "settings", dataclasses.replace(backend.settings, job_boards="ashby:example"))
    monkeypatch.setattr(job_boards, "fetch_json", lambda url: postings)
    path = "/job_boards?keyword=engineer&location=Remote%2C+US&limit=5"
    body = backend.app.test_client().get(path).get_json()
    assert body["received"]["location"] == "Remote, US"
    assert [job["location"] for job in body["jobs"]] == ["Remote (US)"]
