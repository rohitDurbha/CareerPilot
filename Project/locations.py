"""Decide whether a job board location fits the location a visitor typed.

The search form asks for a place such as "San Francisco, CA" or "Remote, US",
while the boards write the same places in many ways ("San Francisco",
"SF, NYC", "US-Remote", "Remote (US)", "London, United Kingdom"). Looking for
the typed text inside the board's text missed most of them, so a search for
"Remote, US" or "London, UK" found nothing at all.

Here both sides become lowercase words without accents or punctuation. The
typed place is looked up in a few groups of names that mean the same area
(a metro such as the Bay Area, a US state or a country), and the job fits
when its location names any place in a matching group. A place outside every
group still matches when its words appear in the job's location. A remote
search keeps only remote jobs, and a region after it ("Remote, US") keeps the
remote jobs in that region or with no region named.
"""

from __future__ import annotations

import re
import unicodedata

# Places that sit in one metro area. Typing any of them finds jobs in all of
# them, so "San Jose, CA" finds openings in San Francisco and Palo Alto.
METROS = {
    "bay area": [
        "bay area", "sf bay area", "san francisco", "sf", "south san francisco",
        "san jose", "palo alto", "mountain view", "sunnyvale", "menlo park",
        "oakland", "redwood city", "san mateo", "santa clara", "cupertino",
        "berkeley", "fremont",
    ],
    "new york": ["new york", "new york city", "nyc", "ny", "brooklyn", "manhattan"],
    "seattle": ["seattle", "sea", "bellevue", "redmond", "kirkland"],
    "chicago": ["chicago", "chi"],
    "los angeles": ["los angeles", "santa monica", "culver city"],
    "washington dc": ["washington dc", "washington d c", "dc", "d c"],
    "bengaluru": ["bengaluru", "bangalore"],
    "sao paulo": ["sao paulo"],
}

# US states whose two letter code is also a common English word are left out
# of the code lookup, because "Remote in the US" or "London OR Dublin" would
# otherwise name Indiana and Oregon. Their full names still work.
US_STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas",
    "CA": "california", "CO": "colorado", "CT": "connecticut", "DE": "delaware",
    "FL": "florida", "GA": "georgia", "HI": "hawaii", "ID": "idaho",
    "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland",
    "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska",
    "NV": "nevada", "NH": "new hampshire", "NJ": "new jersey",
    "NM": "new mexico", "NY": "new york", "NC": "north carolina",
    "ND": "north dakota", "OH": "ohio", "OK": "oklahoma", "OR": "oregon",
    "PA": "pennsylvania", "RI": "rhode island", "SC": "south carolina",
    "SD": "south dakota", "TN": "tennessee", "TX": "texas", "UT": "utah",
    "VT": "vermont", "VA": "virginia", "WA": "washington",
    "WV": "west virginia", "WI": "wisconsin", "WY": "wyoming",
}

# Metros that lie in a state, so "California" also finds "SF" and "Palo Alto".
STATE_METROS = {
    "CA": ["bay area", "los angeles"],
    "NY": ["new york"],
    "WA": ["seattle"],
    "IL": ["chicago"],
}

COUNTRIES = {
    "us": {
        "names": ["us", "usa", "u s", "u s a", "united states", "united states of america"],
        "metros": ["bay area", "new york", "seattle", "chicago", "los angeles", "washington dc"],
        "us_states": True,
    },
    "uk": {
        "names": ["uk", "u k", "united kingdom", "england", "britain", "great britain", "scotland", "wales"],
        "places": ["london", "manchester", "edinburgh"],
    },
    "canada": {"names": ["canada"], "places": ["toronto", "vancouver", "montreal", "ottawa"]},
    "india": {
        "names": ["india"],
        "metros": ["bengaluru"],
        "places": ["hyderabad", "mumbai", "delhi", "new delhi", "pune", "chennai", "gurgaon", "gurugram", "noida"],
    },
    "ireland": {"names": ["ireland"], "places": ["dublin"]},
    "germany": {"names": ["germany", "deutschland"], "places": ["berlin", "munich", "hamburg"]},
    "france": {"names": ["france"], "places": ["paris"]},
    "spain": {"names": ["spain"], "places": ["madrid", "barcelona"]},
    "australia": {"names": ["australia"], "places": ["sydney", "melbourne"]},
    "japan": {"names": ["japan"], "places": ["tokyo"]},
    "brazil": {"names": ["brazil", "brasil"], "metros": ["sao paulo"]},
    "mexico": {"names": ["mexico"], "places": ["mexico city"]},
}

REMOTE_WORDS = {"remote", "anywhere", "wfh"}
# Words that only join places together in a typed or listed location.
FILLER_WORDS = {"in", "the", "only", "or", "and", "based", "hq", "hybrid", "office"}
PART_SEPARATORS = re.compile(r"[,;/|•()\-–]|\bor\b", re.IGNORECASE)
# A state code counts only right after a comma, as in "Denver, CO", so the
# "OR" in "London OR Dublin" is never read as Oregon.
STATE_CODE = re.compile(r"([^,;•/]*),\s*([A-Z]{2})(?=$|[\s,;)•])")
AMBIGUOUS_CODES = {"IN", "OR", "ME", "HI", "OK", "DE", "LA", "MA", "CO", "ID", "AL", "PA", "OH", "US"}


def words(text):
    """Lowercase words without accents, so "São Paulo" reads as "sao paulo"."""
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.findall(r"[a-z0-9]+", plain.lower())


def _has_phrase(haystack, phrase):
    needle = words(phrase)
    size = len(needle)
    return size > 0 and any(haystack[i : i + size] == needle for i in range(len(haystack) - size + 1))


def _state_codes(location):
    """Two letter US state codes written after a place, as in "Denver, CO"."""
    found = set()
    for place, code in STATE_CODE.findall(location or ""):
        # "Toronto, CA" means Canada, so a code after a place abroad is skipped.
        if code in US_STATES and not _abroad(words(place)):
            found.add(code)
    return found


def _abroad(place_words):
    for country, entry in COUNTRIES.items():
        if country == "us":
            continue
        if any(_has_phrase(place_words, place) for place in _country_places(country)):
            return True
    return False


def _metro_places(name):
    return METROS.get(name, [])


def _country_places(country):
    entry = COUNTRIES[country]
    places = list(entry["names"]) + list(entry.get("places", []))
    for metro in entry.get("metros", []):
        places += _metro_places(metro)
    return places


def _groups_for(phrase):
    """Every way of writing the area a typed phrase names, or None if unknown.

    Returns a pair of the place names to look for and the US state codes that
    also count, such as {"CA"} for "California".
    """
    typed = " ".join(words(phrase))
    if not typed:
        return None
    for country, entry in COUNTRIES.items():
        if typed in entry["names"]:
            codes = set(US_STATES) if entry.get("us_states") else set()
            places = _country_places(country) + (list(US_STATES.values()) if codes else [])
            return places, codes
    for code, name in US_STATES.items():
        # A bare two letter code only counts when it is not an everyday word.
        if typed == name or (typed == code.lower() and code not in AMBIGUOUS_CODES):
            places = [name]
            for metro in STATE_METROS.get(code, []):
                places += _metro_places(metro)
            return places, {code}
    for places in METROS.values():
        if typed in places:
            return list(places), set()
    for entry in COUNTRIES.values():
        if typed in entry.get("places", []):
            return [typed], set()
    return None


def _place_fits(phrase, job_words, job_codes):
    group = _groups_for(phrase)
    if group is None:
        return _has_phrase(job_words, phrase)
    places, codes = group
    return bool(job_codes & codes) or any(_has_phrase(job_words, place) for place in places)


def _parts(text):
    """The places a location lists, without remote and joining words."""
    found = []
    for part in PART_SEPARATORS.split(text or ""):
        kept = [word for word in words(part) if word not in REMOTE_WORDS and word not in FILLER_WORDS]
        if kept:
            found.append(" ".join(kept))
    return found


def _is_remote(job, job_words):
    return bool(job.get("remote")) or any(word in REMOTE_WORDS for word in job_words)


def location_fits(job, wanted):
    """True when the job's location fits the location a visitor typed."""
    wanted = (wanted or "").strip()
    if not words(wanted):
        return True
    location = job.get("location") or ""
    job_words = words(location)
    job_codes = _state_codes(location)
    wanted_words = words(wanted)
    regions = _parts(wanted)

    if any(word in REMOTE_WORDS for word in wanted_words):
        if not _is_remote(job, job_words):
            return False
        # "Remote" alone, or a remote job that names no region at all.
        if not regions or not _parts(location):
            return True
        return any(_place_fits(region, job_words, job_codes) for region in regions)

    # The whole phrase first, so "Washington, DC" is not read as the state,
    # then the place before the first comma, so "San Jose, CA" means the city.
    candidates = [wanted] + regions[:1]
    if any(_place_fits(candidate, job_words, job_codes) for candidate in candidates if _groups_for(candidate)):
        return True
    if _has_phrase(job_words, wanted):
        return True
    return bool(regions) and _groups_for(regions[0]) is None and _has_phrase(job_words, regions[0])
