**CareerPilot**

Live demo at https://careerpilot-demo-plum.vercel.app, running in mock mode with three sample jobs. It opens the job search at https://careerpilot-meet.vercel.app/jobs, and the scored matches are on the dashboard at https://careerpilot-meet.vercel.app/dashboard. The mock interview room, with a 3D interviewer face, is at https://careerpilot-meet.vercel.app.

Find. Fit. Apply. Train.

CareerPilot is an AI-powered job search companion that automates opportunity discovery, resume–JD scoring, and interview preparation. It helps students and jobseekers reduce repetitive effort and get real-time insights through intelligent agents.

**Features**

**1. Job Discovery Automation:**
Reads open roles from the public Greenhouse, Lever and Ashby job board APIs, which need no key and no scraping.
   
**2. Resume Scoring**
   Groq API matches your resume with job descriptions and provides improvement tips.
   
**3. AI-Powered Interview Practice**
LiveKit agents conduct mock interviews, analyze responses, and deliver real-time coaching.

**4. Centralized Dashboard**
All jobs, sessions, scores, and training history are tracked in one unified interface.

**Data Storage: MongoDB**
Stores job records, resume scores, interview transcripts, analytics, and session metadata.


**How It Works**

**1. Job Search Workflow**: User enters keywords and a location, the backend searches the public Greenhouse, Lever and Ashby job boards of the companies in `CAREERPILOT_JOB_BOARDS`, and the matching jobs are saved to MongoDB by job ID so repeat searches update them instead of adding copies.


**2. Resume Evaluation**: User uploads resume, Groq compares resume vs job descriptions, System generates similarity score + tips.


**3. Interview Training**: LiveKit captures real-time audio, Streaming STT → diarization → segmentation, LLM agent reviews performance, Dashboard displays insights (filler words, sentiment, pacing, etc.).


**Tech Stack**

**Frontend:** Next.js
**Backend:** Flask
**DB:** MongoDB
**Automation:** Activepieces + Apify
**AI Scoring:** Groq
**Mock Interviews:** LiveKit
**Enhanced Retrieval:** LlamaIndex (planned)

**Run Instructions:**

Start the Flask backend from the `Project` folder. It is the only backend now and it listens on port 5001, which is where the search page and dashboard in `meet` send their requests.

```bash
cd Project
pip install -r requirements.txt
cp .env.example .env   # then fill in MongoDB and the Activepieces webhooks
python backend.py
```

**Mock mode**

To click through the whole dashboard without Activepieces, Apify, MongoDB or LiveKit, start the backend in mock mode. You do not need a `.env` file for this.

```bash
cd Project
CAREERPILOT_MOCK=1 python backend.py
```

Here is what each part of the app does while mock mode is on.

- The search page at `/jobs` posts your resume to `/trigger`, and the backend answers both the job search and the resume match workflows from the sample payloads in `Project/mock_data` instead of calling Activepieces. Your resume text is only reported back as a length.
- The dashboard at `/dashboard` loads `/latest_jobs`, which returns the three sample jobs joined with their sample scores in the same order MongoDB would use.
- Starting a mock interview from the dashboard calls `/run_agents`, which returns the usual started response with `"mock": true` but does not launch the LiveKit agents. Leaving the room calls `/cancel_file1`, which stops those stand-in agents the normal way.

Every mock response carries `"mock": true` so it is easy to tell sample data from real results. To change the sample jobs or scores, edit the two JSON files in `Project/mock_data` and keep their `jobId` values matching.

**Real jobs from public job boards**

`GET /job_boards?keyword=data&location=remote&limit=20` (or `/api/job_boards` on the hosted demo) searches the public Greenhouse, Lever and Ashby job board APIs, which list every open role a company posts as JSON with no key and no scraping. They replace the old LinkedIn crawler, which broke LinkedIn's terms. `Project/job_boards.py` asks every board at once, keeps jobs whose title holds every keyword word and whose location contains the location (`remote` also matches jobs marked remote), and returns them newest first in the same shape as the sample jobs, with descriptions cut to 4,000 characters. A board that fails is listed under `boards` with its error and never stops the search. The boards come from `CAREERPILOT_JOB_BOARDS`, described in `Project/.env.example`, and the route works the same in mock and live mode because it needs no account. In live mode `/trigger` uses the same search in place of the old Apify job search webhook. It saves up to 50 matching board jobs to MongoDB with `jobId` as the key, so a repeat search updates jobs instead of adding copies, stamps them with the search time that `/latest_jobs` sorts on, and then scores the first six of them against the resume with Groq (see Resume scoring below). When the search form at `/jobs` is sent, the page lists up to ten of these openings under the form with a link to each posting.

**Running the backend on a host**

Hosts run the backend with gunicorn, which reads its settings from `Project/gunicorn.conf.py`. It listens on the `PORT` variable that the host provides and falls back to 5001 when that is not set. It keeps a single worker with a few threads, because the interview agent processes are tracked inside that one worker.

```bash
cd Project
PORT=7860 CAREERPILOT_ALLOWED_ORIGINS=https://your-frontend.vercel.app gunicorn backend:app
```

Browsers may only call the backend from the origins listed in `CAREERPILOT_ALLOWED_ORIGINS`, separated by commas. When it is not set, only pages on `localhost` or `127.0.0.1` and pages opened straight from disk are allowed, which keeps local work unchanged.

**Hosted demo**

The demo runs on two free Vercel projects, both published by `.github/workflows/deploy.yml` on every push to `main`. The workflow runs the backend tests and the interview room's typecheck and tests, then publishes `careerpilot-demo` (the backend in mock mode as a Python function under `/api`, beside the two redirect pages built into `site/` by `scripts/build-site.mjs`) and `careerpilot-meet` (the Next.js app in `meet/` with the search page, the dashboard and the interview room). It publishes `careerpilot-demo` once more so its pages send visitors to the hosted room and the backend accepts calls from the room, and finally runs `.github/scripts/live_check.py` against both addresses. Each project is deployed by `.github/scripts/vercel_deploy.sh`, which prints the stable address found by `.github/scripts/production_url.py`.

A second, static copy of the demo goes to GitHub Pages from `.github/workflows/pages.yml` on every push to `main`, and it needs no repository secret. It is the same Next.js search page and dashboard as the hosted room, exported as plain files. GitHub Pages can only serve files, so the workflow runs the backend tests, records the mock backend's answers to every call the pages make with `scripts/record_demo_api.py`, and builds the copy with `scripts/build-static-demo.mjs`. That script copies `meet` without its API routes and live room, puts a short notice from `meet/static-demo` where the room would be, adds the recording as `demo-api.json` and exports the pages under `/CareerPilot`. In the browser `meet/lib/staticDemo.ts` answers the backend calls from the recording, so the search form, the dashboard with its sample jobs and the Train button all work. Before publishing, the workflow serves the copy locally and runs `live_check.py --static` and `browser_check.py` against it. `.github/scripts/publish_gh_pages.sh` then commits the build to the `gh-pages` branch with the workflow's own token, adding one commit per build without forcing, and the workflow ends with `live_check.py --static` against https://rohitdurbha.github.io/CareerPilot. GitHub Pages has to serve the `gh-pages` branch, which is set once in Settings, Pages. To build the same copy locally, run `npm ci` in `meet`, then `python scripts/record_demo_api.py demo-api.json` and `CAREERPILOT_DEMO_RESPONSES=demo-api.json node scripts/build-static-demo.mjs pages-site`.

It needs the `VERCEL_TOKEN` repository secret. The `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` secrets are optional. Without them the room still loads, `/api/health` lists what is missing, and joining shows that message instead of failing silently.

The hosted backend reads the same settings as `Project/.env.example`, passed in from repository secrets by `.github/scripts/backend_flags.sh`.

| Secret | What it is |
| --- | --- |
| `MONGO_URI` | Connection string of the MongoDB Atlas cluster that holds the scored jobs. A free M0 cluster is enough. In Atlas, allow access from anywhere (`0.0.0.0/0`), because Vercel functions have no fixed address. |
| `ACTIVEPIECES_JOB_SEARCH_WEBHOOK` | Webhook URL of the Activepieces flow that `/upload_resume` posts to. Job searches from `/trigger` use the public job boards instead. |
| `GROQ_API_KEY` | Groq key that scores the resume against those jobs. The same secret runs the daily key check. |
| `MONGO_DB`, `MONGO_COLLECTION` | Optional database and collection names, defaulting to `scrapped_jobs` and `Careerpilot`. |

The backend leaves mock mode only when the first three are all saved, so a half finished setup keeps showing the sample jobs instead of a broken page.

`GET /health` (or `/api/health` on the hosted demo) reports whether the backend is in mock or live mode, which of MongoDB, the Activepieces webhook and the Groq key are configured, and `missing`, the variables live mode still needs. It only answers yes or no for each service and never shows a connection string, webhook address or key. MongoDB counts as configured once `MONGO_URI` points somewhere other than the local default. The live check fails when `ready` is false.

**Resume scoring**

In live mode `/trigger` scores the resume against the jobs it just saved with Groq `openai/gpt-oss-20b`, replacing the old Activepieces resume match webhook. `Project/resume_scoring.py` asks the model for three parts of the fit from 0 to 100 and works out the overall `resumeScore` from fixed weights, so the breakdown always adds up to the number shown.

| Part | Weight | What it measures |
| --- | --- | --- |
| Skills | 50% | Required skills the resume shows |
| Experience | 35% | How close past work is to the job's duties and level |
| Education | 15% | Degrees, coursework or certifications the job asks for |

Each scored job gets `resumeScore`, `scoreBreakdown`, up to six `matchedSkills` and `missingSkills`, and a one sentence `scoreSummary`, saved on the job in MongoDB. The dashboard shows them under each score. The sample scores in mock mode follow the same weights.

Scoring stays inside the Groq free tier. The resume is cut to 3,500 characters and each description to 800, three jobs go in one request with output capped at 700 tokens and low reasoning effort, and one search scores at most six jobs in two requests, about 6,100 tokens at worst, which is under 80% of the 8K tokens a minute. Scoring may use 30% of the model's daily limits, which is 300 requests and 60,000 tokens or about nine searches a day, and the mock interviews keep 50%. The day's usage is counted in a `groq_usage` collection next to the jobs, so every serverless call sees the same total. When the share is used up, or Groq answers 429, scoring stops for that search without retrying and the jobs stay unscored. Every request prints its prompt, completion and total tokens and the day's running total to the function log.

**LLM keys and free tier limits**

`.github/workflows/key-check.yml` sends one short prompt a day to each provider with the `GROQ_API_KEY` and `GEMINI_API_KEY` secrets, and logs the tokens each one counted. Both keys are on free tiers.

| Provider | Model | Free tier limits (checked December 3, 2026) |
| --- | --- | --- |
| Groq | `openai/gpt-oss-20b`, for resume scoring, the interviewer and the key check | 30 requests and 8K tokens a minute, 1K requests and 200K tokens a day |
| Gemini | `gemini-3.5-flash-lite` (2.5 Flash-Lite is closed to new users) | Shown only in the Google AI Studio dashboard for each key |

**Backend and interview room addresses**

The search page, the dashboard and the interview room are all pages of the Next.js app in `meet`, at `/jobs`, `/dashboard` and `/`. They reach the backend through `NEXT_PUBLIC_CAREERPILOT_API_URL`, which falls back to `http://localhost:5001` when it is not set, so nothing needs changing for local work. The old plain HTML pages are gone. On the hosted demo, `scripts/build-site.mjs` only writes a small `index.html` and `dashboard.html` that send visitors to the room's `/jobs` and `/dashboard`, using the `CAREERPILOT_MEET_URL` address the deploy passes in.

Start the interview room from the `meet` folder in a second terminal. Copy `meet/.env.example` to `meet/.env.local` first and fill in your LiveKit project URL, API key and API secret.

```bash
cd meet
cp .env.example .env.local
npm install
npm run dev
```

The LiveKit key and secret are read only on the server, by the route that signs room tokens, through `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET`. Older setups used names starting with `NEXT_PUBLIC_`, which Next.js copies into the browser bundle, so the room now ignores those and asks for the server-only names instead. If you had the secret under the old name anywhere public, rotate it in the LiveKit Cloud dashboard.

The mock interview agents in `interview_agent/` need a LiveKit server, which you can run locally with Docker or point at LiveKit Cloud.
