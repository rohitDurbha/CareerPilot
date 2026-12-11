"""Start and stop hosted interviews through LiveKit agent dispatch.

A serverless backend such as the Vercel function cannot keep an interviewer
process running, so in that setting the interviewer runs as a LiveKit agent
worker registered under the name ``careerpilot-interviewer`` (see
interview_agent/interviewer.py), and the backend asks LiveKit to send it to a
room. The backend only makes two short HTTP calls per interview, both through
LiveKit's Twirp API.

1. RoomService/CreateRoom makes the room, because CreateDispatch answers 404
   when a project has automatic room creation turned off.
2. AgentDispatchService/CreateDispatch sends the interviewer to the room with
   the job title and description as JSON metadata.

Leaving an interview calls RoomService/DeleteRoom, which ends the call and
releases the interviewer, so an empty room never keeps using the LiveKit Cloud
free plan's agent minutes.

Each call is signed with a short lived HS256 access token made here from the
API key and secret, so the backend needs no extra package.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

AGENT_NAME = "careerpilot-interviewer"
TOKEN_TTL_SECONDS = 600
REQUEST_TIMEOUT_SECONDS = 10
# LiveKit closes a room this many seconds after the last person leaves, so an
# abandoned tab cannot hold an interviewer for long.
EMPTY_TIMEOUT_SECONDS = 120
# The candidate and the interviewer.
MAX_PARTICIPANTS = 2


class LiveKitError(RuntimeError):
    """LiveKit refused a request or could not be reached."""

    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class LiveKitConfig:
    url: str
    api_key: str
    api_secret: str

    @property
    def api_base(self):
        """The HTTPS address of the LiveKit server, from a wss:// or https:// URL."""
        url = self.url.strip().rstrip("/")
        for old, new in (("wss://", "https://"), ("ws://", "http://")):
            if url.startswith(old):
                url = new + url[len(old):]
        if not url.startswith(("https://", "http://")):
            url = "https://" + url
        return url


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def access_token(config: LiveKitConfig, room: str, now: float | None = None) -> str:
    """A token that may create, administer and delete one room, valid for ten minutes."""
    issued = int(time.time() if now is None else now)
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {
        "iss": config.api_key,
        "sub": "careerpilot-backend",
        "nbf": issued,
        "exp": issued + TOKEN_TTL_SECONDS,
        "video": {"room": room, "roomAdmin": True, "roomCreate": True},
    }
    signing_input = ".".join(
        _b64(json.dumps(part, separators=(",", ":")).encode("utf-8")) for part in (header, claims)
    )
    signature = hmac.new(
        config.api_secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256
    ).digest()
    return f"{signing_input}.{_b64(signature)}"


def _post(url, body, headers, timeout=REQUEST_TIMEOUT_SECONDS):
    """POST JSON and return (status, parsed body). Network errors raise LiveKitError."""
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read() or b"{}")
        except ValueError:
            payload = {}
        return error.code, payload
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise LiveKitError(f"LiveKit could not be reached: {error}") from error


def _call(config, service, method, room, body, post):
    url = f"{config.api_base}/twirp/livekit.{service}/{method}"
    headers = {
        "Authorization": f"Bearer {access_token(config, room)}",
        "Content-Type": "application/json",
    }
    status, payload = post(url, body, headers)
    if status != 200:
        code = payload.get("code") if isinstance(payload, dict) else None
        message = payload.get("msg") if isinstance(payload, dict) else None
        raise LiveKitError(
            f"LiveKit {method} answered {status}" + (f" ({code}: {message})" if code else ""),
            status=status,
            code=code,
        )
    return payload


def interview_metadata(job_title: str, job_description: str) -> str:
    """The JSON the interviewer reads from its job metadata."""
    return json.dumps({"job_title": job_title, "job_description": job_description})


def start_interview(config, room, job_title="", job_description="", post=_post):
    """Make the room and send the interviewer to it. Returns the dispatch id."""
    _call(
        config,
        "RoomService",
        "CreateRoom",
        room,
        {"name": room, "empty_timeout": EMPTY_TIMEOUT_SECONDS, "max_participants": MAX_PARTICIPANTS},
        post,
    )
    dispatch = _call(
        config,
        "AgentDispatchService",
        "CreateDispatch",
        room,
        {
            "agent_name": AGENT_NAME,
            "room": room,
            "metadata": interview_metadata(job_title, job_description),
        },
        post,
    )
    return dispatch.get("id", "")


def end_interview(config, room, post=_post):
    """Close the room, which releases its interviewer. Says what happened."""
    try:
        _call(config, "RoomService", "DeleteRoom", room, {"room": room}, post)
    except LiveKitError as error:
        if error.status == 404 or error.code == "not_found":
            return "not running"
        raise
    return "room closed"
