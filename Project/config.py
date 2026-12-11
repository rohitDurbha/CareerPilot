"""Settings for the CareerPilot Flask backend, read from environment variables.

Values can come from the real environment or from a ``Project/.env`` file.
Copy ``Project/.env.example`` to ``Project/.env`` and fill it in for local work.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from job_boards import DEFAULT_JOB_BOARDS

ENV_FILE = Path(__file__).resolve().parent / ".env"

DEFAULT_MONGO_URI = "mongodb://localhost:27017"
DEFAULT_MONGO_DB = "scrapped_jobs"
DEFAULT_MONGO_COLLECTION = "Careerpilot"
DEFAULT_PORT = 5001

# Origins allowed to call the backend when CAREERPILOT_ALLOWED_ORIGINS is not
# set. Only pages served from this machine, or opened straight from disk (the
# browser sends the origin "null" for those), may call it.
LOCAL_ORIGINS = (
    r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    "null",
)


class MissingSettingError(RuntimeError):
    """Raised when a feature needs a setting that has not been provided."""


LIVEKIT_SETTINGS = (
    ("livekit_url", "LIVEKIT_URL"),
    ("livekit_api_key", "LIVEKIT_API_KEY"),
    ("livekit_api_secret", "LIVEKIT_API_SECRET"),
)

TRUE_WORDS = {"1", "true", "yes", "on"}


def _read(name, default=""):
    value = os.environ.get(name, "").strip()
    return value or default


def _read_flag(name):
    return _read(name).lower() in TRUE_WORDS


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    mongo_db: str
    mongo_collection: str
    job_search_webhook: str
    # Groq key that scores resumes against jobs (Project/resume_scoring.py).
    groq_api_key: str
    mock_mode: bool = False
    allowed_origins: tuple = LOCAL_ORIGINS
    port: int = DEFAULT_PORT
    # Public Greenhouse, Lever and Ashby boards that /job_boards searches.
    job_boards: str = DEFAULT_JOB_BOARDS
    # LiveKit project that hosts the interview rooms. With all three set, the
    # backend sends the interviewer to each room through LiveKit agent
    # dispatch instead of starting a local process (Project/livekit_dispatch.py).
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    # True on Vercel, which sets VERCEL=1. A serverless function cannot keep
    # an interviewer process alive, so there the interviewer needs LiveKit.
    serverless: bool = False
    # Hosted interviews a day. The interviewer worker splits its Groq free tier
    # share by the same CAREERPILOT_INTERVIEWS_PER_DAY, so the backend refuses
    # a dispatch once the day's interviews are used. Two interviews of at most
    # about fifteen minutes also stay inside the LiveKit Cloud free plan's
    # 1,000 agent session minutes a month.
    interviews_per_day: int = 2

    def livekit_missing(self):
        """The LiveKit variables that are still empty."""
        return [
            env
            for field, env in LIVEKIT_SETTINGS
            if not getattr(self, field)
        ]

    def require(self, field, env_name):
        """Return a setting or raise a clear error naming the variable to set."""
        value = getattr(self, field)
        if not value:
            raise MissingSettingError(
                f"{env_name} is not set. Add it to Project/.env or the environment."
            )
        return value


def _read_origins(name):
    """Split a comma separated origin list, dropping blanks and trailing slashes."""
    origins = tuple(
        part.strip().rstrip("/") for part in _read(name).split(",") if part.strip()
    )
    return origins or LOCAL_ORIGINS


def _read_port(name):
    value = _read(name)
    if not value:
        return DEFAULT_PORT
    try:
        port = int(value)
    except ValueError:
        raise MissingSettingError(f"{name} must be a port number, not {value!r}.")
    if not 0 < port < 65536:
        raise MissingSettingError(f"{name} must be between 1 and 65535, not {port}.")
    return port


def _read_count(name, default):
    value = _read(name)
    if not value:
        return default
    try:
        count = int(value)
    except ValueError:
        raise MissingSettingError(f"{name} must be a whole number, not {value!r}.")
    if count < 1:
        raise MissingSettingError(f"{name} must be at least 1, not {count}.")
    return count


def load_settings(env_file=None):
    """Load settings, letting real environment variables win over the .env file."""
    env_file = ENV_FILE if env_file is None else env_file
    if Path(env_file).is_file():
        load_dotenv(env_file, override=False)
    return Settings(
        mongo_uri=_read("MONGO_URI", DEFAULT_MONGO_URI),
        mongo_db=_read("MONGO_DB", DEFAULT_MONGO_DB),
        mongo_collection=_read("MONGO_COLLECTION", DEFAULT_MONGO_COLLECTION),
        job_search_webhook=_read("ACTIVEPIECES_JOB_SEARCH_WEBHOOK"),
        groq_api_key=_read("GROQ_API_KEY"),
        mock_mode=_read_flag("CAREERPILOT_MOCK"),
        allowed_origins=_read_origins("CAREERPILOT_ALLOWED_ORIGINS"),
        port=_read_port("PORT"),
        job_boards=_read("CAREERPILOT_JOB_BOARDS", DEFAULT_JOB_BOARDS),
        livekit_url=_read("LIVEKIT_URL"),
        livekit_api_key=_read("LIVEKIT_API_KEY"),
        livekit_api_secret=_read("LIVEKIT_API_SECRET"),
        serverless=bool(_read("VERCEL")),
        interviews_per_day=_read_count("CAREERPILOT_INTERVIEWS_PER_DAY", 2),
    )


# Services the real (not mock) backend needs, with the variable that sets each.
SERVICES = (
    ("mongodb", "MONGO_URI"),
    ("job_search_webhook", "ACTIVEPIECES_JOB_SEARCH_WEBHOOK"),
    ("resume_scoring", "GROQ_API_KEY"),
)


def service_status(settings):
    """Say which services are configured, without revealing any of their values.

    MongoDB only counts as configured when MONGO_URI points somewhere other than
    the local default, since a hosted backend has no MongoDB on localhost. In
    mock mode no service is needed, so the backend is always ready.
    """
    configured = {
        "mongodb": settings.mongo_uri != DEFAULT_MONGO_URI,
        "job_search_webhook": bool(settings.job_search_webhook),
        "resume_scoring": bool(settings.groq_api_key),
    }
    needed = not settings.mock_mode
    missing = [env for name, env in SERVICES if needed and not configured[name]]
    livekit_missing = settings.livekit_missing()
    if settings.mock_mode:
        interviewer = "mock"
    elif not livekit_missing:
        interviewer = "livekit_dispatch"
    elif settings.serverless:
        interviewer = "unavailable"
    else:
        interviewer = "local_process"
    return {
        "mode": "mock" if settings.mock_mode else "live",
        "ready": not missing,
        "missing": missing,
        "services": {
            name: {"configured": configured[name], "needed": needed} for name, _ in SERVICES
        },
        # How /run_agents starts an interviewer. It is reported apart from the
        # services above, because the job search works without interviews.
        "interviewer": {"start": interviewer, "missing": livekit_missing},
    }
