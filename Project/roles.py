"""Decide whether a job title fits the role a visitor typed.

The boards and the people searching them name the same job in different ways.
Asking for every typed word in the title meant "Software Developer" found 5
openings where "Software Engineer" found 230, and "SWE", "PM", "UX Designer",
"Back end engineer" and "Python Developer" found none (December 15, 2026, across
the default boards).

A title fits when it holds every typed word, as before, or when it does after
these steps, which only ever add openings:

* Both sides are written one way, so "front-end" is "frontend", "ML" is
  "machine learning" and "SWE" is "software engineer".
* A typed word accepts close forms of itself in the title. Most of these work
  in one direction, so "Data Science" finds data scientists while "Engineer"
  does not find every "Engineering Manager".
* Some roles have a second name ("UX Designer" and "Product Designer"), and
  "or" separates roles, as in "Software Engineer or Data Analyst".
* A language or tool ("Python Developer") may be named in the description
  instead, because titles rarely name one.
"""

from __future__ import annotations

import re
from functools import lru_cache

import skill_match

# Ways of writing one thing, each turned into the first form on both sides.
# Order matters, because later rows see what earlier rows produced.
SAME = (
    ("frontend", "front end"),
    ("backend", "back end"),
    ("fullstack", "full stack"),
    ("devops", "dev ops"),
    ("senior", "sr"),
    ("junior", "jr"),
    ("manager", "mgr", "managers"),
    ("engineer", "engineers"),
    ("developer", "developers", "dev", "programmer", "programmers"),
    ("scientist", "scientists"),
    ("analyst", "analysts"),
    ("designer", "designers"),
    ("intern", "interns", "internship", "internships"),
    ("new grad", "new grads", "new graduate", "new graduates", "graduate", "early career", "entry level"),
    ("ml", "machine learning"),
    ("ai", "artificial intelligence"),
    ("ux", "user experience"),
    ("qa", "quality assurance"),
    ("go", "golang"),
    ("node", "node js", "nodejs"),
    ("react", "react js", "reactjs"),
    ("vue", "vue js", "vuejs"),
    ("software engineer", "swe", "sde", "software developer", "software development engineer"),
    ("software engineering", "software development"),
    ("ml engineer", "mle"),
    ("site reliability engineer", "sre"),
    ("product manager", "pm"),
    ("technical program manager", "tpm"),
    ("customer success manager", "csm"),
    ("sales development representative", "sdr"),
    ("business development representative", "bdr"),
)

# Other title words that satisfy a typed word.
ACCEPTS = {
    "developer": {"engineer"},
    "engineering": {"engineer"},
    "science": {"scientist"},
    "analytics": {"analyst"},
    "management": {"manager"},
    "design": {"designer"},
    "accounting": {"accountant"},
    "recruiting": {"recruiter"},
    "research": {"researcher"},
    "junior": {"grad"},
}
# "Engineering Manager" asks for a manager of engineers, so it must not find a
# "Software Engineer - Mission Manager".
LEADS = {"manager", "director", "head", "vp", "lead"}

# Second names for a role, each tried in place of the typed one.
ALSO = (
    ("ux designer", "product designer"),
    ("ui designer", "product designer"),
    ("ui ux designer", "product designer"),
    ("ux ui designer", "product designer"),
    ("web developer", "frontend engineer"),
    ("web developer", "fullstack engineer"),
)

# Words that say nothing about the role.
FILLER = {"a", "an", "the", "job", "jobs", "role", "roles", "position", "positions", "opening", "openings"}

# Typed words that may be found in the description, with their name in the
# skill_match list. General words such as "security" or "payments" are left
# out, since nearly every description at some companies names them.
TOOLS = {
    "python": "Python", "java": "Java", "javascript": "JavaScript", "typescript": "TypeScript",
    "go": "Go", "rust": "Rust", "c++": "C++", "c#": "C#", "ruby": "Ruby", "php": "PHP",
    "kotlin": "Kotlin", "swift": "Swift", "scala": "Scala", "matlab": "MATLAB", "sql": "SQL",
    "react": "React", "vue": "Vue", "angular": "Angular", "node": "Node.js", "django": "Django",
    "flask": "Flask", "rails": "Rails", "graphql": "GraphQL", "kafka": "Kafka", "spark": "Spark",
    "airflow": "Airflow", "dbt": "dbt", "pytorch": "PyTorch", "tensorflow": "TensorFlow",
    "postgresql": "PostgreSQL", "mongodb": "MongoDB", "snowflake": "Snowflake", "aws": "AWS",
    "gcp": "Google Cloud", "azure": "Azure", "docker": "Docker", "kubernetes": "Kubernetes",
    "terraform": "Terraform", "linux": "Linux", "tableau": "Tableau", "looker": "Looker",
    "salesforce": "Salesforce", "ios": "iOS", "android": "Android",
}


def words(text):
    return re.findall(r"[a-z0-9+#]+", (text or "").lower())


def _swap(text, old, new):
    return re.sub(rf"(?<!\S){re.escape(old)}(?!\S)", new, text)


@lru_cache(maxsize=4096)
def one_way(text):
    """``text`` as lowercase words with every known variant written one way."""
    line = " ".join(words(text))
    for form, *variants in SAME:
        # Longest first, so "new graduates" is read before "graduate" alone.
        for variant in sorted(variants, key=len, reverse=True):
            line = _swap(line, variant, form)
    return line


@lru_cache(maxsize=256)
def readings(keyword):
    """Every way to read the typed role, each as a tuple of words to find."""
    found = []
    for part in re.split(r"\s+or\s+|\|", (keyword or "").strip(), flags=re.IGNORECASE):
        line = one_way(part)
        lines = [line] + [_swap(line, role, other) for role, other in ALSO if _swap(line, role, other) != line]
        for each in lines:
            wanted = tuple(word for word in each.split() if word not in FILLER)
            if wanted and wanted not in found:
                found.append(wanted)
    return tuple(found)


def _accepted(word, wanted):
    if word == "engineering" and LEADS & set(wanted):
        return {word}
    return {word} | ACCEPTS.get(word, set())


def title_fits(job, keyword):
    """True when the job is an opening for the typed role."""
    title = job.get("jobTitle") or ""
    plain = set(words(title))
    if all(word in plain for word in words(keyword)):
        return True
    has = plain | set(one_way(title).split())
    for wanted in readings(keyword):
        missing = [word for word in wanted if not _accepted(word, wanted) & has]
        if all(
            word in TOOLS and skill_match.names_skill(job.get("jobDescription"), TOOLS[word])
            for word in missing
        ):
            return True
    return False
