# Source this file to fill the bash array backend_flags with the vercel deploy
# flags for the CareerPilot backend.
#
# The backend runs in live mode only when MONGO_URI (which keeps the jobs) and
# GROQ_API_KEY (which scores resumes) are set. Otherwise it stays in mock mode
# with the sample jobs, so a half configured deploy never shows a broken site.
# The Activepieces webhook is passed on when it is set, but only /upload_resume
# uses it and no page calls that route. Each value goes in its own array
# element, so passwords with spaces or symbols stay intact.

backend_flags=()
backend_mode=live
for name in MONGO_URI GROQ_API_KEY; do
  if [ -n "${!name:-}" ]; then
    backend_flags+=(--env "$name=${!name}")
  else
    backend_mode=mock
  fi
done
for name in MONGO_DB MONGO_COLLECTION ACTIVEPIECES_JOB_SEARCH_WEBHOOK; do
  if [ -n "${!name:-}" ]; then
    backend_flags+=(--env "$name=${!name}")
  fi
done
# With all three LiveKit values the backend sends the interviewer worker to
# each room through LiveKit agent dispatch. Without them a hosted live backend
# answers /run_agents with the names of the missing variables.
if [ -n "${LIVEKIT_URL:-}" ] && [ -n "${LIVEKIT_API_KEY:-}" ] && [ -n "${LIVEKIT_API_SECRET:-}" ]; then
  for name in LIVEKIT_URL LIVEKIT_API_KEY LIVEKIT_API_SECRET; do
    backend_flags+=(--env "$name=${!name}")
  done
fi
if [ "$backend_mode" = mock ]; then
  backend_flags+=(--env CAREERPILOT_MOCK=1)
else
  backend_flags+=(--env CAREERPILOT_MOCK=0)
fi
