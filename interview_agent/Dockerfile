# The CareerPilot interviewer as a LiveKit agent worker, for LiveKit Cloud
# agent hosting (the free Build plan includes one deployment) or any host that
# can keep one container running. Deploy from this folder with
#   lk agent create --secrets GROQ_API_KEY=...
# LiveKit Cloud supplies LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET to
# its own deployments. Another host needs those three and GROQ_API_KEY set.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 10001 interviewer
WORKDIR /home/interviewer/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=interviewer:interviewer *.py ./
USER interviewer

# Fetch the Silero voice activity model at build time so a new interview does
# not wait for the download.
RUN python interviewer.py download-files

# `start` registers the worker as careerpilot-interviewer and waits for the
# backend to dispatch it to each interview room.
CMD ["python", "interviewer.py", "start"]
