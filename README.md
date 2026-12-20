# CareerPilot

Live demo at https://careerpilot-demo-plum.vercel.app, where you can search live openings with your own resume. It opens the job search at https://careerpilot-meet.vercel.app/jobs, and your matches are on the dashboard at https://careerpilot-meet.vercel.app/dashboard. You can practice an interview for any of those jobs at https://careerpilot-meet.vercel.app/practice, and the live voice interview lives at https://careerpilot-meet.vercel.app once LiveKit keys are saved.

[![CI](https://github.com/rohitDurbha/CareerPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/rohitDurbha/CareerPilot/actions/workflows/ci.yml) [![Deploy](https://github.com/rohitDurbha/CareerPilot/actions/workflows/deploy.yml/badge.svg)](https://github.com/rohitDurbha/CareerPilot/actions/workflows/deploy.yml)

CareerPilot helps a job seeker find open roles, see how well their resume fits each one, and practice the interview out loud. You type a role and a location and upload a PDF resume. The backend pulls matching openings from public company job boards, scores your resume against the best of them with a free Groq model, and saves the results so the dashboard can show why each score came out the way it did. From any job on the dashboard you can start a voice mock interview with an AI interviewer that runs on free tier models too.

Everything here is built to run on free plans. The hosting is two free Vercel projects, the models are on the Groq free tier, and the job data comes from board APIs that need no key. Nothing should ever need a credit card.

## How the pieces fit

| Part | Folder | What it does |
| --- | --- | --- |
| Web app | `meet/` | Next.js app with the search page (`/jobs`), the dashboard (`/dashboard`), interview practice (`/practice`) and the LiveKit interview room (`/` and `/rooms/<name>`) |
| Backend | `Project/` | Flask API that searches the job boards, scores resumes, saves jobs to MongoDB and starts the interviewer |
| Interviewer | `interview_agent/` | LiveKit agent that listens with Whisper, answers with GPT-OSS 20B and speaks with Orpheus, all on Groq |
| Hosting glue | `api/`, `scripts/`, `.github/` | The Vercel function wrapper, the site and static demo builds, and the workflows that test and deploy |

A search starts on `/jobs`, which posts the role, location and resume to `/trigger`. In live mode the backend asks every board in `CAREERPILOT_JOB_BOARDS` at once and stops waiting after 25 seconds, so one slow board cannot hold a search past the Vercel function's 60 second limit. It then saves up to 50 matches to MongoDB keyed by `jobId` so a repeat search updates instead of duplicating, and scores the six best skill matches against the resume with Groq. The same form also goes to `/match_openings`, which ranks the openings by the skills the resume names and needs no key. The page keeps the ten best in the browser's own storage, adds any Groq scores to them, and the dashboard shows them from there with a link to clear them. The resume itself is never kept. A resume has to be a PDF of 4 MB or less, because the hosted backend is a Vercel function and Vercel refuses request bodies over 4.5 MB with a page that tells the visitor nothing. The search page checks the size before it uploads anything, and the backend answers a larger file with a 413 that gives the same reason. A PDF with no text in it, which is what a scanned resume usually is, gets a 400 that asks for a PDF exported from the visitor's editor. A visitor who has not searched yet sees what `/latest_jobs` returns, which in mock mode is three sample jobs labelled as samples and in live mode is recently found openings with nobody's scores on them, because scores go only to the visitor who sent the resume. A job fits the role when its title names it in any common wording. `Project/roles.py` knows that "SWE" and "Software Developer" are software engineers, that "front-end" is "frontend" and that "or" separates two roles, and it looks for a language such as Python in the description when the title names none. A job fits the location when it names the same area in any of the ways the boards write it. `Project/locations.py` knows metro areas ("San Jose, CA" also finds Palo Alto and "SF"), US states and their codes, a short list of countries and their main cities, and remote searches with a region such as "Remote, US", which keeps remote jobs in that region or with no region named. Pressing Train on a job makes a fresh room name, calls `/run_agents`, which starts the interviewer in that room with the job title and description, and then opens the room inside the same app. When no interviewer was started, as in mock mode or once the day's interviews are used up, Train opens `/practice` for the same job instead. Leaving the room stops only that room's interviewer.

`/practice` is a six question interview that needs no key, account or model. `meet/lib/practice.ts` writes the questions from the job's title, its company and the skills the posting shares with the resume or adds to it. A visitor types each answer or speaks it through the browser's own speech recognition, and gets plain checks on length, naming the skill, a real example, a result and filler words. These are text rules and not a judgement by a model. The answers stay in the page and are never sent to the backend.

A serverless function cannot keep an interviewer process running, so the hosted backend never starts one itself. When the three LiveKit values are set, `/run_agents` makes the room and asks LiveKit to dispatch the interviewer worker (`interview_agent/Dockerfile`, registered as `careerpilot-interviewer`) to it with the job as metadata, and leaving the room closes it so the worker is released. The backend allows `CAREERPILOT_INTERVIEWS_PER_DAY` dispatches a day, counted in an `interview_starts` collection, and answers 429 after that. On Vercel without LiveKit it answers 503 naming the missing variables, and `GET /health` says how interviews start under `interviewer`. Running the backend on your own machine without LiveKit dispatch still starts `interviewer.py connect --room` as a local process.

The backend routes are small enough to list here.

| Route | Purpose |
| --- | --- |
| `GET /health` | Reports mock or live mode and which services are configured, never their values |
| `POST /trigger` | Runs a search and scores the resume |
| `GET /job_boards?keyword=data&location=remote` | Searches the public boards directly, in both modes |
| `POST /match_openings` | Ranks live openings against a resume by skill, in both modes, and saves nothing |
| `GET /latest_jobs` | Returns the saved jobs, newest first and without scores |
| `POST /upload_resume` | Sends a resume to the Activepieces webhook |
| `POST /run_agents`, `GET /cancel_file1?room=` | Start the interviewer in one room, and stop it when the candidate leaves |

Job data comes from the public Greenhouse, Lever and Ashby board APIs, which list every role a company posts as JSON. They replaced an old LinkedIn crawler that broke LinkedIn's terms. A board that fails is reported with its error and never stops the search.

## Running it locally

The quickest way to see the whole app is mock mode, which needs no accounts at all. The backend replays the sample payloads in `Project/mock_data`, every answer carries `"mock": true`, and the interviewer buttons pretend to start and stop the agent.

```bash
cd Project
pip install -r requirements.txt
CAREERPILOT_MOCK=1 python backend.py        # listens on port 5001
```

Then start the web app in a second terminal. Its pages call `http://localhost:5001` unless `NEXT_PUBLIC_CAREERPILOT_API_URL` says otherwise.

```bash
cd meet
cp .env.example .env.local                  # LiveKit values are only needed for the room
npm install
npm run dev                                 # http://localhost:3000/jobs
```

For live mode, copy `Project/.env.example` to `Project/.env` and fill in MongoDB and a Groq key, then start the backend without `CAREERPILOT_MOCK`. The interviewer has its own `.env.example` and setup notes in `interview_agent/README.md`, and it needs a LiveKit server, either local through Docker or LiveKit Cloud.

Hosts run the backend with gunicorn, which reads `Project/gunicorn.conf.py` and listens on `PORT`. It keeps one worker with a few threads, because the interviewer processes are tracked inside that worker.

## Settings

Every setting is read from the environment, and the three `.env.example` files describe each one in more detail. Real `.env` files are ignored by git.

| Variable | Where | What it is |
| --- | --- | --- |
| `CAREERPILOT_MOCK` | backend | Set to `1` to replay the sample data instead of calling any service |
| `MONGO_URI` | backend | MongoDB connection string, and a free Atlas M0 cluster is enough |
| `MONGO_DB`, `MONGO_COLLECTION` | backend | Optional names, defaulting to `scrapped_jobs` and `Careerpilot` |
| `ACTIVEPIECES_JOB_SEARCH_WEBHOOK` | backend | Optional webhook that `/upload_resume` posts to. No page uses it |
| `GROQ_API_KEY` | backend, interviewer | Groq key for resume scoring and the interview |
| `CAREERPILOT_JOB_BOARDS` | backend | Boards to search, written as `kind:slug=Name` pairs separated by commas |
| `CAREERPILOT_ALLOWED_ORIGINS` | backend | Frontend addresses allowed to call the backend from a browser |
| `CAREERPILOT_INTERVIEWS_PER_DAY` | backend, interviewer | How many interviews share the daily Groq allowance, 2 by default. The backend refuses dispatches past it |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | web app, backend, interviewer | LiveKit server settings, read only on the server. The backend uses them to dispatch the interviewer |
| `NEXT_PUBLIC_CAREERPILOT_API_URL` | web app | Address of the backend, safe to expose to the browser |

The backend only leaves mock mode on the host when `MONGO_URI` and `GROQ_API_KEY` are both set, so a half finished setup keeps showing sample jobs instead of a broken page. `GET /health` lists whichever of them is still missing. The LiveKit key and secret must never get a `NEXT_PUBLIC_` prefix, because Next.js copies those variables into the code that ships to the browser.

## Free tier models and limits

Every key is on a free tier, so each call is sized to fit inside the published limits.

| Provider | Model | Used for | Free tier limits |
| --- | --- | --- | --- |
| Groq | `openai/gpt-oss-20b` | Resume scoring, the interviewer's replies, the key check | 10 requests and 8K tokens a minute, 100 requests and 200K tokens a day |
| Groq | `whisper-large-v3-turbo` | The interviewer's ears | 100 requests a day, down from 2,000 on December 15, 2026, as Groq reported to the key check |
| Groq | `canopylabs/orpheus-v1-english` | The interviewer's voice | 100 requests and 3,600 tokens a day, 200 characters a request |
| Gemini | `gemini-3.5-flash-lite` | The daily key check | Shown only in the Google AI Studio dashboard for each key |
| LiveKit Cloud | Build plan agent hosting | Running the interviewer worker | One agent deployment, 5 concurrent agent sessions and 1,000 agent session minutes a month, no cold start prevention |

The Groq figures are the base limits on Groq's rate limits page plus the daily requests Groq reports for this key, checked December 15, 2026. Groq lowered several of them that week, so the daily key check now compares the limits Groq reports with the ones in `interview_agent/groq_budget.py` and fails when Groq allows less. Resume scoring may use 30% of the GPT-OSS daily allowance and the interviews 50%, which leaves room for mistakes. A search cuts the resume to 3,500 characters and each description to 800, scores three jobs per request with output capped at 700 tokens, and stops after six jobs, so it costs about 6,100 tokens at most. The day's total lives in a `groq_usage` collection so every serverless call sees the same count. When the share runs out or Groq answers 429, scoring stops without retrying and the jobs stay unscored. Each request logs its tokens to the function log, and the interviewer logs what each model used when a session ends.

Two interviews a day of at most about fifteen minutes each come to roughly 900 agent minutes a month, inside LiveKit's 1,000. LiveKit closes an interview room two minutes after the last person leaves, so an abandoned tab does not keep the worker busy.

Resume scores combine three parts with fixed weights, so the breakdown always adds up to the number on the dashboard. Skills count for 50%, experience for 35% and education for 15%, and each job also gets up to six matched and missing skills with a one sentence summary.

## Tests

The Python tests cover the backend, the interviewer helpers and the deploy scripts. They block the network, so they run anywhere in a few seconds.

```bash
pip install -r Project/requirements.txt -r scripts/requirements.txt pytest
python -m pytest -q
```

The web app has a typecheck, Vitest unit tests and a production build.

```bash
cd meet
npm ci
npx tsc --noEmit && npm test && npm run build
```

`.github/workflows/ci.yml` runs all of that, plus a build of the static demo, on every push and pull request without any secrets.

## Deploys and checks

`.github/workflows/deploy.yml` publishes on every push to `main`. It runs the tests, deploys the backend and two small redirect pages to the `careerpilot-demo` Vercel project, deploys `meet` to `careerpilot-meet`, then republishes the first project so it points at the room. It finishes with `.github/scripts/live_check.py`, which asks every hosted page and API for a real answer, and `.github/scripts/browser_check.py`, which opens the search page and dashboard and answers a practice round in headless Chromium at desktop and phone width. In mock mode the browser check also uploads a small made up resume, searches, expects those openings on the dashboard, and presses Train on a sample job. A deploy only counts as working when both pass.

The repository secrets it reads are `VERCEL_TOKEN`, `MONGO_URI` and `GROQ_API_KEY`, and optionally `ACTIVEPIECES_JOB_SEARCH_WEBHOOK` and the three LiveKit values, which go to both the room and the backend. Without LiveKit the room still loads, and joining explains what is missing. CI also builds the interviewer worker image and checks it registers as `careerpilot-interviewer`.

`.github/workflows/pages.yml` builds a static copy of the same pages for GitHub Pages, answering the backend calls from a recording of the mock backend. It needs no secret and publishes to the `gh-pages` branch. GitHub Pages has to be switched on once in the repository settings before https://rohitdurbha.github.io/CareerPilot/ serves it, and until then the run ends with a warning instead of failing.

`.github/workflows/key-check.yml` sends one tiny request to each model every day, so a key or model that stops working shows up as a failed run rather than a broken feature.

## Roadmap

`ROADMAP.md` tracks what is done, what is next and anything that still needs the owner's accounts.
