"""Match a resume against a job description by the skills both of them name.

This needs no key, account or model, so the hosted demo can show every visitor
how their own resume lines up with real openings even in mock mode, when the
Groq scorer in ``resume_scoring.py`` is not switched on. It is deliberately
simple and honest about it. A job's required skills are the skills from a fixed
list below that its description names, and the match is the share of those the
resume also names. Experience and education are left to the Groq scorer.

Each entry is a display name followed by the phrases that count as that skill.
Phrases are matched as whole words without regard to case, except phrases
starting with ``=``, which must match case exactly (so ``Swift`` the language
is found but "swift" the adjective is not).
"""

from __future__ import annotations

import re
from functools import lru_cache

MAX_SKILLS = 6

SKILLS = (
    # Languages
    ("Python", ("python",)),
    ("Java", ("java",)),
    ("JavaScript", ("javascript", "ecmascript")),
    ("TypeScript", ("typescript",)),
    ("Go", ("golang", "=Go,", "=Go/", "=Go)", "=Go and", "=Go or", "=in Go")),
    ("Rust", ("=Rust",)),
    ("C++", ("c++", "cpp")),
    ("C#", ("c#", "csharp")),
    ("Ruby", ("ruby",)),
    ("PHP", ("php",)),
    ("Kotlin", ("kotlin",)),
    ("Swift", ("=Swift", "swiftui")),
    ("Scala", ("scala",)),
    ("R", ("=R,", "=R/", "=R or", "rstudio")),
    ("MATLAB", ("matlab",)),
    ("Bash", ("bash", "shell scripting")),
    ("SQL", ("sql",)),
    ("HTML", ("html", "html5")),
    ("CSS", ("css", "sass", "scss")),
    # Frameworks and libraries
    ("React", ("=React", "react.js", "reactjs")),
    ("React Native", ("react native",)),
    ("Next.js", ("next.js", "nextjs")),
    ("Vue", ("vue", "vue.js", "vuejs")),
    ("Angular", ("angular",)),
    ("Node.js", ("node.js", "nodejs", "node")),
    ("Express", ("express.js", "expressjs")),
    ("Django", ("django",)),
    ("Flask", ("flask",)),
    ("FastAPI", ("fastapi",)),
    ("Spring", ("spring boot", "spring framework")),
    ("Rails", ("rails", "ruby on rails")),
    (".NET", (".net", "asp.net", "dotnet")),
    ("GraphQL", ("graphql",)),
    ("REST APIs", ("rest api", "rest apis", "restful")),
    ("gRPC", ("grpc",)),
    ("Kafka", ("kafka",)),
    ("Spark", ("=Spark", "apache spark", "pyspark")),
    ("Hadoop", ("hadoop",)),
    ("Airflow", ("airflow",)),
    ("dbt", ("dbt",)),
    ("pandas", ("pandas",)),
    ("NumPy", ("numpy",)),
    ("scikit-learn", ("scikit-learn", "sklearn")),
    ("TensorFlow", ("tensorflow",)),
    ("PyTorch", ("pytorch",)),
    ("Hugging Face", ("hugging face", "huggingface")),
    # Data stores
    ("PostgreSQL", ("postgresql", "postgres")),
    ("MySQL", ("mysql",)),
    ("MongoDB", ("mongodb", "mongo")),
    ("Redis", ("redis",)),
    ("Elasticsearch", ("elasticsearch", "opensearch")),
    ("DynamoDB", ("dynamodb",)),
    ("Cassandra", ("cassandra",)),
    ("Snowflake", ("snowflake",)),
    ("BigQuery", ("bigquery",)),
    ("Redshift", ("redshift",)),
    ("Databricks", ("databricks",)),
    # Cloud and infrastructure
    ("AWS", ("aws", "amazon web services")),
    ("Google Cloud", ("gcp", "google cloud")),
    ("Azure", ("azure",)),
    ("Docker", ("docker",)),
    ("Kubernetes", ("kubernetes", "k8s")),
    ("Terraform", ("terraform",)),
    ("Linux", ("linux", "unix")),
    ("CI/CD", ("ci/cd", "continuous integration", "continuous delivery", "continuous deployment")),
    ("Git", ("git", "github", "gitlab")),
    ("Distributed systems", ("distributed systems", "distributed system")),
    ("Microservices", ("microservices", "microservice")),
    ("Observability", ("observability", "prometheus", "grafana", "datadog")),
    # Data, AI and analysis
    ("Machine learning", ("machine learning",)),
    ("Deep learning", ("deep learning",)),
    ("NLP", ("nlp", "natural language processing")),
    ("Computer vision", ("computer vision",)),
    ("LLMs", ("llm", "llms", "large language model", "large language models")),
    ("Statistics", ("statistics", "statistical")),
    ("A/B testing", ("a/b testing", "a/b tests", "experimentation")),
    ("Data modeling", ("data modeling", "data modelling")),
    ("ETL", ("etl", "elt", "data pipelines", "data pipeline")),
    ("Data visualization", ("data visualization", "data visualisation")),
    ("Tableau", ("tableau",)),
    ("Power BI", ("power bi", "powerbi")),
    ("Looker", ("looker",)),
    ("Excel", ("=Excel", "microsoft excel")),
    # Security, mobile and testing
    ("Security", ("application security", "information security", "cybersecurity", "security engineering", "appsec", "infosec")),
    ("iOS", ("ios",)),
    ("Android", ("android",)),
    ("Testing", ("unit testing", "test automation", "automated testing", "pytest", "jest", "selenium", "cypress")),
    # Design and product
    ("Figma", ("figma",)),
    ("UX design", ("ux", "user experience", "interaction design")),
    ("User research", ("user research", "usability testing")),
    ("Product management", ("product management", "product roadmap", "roadmapping")),
    ("Agile", ("agile", "scrum")),
    ("Jira", ("jira",)),
    # Business and finance
    ("Salesforce", ("salesforce",)),
    ("SEO", ("seo",)),
    ("Accounting", ("accounting", "gaap")),
    ("Financial modeling", ("financial modeling", "financial modelling")),
    ("Payments", ("payments", "payment processing")),
)


def _pattern(phrase):
    exact = phrase.startswith("=")
    text = phrase[1:] if exact else phrase
    # Whole words only, where a word may hold + # . / so C++, C#, .NET and
    # CI/CD are single words, while a trailing full stop still ends a word.
    body = re.escape(text)
    regex = rf"(?<![A-Za-z0-9+#])(?<![A-Za-z0-9]\.){body}(?![A-Za-z0-9+#])(?!\.[A-Za-z0-9])"
    return re.compile(regex, 0 if exact else re.IGNORECASE)


@lru_cache(maxsize=1)
def _compiled():
    return tuple((name, tuple(_pattern(p) for p in phrases)) for name, phrases in SKILLS)


def find_skills(text):
    """Return the skills ``text`` names, in the order they first appear."""
    text = text or ""
    found = []
    for name, patterns in _compiled():
        positions = [m.start() for p in patterns for m in [p.search(text)] if m]
        if positions:
            found.append((min(positions), name))
    return [name for _, name in sorted(found)]


def names_skill(text, skill):
    """True when ``text`` names the one listed skill."""
    patterns = next(patterns for name, patterns in _compiled() if name == skill)
    return any(pattern.search(text or "") for pattern in patterns)


def match(resume_text, job_description, ignore="", resume_skills=None):
    """Compare a resume with one job description.

    ``skillMatch`` is the share of the job's named skills that the resume also
    names, from 0 to 100, or None when the description names none of the
    skills on the list. Up to six matched and six missing skills are returned,
    in the order the job lists them. ``resume_skills`` may carry the skills
    already found in the resume, so ranking many jobs reads the resume once.
    """
    wanted = [skill for skill in find_skills(job_description) if skill.lower() != ignore]
    have = set(find_skills(resume_text) if resume_skills is None else resume_skills)
    matched = [skill for skill in wanted if skill in have]
    missing = [skill for skill in wanted if skill not in have]
    score = round(100 * len(matched) / len(wanted)) if wanted else None
    return {
        "skillMatch": score,
        "skillsWanted": len(wanted),
        "matchedSkills": matched[:MAX_SKILLS],
        "missingSkills": missing[:MAX_SKILLS],
    }


def rank_openings(resume_text, jobs):
    """Add a skill match to each job and sort the best matches first.

    Jobs that name no listed skill keep their place after every scored job,
    and ties keep the order they came in, which is newest first from the boards.
    A skill that is also the hiring company's name (Figma at Figma) is left
    out, since every one of that company's postings names it.
    """
    resume_skills = find_skills(resume_text)
    ranked = []
    for index, job in enumerate(jobs):
        company = (job.get("companyName") or "").strip().lower()
        result = match(resume_text, job.get("jobDescription") or "", ignore=company, resume_skills=resume_skills)
        ranked.append((result["skillMatch"] is None, -(result["skillMatch"] or 0), index, {**job, **result}))
    ranked.sort(key=lambda item: item[:3])
    return {"resumeSkills": resume_skills, "jobs": [item[3] for item in ranked]}
