import asyncio
import aiohttp
import os
import re
import secrets
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, request, jsonify
from flask_cors import CORS
from PyPDF2 import PdfReader
from pymongo import MongoClient, ReturnDocument, UpdateOne

import job_boards
import livekit_dispatch
import mock_workflows
import resume_scoring
import skill_match
from config import MissingSettingError, load_settings, service_status

# --- Configuration and clients ---

# Every connection string and webhook URL comes from the environment.
# See Project/.env.example for the full list.
settings = load_settings()

# MongoDB holds the searched jobs that /latest_jobs returns. The client is only
# created the first time a real request needs it, so mock mode and tests never
# open a connection.
pymongo_collection = None


def jobs_collection():
    global pymongo_collection
    if pymongo_collection is None:
        client = MongoClient(settings.mongo_uri)
        pymongo_collection = client[settings.mongo_db][settings.mongo_collection]
    return pymongo_collection

# The LiveKit interviewer lives in interview_agent/ at the repository root.
AGENT_DIR = Path(__file__).resolve().parent.parent / "interview_agent"
INTERVIEWER_SCRIPT = str(AGENT_DIR / "interviewer.py")
AI_LOG_PATH = str(AGENT_DIR / "ai_interview_log.txt")
# The interviewer writes the conversation here from its own Whisper transcripts.
USER_LOG_PATH = str(AGENT_DIR / "user_transcribed_log.txt")


def job_search_webhook():
    # Mock mode never needs the real webhook, so it works with an empty .env.
    if settings.mock_mode:
        return mock_workflows.JOB_SEARCH_URL
    return settings.require("job_search_webhook", "ACTIVEPIECES_JOB_SEARCH_WEBHOOK")


def groq_api_key():
    """The Groq key that scores resumes. Mock mode replays sample scores instead."""
    if settings.mock_mode:
        return ""
    return settings.require("groq_api_key", "GROQ_API_KEY")


def usage_collection():
    """Daily Groq usage for resume scoring, next to the jobs in MongoDB."""
    return jobs_collection().database["groq_usage"]


# Tokens sent to Groq in the last minute by this warm function instance.
scoring_window = resume_scoring.MinuteWindow()

# --- Flask and CORS initialization ---

app = Flask(__name__)
# Vercel refuses request bodies over 4.5 MB with its own 413 page, which tells
# a visitor nothing. Resumes get a smaller limit of their own and the whole
# request a little more for the form fields, so the backend answers first with
# a reason the search page can show.
MAX_RESUME_BYTES = 4_000_000
MAX_CONTENT_LENGTH_BYTES = 4_300_000
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH_BYTES
# Only the configured frontend origins may call the API from a browser.
# Set CAREERPILOT_ALLOWED_ORIGINS on the host, for example to the Vercel URL.
CORS(app, origins=list(settings.allowed_origins))


@app.errorhandler(MissingSettingError)
def missing_setting(error):
    return jsonify({"error": "Backend is not configured", "details": str(error)}), 503

# --- Interview agents, one per room ---

# Each mock interview gets its own LiveKit room, so two visitors never share
# a room or an interviewer. The dashboard names the room and the interviewer
# for that room is kept here until the candidate leaves.
agent_procs = {}

# Lowercase letters, digits and dashes, which is safe on a command line and
# in an address. The dashboard sends names like interview-k3v9x2m7qa.
ROOM_NAME = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
# The job reaches the interviewer's instructions, which GPT-OSS 20B reads on
# every reply, so long descriptions are cut to about 300 tokens.
JOB_TITLE_LIMIT = 200
JOB_DESCRIPTION_LIMIT = 1200


class BadRoomName(ValueError):
    """The room name is not one the backend will pass to the interviewer."""


def room_name_from(value):
    """Return a checked room name, or a fresh one when none was sent."""
    if value is None or value == "":
        return "interview-" + secrets.token_hex(5)
    if not isinstance(value, str) or not ROOM_NAME.fullmatch(value):
        raise BadRoomName(
            "room_name must be 3 to 64 lowercase letters, digits or dashes, starting with a letter or digit"
        )
    return value


def launch_agent(script, room, job_title="", job_description=""):
    """Start the interviewer in one room, or a stand-in for it in mock mode.

    The job title and description reach the agent as CAREERPILOT_JOB_TITLE and
    CAREERPILOT_JOB_DESCRIPTION, which interview_agent/job_context.py reads.
    """
    args = [sys.executable, script, "connect", "--room", room]
    env = dict(os.environ)
    env["CAREERPILOT_JOB_TITLE"] = str(job_title or "").strip()[:JOB_TITLE_LIMIT]
    env["CAREERPILOT_JOB_DESCRIPTION"] = str(job_description or "").strip()[:JOB_DESCRIPTION_LIMIT]
    if settings.mock_mode:
        return mock_workflows.MockAgentProcess(args, env)
    return subprocess.Popen(args, env=env)


def interviewer_start():
    """How /run_agents starts an interviewer: mock, livekit_dispatch,
    local_process, or unavailable on a serverless host without LiveKit."""
    return service_status(settings)["interviewer"]["start"]


def interview_starts_collection():
    """Hosted interviews started each UTC day, next to the jobs in MongoDB."""
    return jobs_collection().database["interview_starts"]


def claim_interview(day):
    """Count one more interview today, or say no once the day's share is used.

    Every serverless call shares this count, so a public link cannot run more
    interviews than the worker's Groq and LiveKit free tier shares allow.
    """
    doc = interview_starts_collection().find_one_and_update(
        {"_id": day}, {"$inc": {"count": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    if int(doc.get("count", 0)) > settings.interviews_per_day:
        release_interview(day)
        return False
    return True


def release_interview(day):
    interview_starts_collection().update_one({"_id": day}, {"$inc": {"count": -1}})


def livekit_config():
    return livekit_dispatch.LiveKitConfig(
        settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
    )


def stop_agent(proc):
    """Stop one agent process and say what happened."""
    if proc is None or proc.poll() is not None:
        return "not running"
    try:
        proc.terminate()
        proc.wait(timeout=5)
        return "terminated"
    except Exception as e:
        return f"error terminating: {e}"

# --- Helper async functions ---

async def send_resume_to_activepieces(request, resume_text, url):
    job_id = request.form.get("job_id", "")
    job_description = request.form.get("job_description", "")
    email = request.form.get("email", "")

    payload = {
        "job_id": job_id,
        "job_description": job_description,
        "email": email,
        "resume_text": resume_text
    }
    return await trigger_workflow(url, payload)

async def trigger_workflow(url, payload):
    # mock:// addresses are answered from Project/mock_data with no network call.
    if mock_workflows.is_mock_url(url):
        return mock_workflows.replay(url, payload)
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload) as resp:
            try:
                data = await resp.json()
            except Exception:
                data = await resp.text()
            return {"status": resp.status, "data": data}

# How many board jobs one live search saves to MongoDB for scoring.
BOARD_JOBS_PER_SEARCH = 50


def save_board_jobs(jobs, now=None):
    """Upsert board jobs into MongoDB by jobId, so a repeat search updates them.

    lastUpdatedTime is set to the time of this search, which is what
    /latest_jobs sorts on. Returns how many documents were added or changed.
    """
    if not jobs:
        return 0
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    operations = [
        UpdateOne({"jobId": job["jobId"]}, {"$set": {**job, "lastUpdatedTime": stamp}}, upsert=True)
        for job in jobs
    ]
    result = jobs_collection().bulk_write(operations, ordered=False)
    return result.upserted_count + result.modified_count


def best_matches_first(resume_text, jobs):
    """Order jobs by how many of their skills the resume names.

    The job documents are left as they are, because MongoDB shares them
    between searches and the skill match belongs to one resume.
    """
    ranked = skill_match.rank_openings(resume_text, jobs)["jobs"]
    by_id = {job["jobId"]: job for job in jobs}
    return [by_id[job["jobId"]] for job in ranked]


async def search_jobs(keyword, location, resume_text=""):
    """Find jobs for /trigger and return a workflow style result and the jobs.

    Mock mode replays the sample job search. Live mode reads the public job
    boards in place of the old Apify LinkedIn search and saves the matches to
    MongoDB. The jobs come back with the best skill matches first, in the same
    order as /match_openings, because score_resume only scores the first few.
    """
    if settings.mock_mode:
        payload = {"keyword": [keyword], "location": location, "publishedAt": "r86400"}
        return await trigger_workflow(mock_workflows.JOB_SEARCH_URL, payload), []
    boards = job_boards.parse_boards(settings.job_boards)
    found = await asyncio.to_thread(
        job_boards.search, boards, keyword, location, job_boards.MAX_LIMIT
    )
    data = {"source": "job_boards", "found": found["total"], "boards": found["boards"]}
    if boards and not any(board["ok"] for board in found["boards"]):
        return {"status": 502, "data": data}, []
    ranked = await asyncio.to_thread(best_matches_first, resume_text, found["jobs"])
    jobs = ranked[:BOARD_JOBS_PER_SEARCH]
    data["saved"] = await asyncio.to_thread(save_board_jobs, jobs)
    return {"status": 200, "data": data}, jobs


def run_scoring(resume_text, jobs, api_key):
    return resume_scoring.score_jobs(
        resume_text,
        jobs,
        api_key,
        ledger=resume_scoring.MongoLedger(usage_collection()),
        window=scoring_window,
    )


async def score_resume(resume_text, jobs, api_key):
    """Score the resume against the searched jobs on the Groq free tier.

    Mock mode replays the sample scores. Live mode scores the first few jobs
    with Groq and returns each score with its breakdown to the visitor who sent
    the resume. Scores are never saved, because every visitor shares the jobs
    collection. Scoring that stops at a
    free tier limit still succeeds for the jobs it did score.
    """
    if settings.mock_mode:
        return await trigger_workflow(mock_workflows.RESUME_MATCH_URL, {"resume_text": resume_text})
    outcome = await asyncio.to_thread(run_scoring, resume_text, jobs, api_key)
    data = {"source": "groq", **{k: v for k, v in outcome.items() if k != "scores"}}
    data["scored"] = len(outcome["scores"])
    data["scores"] = outcome["scores"]
    failed = jobs and not outcome["scores"]
    return {"status": 502 if failed else 200, "data": data}

# --- Flask Routes ---

NOT_A_PDF = "Upload your resume as a PDF. This file could not be read as one."
RESUME_TOO_LARGE = (
    "Your resume is larger than 4 MB. Save it again with smaller images, or as a "
    "text only PDF, and upload that."
)
NO_TEXT_IN_PDF = (
    "This PDF has no text we can read, which usually means it is a scanned image. "
    "Export your resume from your editor as a PDF and upload that."
)


class ResumeNotReadable(Exception):
    """The uploaded resume is not a PDF the reader can open."""


class ResumeTooLarge(ResumeNotReadable):
    """The uploaded resume is over MAX_RESUME_BYTES."""


def resume_size(resume_file):
    stream = resume_file.stream
    start = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(start)
    return size


@app.before_request
def refuse_large_requests():
    """Answer an oversized upload before any route reads the form.

    The routes catch every exception to report a server error, so the 413 that
    Flask raises when the form is read would come out as a 500 there.
    """
    if (request.content_length or 0) > MAX_CONTENT_LENGTH_BYTES:
        return jsonify({"error": RESUME_TOO_LARGE}), 413
    return None


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"error": RESUME_TOO_LARGE}), 413


def read_resume_text(resume_file):
    """Return the text of an uploaded PDF resume.

    A Word file or any other upload that is not a readable PDF raises
    ResumeNotReadable, which the routes answer with a 400 instead of a 500.
    A file over MAX_RESUME_BYTES raises ResumeTooLarge, answered with a 413.
    """
    if resume_size(resume_file) > MAX_RESUME_BYTES:
        raise ResumeTooLarge(f"{resume_size(resume_file)} bytes")
    try:
        pdf_reader = PdfReader(resume_file)
        return "\n".join([page.extract_text() or "" for page in pdf_reader.pages])
    except Exception as error:
        raise ResumeNotReadable(str(error)) from error


@app.errorhandler(ResumeNotReadable)
def resume_not_readable(error):
    return jsonify({"error": NOT_A_PDF, "details": str(error)}), 400


@app.errorhandler(ResumeTooLarge)
def resume_too_large(_error):
    return jsonify({"error": RESUME_TOO_LARGE}), 413


@app.route("/", methods=["GET"])
def home():
    if settings.mock_mode:
        return "Backend is running in mock mode."
    return "Backend is running."


@app.route("/health", methods=["GET"])
def health():
    """Report the mode and which services are configured, never their values."""
    response = jsonify(service_status(settings))
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/upload_resume", methods=["POST"])
def upload_resume():
    try:
        if "resume" not in request.files:
            return jsonify({"error": "No resume uploaded"}), 400
        # This route has always posted to the same webhook as the job search.
        webhook = job_search_webhook()
        resume_text = read_resume_text(request.files["resume"])
        if not resume_text.strip():
            return jsonify({"error": NO_TEXT_IN_PDF}), 400

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(send_resume_to_activepieces(request, resume_text, webhook))
        print(result["data"])
        return jsonify(result)

    except (MissingSettingError, ResumeNotReadable):
        raise
    except Exception as e:
        print(traceback.format_exc())
        return jsonify({"error": "Server error", "details": str(e)}), 500

@app.route("/run_agents", methods=["POST"])
def run_agents():
    try:
        data = request.get_json(force=True, silent=True) or {}
        job_title = data.get("job_title", "")
        job_description = data.get("job_description", "")
        try:
            room = room_name_from(data.get("room_name"))
        except BadRoomName as error:
            return jsonify({"status": "error", "error": str(error)}), 400

        start = interviewer_start()
        if start == "unavailable":
            raise MissingSettingError(
                "The interviewer needs LiveKit on this host. Set "
                + ", ".join(settings.livekit_missing())
                + " and run the interviewer worker."
            )
        if start == "livekit_dispatch":
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            if not claim_interview(day):
                return jsonify(
                    {
                        "status": "error",
                        "error": "Today's mock interviews are used up. Please try again tomorrow.",
                    }
                ), 429
            try:
                dispatch_id = livekit_dispatch.start_interview(
                    livekit_config(),
                    room,
                    str(job_title or "").strip()[:JOB_TITLE_LIMIT],
                    str(job_description or "").strip()[:JOB_DESCRIPTION_LIMIT],
                )
            except livekit_dispatch.LiveKitError:
                release_interview(day)
                raise
            return jsonify(
                {
                    "status": "started",
                    "message": "The interviewer was sent to the room",
                    "mock": False,
                    "room_name": room,
                    "dispatch_id": dispatch_id,
                    "received": {"job_title": job_title, "job_description": job_description},
                }
            ), 200

        # Starting a room again replaces its interviewer, and leaves the
        # interviews in every other room running.
        stop_agent(agent_procs.pop(room, None))
        proc = launch_agent(INTERVIEWER_SCRIPT, room, job_title, job_description)
        agent_procs[room] = proc
        message = "The interviewer launched successfully"
        if settings.mock_mode:
            message = "Mock mode is on, so the interviewer was not started"
        return jsonify(
            {
                "status": "started",
                "message": message,
                "mock": settings.mock_mode,
                "room_name": room,
                "pids": {
                    "agent1": proc.pid,
                },
                "received": {
                    "job_title": job_title,
                    "job_description": job_description,
                }
            }
        ), 200

    except MissingSettingError:
        raise
    except livekit_dispatch.LiveKitError as e:
        print(f"LiveKit refused the interview in {room}: {e}")
        return jsonify({"status": "error", "error": "The interview room could not be started", "details": str(e)}), 502
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)}), 500


@app.route("/cancel_file1", methods=["GET"])
def cancel_scripts():
    """Stop the interviewer of the room in ?room=, or every interviewer without it."""
    room = request.args.get("room")
    if room is not None and not ROOM_NAME.fullmatch(room):
        return jsonify({"status": "error", "error": "room is not a valid room name"}), 400
    rooms = [room] if room is not None else list(agent_procs)

    status_report = {name: stop_agent(agent_procs.pop(name, None)) for name in rooms}
    if room is not None and interviewer_start() == "livekit_dispatch":
        try:
            status_report[room] = livekit_dispatch.end_interview(livekit_config(), room)
        except livekit_dispatch.LiveKitError as error:
            status_report[room] = f"error closing room: {error}"

    return jsonify(
        {
            "status": "completed",
            "message": "All scripts handled and logs uploaded",
            "details": status_report,
        }
    ), 200

@app.route("/trigger", methods=["POST"])
def trigger():
    try:
        keyword = request.form.get("keyword", "")
        location = request.form.get("location", "")
        api_key = groq_api_key()

        if "resume" not in request.files:
            return jsonify({"error": "Resume file missing"}), 400

        resume_text = read_resume_text(request.files["resume"])
        if not resume_text.strip():
            return jsonify({"error": NO_TEXT_IN_PDF}), 400

        async def run_workflows_sequentially():
            result1, jobs = await search_jobs(keyword, location, resume_text)
            if result1["status"] != 200:
                return {"message": "Job search workflow failed", "results": [result1]}

            result2 = await score_resume(resume_text, jobs, api_key)
            if result2["status"] != 200:
                return {
                    "message": "Resume match workflow failed",
                    "results": [result1, result2],
                }

            return {"message": "Both workflows succeeded", "results": [result1, result2]}

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        outcome = loop.run_until_complete(run_workflows_sequentially())
        # Report a failed workflow as an error so the page does not show success.
        succeeded = all(r["status"] == 200 for r in outcome["results"]) and len(outcome["results"]) == 2
        return jsonify(outcome), (200 if succeeded else 502)

    except (MissingSettingError, ResumeNotReadable):
        raise
    except job_boards.BoardConfigError as error:
        return jsonify({"error": "CAREERPILOT_JOB_BOARDS is not valid", "details": str(error)}), 503
    except Exception as e:
        print(traceback.format_exc())
        return jsonify({"error": "Server error", "details": str(e)}), 500

@app.route("/job_boards", methods=["GET"])
def job_board_search():
    """Search the public Greenhouse, Lever and Ashby boards for open jobs.

    These boards need no key, so the route works the same in mock and live
    mode. The CDN keeps each answer for 15 minutes so repeated searches do
    not reach the boards again.
    """
    keyword = request.args.get("keyword", "").strip()[:100]
    location = request.args.get("location", "").strip()[:100]
    raw_limit = request.args.get("limit", "20")
    if not raw_limit.isdigit() or not 1 <= int(raw_limit) <= job_boards.MAX_LIMIT:
        return jsonify({"error": f"limit must be a whole number from 1 to {job_boards.MAX_LIMIT}"}), 400
    try:
        boards = job_boards.parse_boards(settings.job_boards)
    except job_boards.BoardConfigError as error:
        return jsonify({"error": "CAREERPILOT_JOB_BOARDS is not valid", "details": str(error)}), 503
    if not boards:
        return jsonify({"error": "CAREERPILOT_JOB_BOARDS names no job boards"}), 503

    result = job_boards.search(boards, keyword, location, int(raw_limit))
    result["received"] = {"keyword": keyword, "location": location}
    answered = any(board["ok"] for board in result["boards"])
    response = jsonify(result)
    if answered:
        response.headers["Cache-Control"] = "public, s-maxage=900, stale-while-revalidate=3600"
    else:
        response.headers["Cache-Control"] = "no-store"
    return response, (200 if answered else 502)

MATCH_DEFAULT_LIMIT = 10
MATCH_MAX_LIMIT = 20


@app.route("/match_openings", methods=["POST"])
def match_openings():
    """Rank live board openings by how many of their skills the resume names.

    Takes the same form as /trigger (keyword, location and a PDF resume) and
    answers with the openings and each one's skill match from
    Project/skill_match.py. It needs no key, saves nothing and works the same
    in mock and live mode, so every visitor of the hosted demo sees their own
    resume matched against real postings.
    """
    keyword = request.form.get("keyword", "").strip()[:100]
    location = request.form.get("location", "").strip()[:100]
    raw_limit = request.form.get("limit", str(MATCH_DEFAULT_LIMIT))
    if not raw_limit.isdigit() or not 1 <= int(raw_limit) <= MATCH_MAX_LIMIT:
        return jsonify({"error": f"limit must be a whole number from 1 to {MATCH_MAX_LIMIT}"}), 400
    if "resume" not in request.files:
        return jsonify({"error": "Resume file missing"}), 400
    resume_text = read_resume_text(request.files["resume"])
    if not resume_text.strip():
        return jsonify({"error": NO_TEXT_IN_PDF}), 400
    try:
        boards = job_boards.parse_boards(settings.job_boards)
    except job_boards.BoardConfigError as error:
        return jsonify({"error": "CAREERPILOT_JOB_BOARDS is not valid", "details": str(error)}), 503
    if not boards:
        return jsonify({"error": "CAREERPILOT_JOB_BOARDS names no job boards"}), 503

    # Rank a wide pool and only then keep the best few. A common role finds
    # hundreds of openings, and ranking just the newest few hid better matches.
    found = job_boards.search(boards, keyword, location, job_boards.MAX_LIMIT)
    ranked = skill_match.rank_openings(resume_text, found["jobs"])
    best = ranked["jobs"][: int(raw_limit)]
    body = {
        "count": len(best),
        "total": found["total"],
        "ranked": len(ranked["jobs"]),
        "jobs": best,
        "resumeSkills": ranked["resumeSkills"],
        "boards": found["boards"],
        "received": {"keyword": keyword, "location": location},
    }
    answered = any(board["ok"] for board in found["boards"])
    response = jsonify(body)
    # The answer depends on the visitor's resume, so no cache may keep it.
    response.headers["Cache-Control"] = "no-store"
    return response, (200 if answered else 502)

# --- Synchronous /latest_jobs endpoint using PyMongo ---

# What a score says about one person's resume. Searches before December 2026
# wrote these on the shared jobs, so they are also removed when jobs are read.
RESUME_FIELDS = (
    "resumeScore", "score", "scoreBreakdown", "matchedSkills", "missingSkills", "scoreSummary", "scoredBy",
)


@app.route("/latest_jobs", methods=["GET"])
def latest_jobs():
    # MongoDB treats a limit of 0 as no limit, so only positive numbers are allowed.
    raw_limit = request.args.get("limit", "20")
    if not raw_limit.isdigit() or int(raw_limit) < 1:
        return jsonify({"error": "limit must be a positive whole number"}), 400
    limit = int(raw_limit)

    if settings.mock_mode:
        jobs = mock_workflows.latest_jobs(limit)
        return jsonify({"count": len(jobs), "jobs": jobs, "mock": True})

    try:
        cursor = jobs_collection().find().sort([
            ("lastUpdatedTime", -1),
            ("publishedAt", -1)
        ]).limit(limit)
        jobs = []
        for doc in cursor:
            job = {key: value for key, value in doc.items() if key not in RESUME_FIELDS}
            job["_id"] = str(doc["_id"])
            jobs.append(job)
        return jsonify({"count": len(jobs), "jobs": jobs})

    except Exception as e:
        print(traceback.format_exc())
        return jsonify({"error": "Failed to fetch latest jobs", "details": str(e)}), 500

if __name__ == "__main__":
    # Local development server. Hosts run gunicorn with Project/gunicorn.conf.py.
    app.run(host="0.0.0.0", port=settings.port, debug=True)
