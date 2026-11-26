# R04 Question Generation and Answer Evaluation POC

A local FastAPI application for generating interview questions from a job
description or other supplied content, then evaluating typed candidate answers.
Question generation and evaluation use a locally running Ollama model (default:
`qwen3:8b`). SQLite is the default database; PostgreSQL is optional.

This is a proof of concept, not a production hiring system. It does not provide
user authentication or access control. Use synthetic or otherwise approved data,
and protect the local database and machine where candidate answers are stored.

## What the application does

1. The browser UI sends supplied content to `POST /api/generate`.
2. The backend asks Ollama to generate a structured set of 10 interview
   questions and saves the interview and questions to the configured database.
3. A recruiter enters an answer beneath a question. `POST /api/evaluate-answer`
   sends the answer, question, and active rubric to the local model.
4. The backend validates the model response, verifies evidence quotes against
   the original answer, calculates the weighted score, and saves the answer and
   evaluation.
5. The UI displays the evaluation report. Earlier answer submissions are kept
   in the database as history.

The evaluator requires one of `Poor`, `Fair`, `Good`, or `Excellent` for answer
completeness. Evidence must be an exact quote from the answer and no more than
25 words. Model-suggested dimension scores are integers from 1 to 5; the backend
calculates the weighted total. The current scoring formula has a minimum score
of 20/100 because each dimension must score at least 1.

## Requirements

- Python 3.14 or newer
- [Ollama](https://ollama.com/) and the `qwen3:8b` model
- Git, to clone or update the project
- Docker Desktop only if you choose the optional PostgreSQL setup

## Clone the repository

```powershell
git clone https://github.com/dakshita-arora/question-generation-and-evaluation-poc.git
cd question-generation-and-evaluation-poc
```

The repository is private, so sign in with a GitHub account that has access.
With Git for Windows and Git Credential Manager installed, you can start a
browser sign-in from a terminal:

```powershell
git-credential-manager github login --username YOUR_GITHUB_USERNAME --browser
```

Complete GitHub's authorization in the browser. Do not put a password or access
token in a Git URL or in this README.

## Install and configure

### Windows PowerShell

From the project directory:

```powershell
py -3.14 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
ollama pull qwen3:8b
```

If PowerShell says script execution is disabled when activating the environment,
follow your organization's policy for enabling local virtual-environment
activation, or use `venv\Scripts\python.exe` directly instead of activating it.

### macOS or Linux

From the project directory:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
ollama pull qwen3:8b
```

The app loads `.env` from the project root. The checked-in `.env.example`
contains safe local defaults. Edit your local `.env` if needed; never commit it.

| Variable | Purpose | Default |
| --- | --- | --- |
| `DATABASE_URL` | Database connection URL. Leave unset for the default SQLite database. | `data/interview_poc.db` |
| `OLLAMA_BASE_URL` | URL of the Ollama service. | `http://localhost:11434` |
| `OLLAMA_MODEL` | Model used for question generation. | `qwen3:8b` |
| `EVAL_NUM_CTX` | Evaluation context window. | `8192` |
| `EVAL_NUM_PREDICT` | Maximum generated evaluation tokens. | `3072` |
| `EVAL_TEMPERATURE` | Evaluation sampling temperature. | `0` |
| `EVAL_SEED` | Evaluation sampling seed. | `42` |
| `EVAL_THINK` | Whether to enable model thinking. | `false` |
| `EVAL_MAX_ANSWER_CHARS` | Maximum accepted answer length. | `5000` |

## Run locally

Ollama normally starts its service automatically after installation. If it is
not running, start it in one terminal:

```powershell
ollama serve
```

In another terminal, activate the virtual environment if needed, then run:

```powershell
uvicorn app.main:app --reload
```

Open:

- App: <http://127.0.0.1:8000>
- API documentation: <http://127.0.0.1:8000/docs>
- Live health status: <http://127.0.0.1:8000/api/health>

Stop the development server with `Ctrl+C`.

## Database options

### Default: SQLite

No separate database installation is needed. On startup, the app creates the
SQLite database at `data/interview_poc.db`, creates tables, and seeds the
default rubric. The `data/*.db` files are ignored by Git and stay on your
machine.

The app checks the live database health and SQLite schema. If an old database
schema is detected, health reports `schema_mismatch` and question saving returns
HTTP 503 rather than silently returning questions without IDs. The server logs
the repair instructions. Stop the app before replacing an outdated database;
back it up first if you need its contents. The app does not automatically delete
or migrate the SQLite file.

### Optional: PostgreSQL with Docker

1. Install and start Docker Desktop.
2. In `.env`, uncomment and configure the `DATABASE_URL` line from
   `.env.example`. The checked-in Docker Compose credentials are for local
   development only; replace them if you change the local setup.
3. From the project root, start PostgreSQL and apply migrations:

```powershell
docker compose up -d postgres
python -m alembic -c migrations/alembic.ini upgrade head
```

The Compose service maps PostgreSQL to port `5433` on your machine. The helper
script creates `.env` if needed; in default SQLite mode, the app creates the
database when it starts:

```powershell
.\scripts\dev_setup.ps1
```

To use the PostgreSQL helper, first configure `DATABASE_URL` in `.env`, then run:

```powershell
.\scripts\dev_setup.ps1 -Postgres
```

The helper waits for the container to become healthy and applies Alembic
migrations. Do not use the development Compose credentials for a production
deployment.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Live database and Ollama health. |
| `POST` | `/api/generate` | Generate and persist an interview question set. |
| `POST` | `/api/evaluate-answer` | Save and evaluate a candidate answer. |
| `GET` | `/api/evaluations/{evaluation_id}` | Retrieve a saved evaluation report. |
| `GET` | `/api/interviews/{interview_id}/evaluations` | Retrieve the latest evaluations for an interview. |

See the v2 section below for the follow-up interview API.

Use `/docs` for request and response schemas. A database save failure during
generation returns HTTP 503 with a user-safe message. Evaluation requires saved
interview and question IDs, so it is unavailable when the database is not
configured or reachable.

## Signal-driven follow-up interviews (v2)

A text interview where **code decides every follow-up and the LLM only phrases it**,
following the question-bank design: competency → rubric → signals → question.
Open <http://127.0.0.1:8000/app/> (the old `/interview` URL redirects there).

### Web UI (`web/`)

React + TypeScript + Tailwind with [shadcn/ui](https://ui.shadcn.com) components
(vendored source in `web/src/components/ui`), Framer Motion for animation and one
Aceternity-style text-generate effect for new questions. Built inside Docker
(multi-stage `Dockerfile`), served by FastAPI under `/app`.

| Screen | URL | For |
| --- | --- | --- |
| Console | `/app/` | Recruiter: create an interview, copy the candidate link, see recent interviews. |
| Exam | `/app/exam/{session_id}` | Candidate: welcome screen, one prompt at a time, follow-ups, completion. |
| Review | `/app/review/{session_id}` | Recruiter: live transcript, why each follow-up was asked, signal evidence. |

The exam screen calls only `GET/POST /api/v2/exam/...`, which never return
signals, quotes, decision reasons or follow-up types, so the candidate cannot
see what is being evaluated. Details handled in the exam: per-turn draft
autosave (survives refresh), resume mid-question, clock-skew-safe timer with a
suggested (not enforced) time, short-answer confirmation, Ctrl/Cmd+Enter,
answers kept on any error, scroll to each new follow-up, mobile progress strip,
light/dark theme without flash, reduced-motion support, and route-level code
splitting (candidates download only the exam bundle).

Frontend development (hot reload, proxies `/api` to the running app):

```powershell
cd web
npm ci
npm run dev   # http://127.0.0.1:5173/app/
```

On machines where Smart App Control blocks Node's native binaries, run the same
commands in a `node:22-alpine` container, or just rebuild the app image.

### How one answer is processed

```
answer ─► detect signals (LLM) ─► verify every quote in code ─► merge state
       ─► policy decides (code) ─► phrase follow-up (LLM, guarded) ─► commit
```

| Step | Owner | Rule |
| --- | --- | --- |
| Detect | LLM | For each signal of the question: `present`, `partial` or `absent`, with an exact quote. |
| Verify | Code | A quote not found in the candidate's own words downgrades the signal to `absent` (no quote, no credit). Interviewer text never counts. |
| Merge | Code | Status only moves up. Evidence that appears after a follow-up targeted it is marked `prompted`, which should cap the rubric level. |
| Decide | Code | Missing core → **probe**; shallow core → **challenge**; red flag → **challenge**; missing/shallow supporting → probe/challenge; all covered → **extend** once; otherwise **end**. One follow-up per signal, fixed budget per question. |
| Phrase | LLM | Rewords a reviewed template. Rejected (and the template used verbatim) if it names the expected answer (`leak_terms`), mentions protected attributes, runs too long or asks too many questions. |

Each answer is one transaction. If a model call fails, nothing is saved and the
same answer can be resubmitted.

### Question generation and selection

- **Question bank as files** in `question_bank/` (competencies with BARS 1-4
  anchors, job profiles, question families with variants and signals, resume
  templates), reviewed through pull requests. Everything is validated on load;
  `tests/test_followup_bank.py` is the content CI.
- **Planner**: per job competency, it filters (approved, level, time, difficulty,
  not seen by this candidate), ranks (JD relevance minus overuse) and picks the
  least-used variant. Every exclusion is recorded with its reason.
- **Resume probes**: the LLM picks a claim (verified as an exact resume quote) and
  words a question from a fixed template; the signals always come from the
  template, so candidates stay comparable. On failure it falls back to the bank.
- **Bank drafts (gap fill)**: `POST /api/v2/bank/drafts` drafts a full question
  family from a brief and runs checks (near-duplicate, protected attributes,
  leaking probes or prompt, signal mix). The result is always a `draft`; an SME
  approves it by committing the file.

### v2 API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v2/bank` | Competencies, jobs, questions and templates. |
| `GET` | `/api/v2/samples` | Synthetic sample JD and resume. |
| `POST` | `/api/v2/sessions` | Plan and start an interview (returns the blueprint). |
| `GET` | `/api/v2/sessions` | Recent interviews (console list). |
| `GET` | `/api/v2/sessions/{id}` | Transcript, signal states, decisions and versions. |
| `POST` | `/api/v2/sessions/{id}/answers` | Submit an answer and get the next prompt (recruiter/debug view). |
| `GET` | `/api/v2/exam/{id}` | Candidate-safe state: current prompt, thread, progress, timing. |
| `POST` | `/api/v2/exam/{id}/answers` | Candidate answer; returns the candidate-safe state. |
| `POST` | `/api/v2/resume-probes` | Preview a resume probe. |
| `POST` | `/api/v2/bank/drafts` | Draft a new bank question for SME review. |

Every session records the bank, planner, policy, prompt and model versions it ran with.

### Simulated candidates

```powershell
docker compose exec -e RUN_LIVE=1 app python scripts/simulate_followups.py
```

Scripted personas (strong, average, weak, keyword stuffer, prompt injection)
compare detected signals with expected labels and check the first follow-up
decision. Detection accuracy is the number to watch: if detection is wrong, the
policy is consistently wrong. Labels are author judgements on synthetic answers.

### Out of scope for this POC

Competency scoring from signal evidence (two judges, must-have gate), voice,
statistical difficulty calibration, and an authoring UI. Signal states with
quotes and `prompted` flags are stored so scoring can be added on top.

## Question sets from a job description

Upload a JD (`/app/sets/new`). The model plans 5-7 interview sections and suggests about 50 questions. A recruiter keeps at least 20, with every section covered, and edits the wording if needed. Code checks every step: JD quotes, protected attributes, duplicates, and signal rules. Each candidate's resume is then matched against the approved questions, and a strong fit needs a verified resume quote. The best fits become a text or voice interview on the same follow-up engine. Details: [docs/QUESTION_SETS.md](docs/QUESTION_SETS.md).

## Voice interview and API inspector

The voice-compare POC's STT/TTS adapters now drive a voice version of the interview at `/app/voice/{session_id}`. The interviewer speaks, the candidate answers out loud, checks the transcript and sends it. Follow-ups use the same engine.

- **Vendor toggle:** pick the STT vendor (Deepgram, Sarvam, AssemblyAI, ElevenLabs Scribe, AWS) and TTS vendor (Sarvam, Smallest, ElevenLabs, Cartesia, Polly) mid-interview.
- **Cost:** live STT, TTS and LLM spend against a per-interview budget.
- **Inspector** (`INSPECTOR_ENABLED=true`, POC only): an ⓘ at every step shows the exact request, the response, and a server-side trace waterfall (vendor HTTP with keys redacted, LLM prompt and output, policy decision).

The question bank also covers a full loop now: 20 question families, 6 competencies, and 3 jobs including `senior-backend-fintech-loop` and `backend-engineer-mid`.

Details, the loopholes closed, and what is still open: [docs/VOICE_AND_INSPECTOR.md](docs/VOICE_AND_INSPECTOR.md).

## Using Groq instead of Ollama

Set these in `.env` (never commit it):

```
LLM_PROVIDER=groq
GROQ_API_KEY=your-key
GROQ_MODEL=openai/gpt-oss-120b
```

On Groq's free tier (8,000 tokens per minute), each interview answer uses two
model calls, so expect roughly two answers per minute. Rate-limited calls wait
and retry automatically.

## Run with Docker

```powershell
docker compose up -d --build app
docker compose exec app python -m pytest -q
```

The container reads `.env` at runtime and keeps the SQLite database in `./data`.

## Tests and benchmark

Run the automated test suite from the project root:

```powershell
python -m pytest -q
```

Most tests mock Ollama and do not require a running model. Live model tests use
`RUN_LIVE=1`. The benchmark does not require a database:

```powershell
$env:RUN_LIVE = "1"
python scripts/run_benchmark.py
```

Benchmark ranges are draft agent estimates, not verified ground truth. Human
review is needed before making claims about model quality.

## Troubleshooting

- **Ollama is unreachable:** Confirm the Ollama service is running, then check
  `OLLAMA_BASE_URL` and `OLLAMA_MODEL` in `.env`. Run `ollama list` to check
  whether `qwen3:8b` is installed.
- **Database is unhealthy or generation returns 503:** Open
  `/api/health` and read the database detail. For an outdated SQLite schema,
  stop the app, back up any data you need, remove `data/interview_poc.db`, and
  restart the app so it can create a fresh database.
- **PostgreSQL reports `unreachable`:** Check that Docker Desktop is running
  and that the PostgreSQL container is healthy (`docker compose ps`).
- **PostgreSQL reports `not_migrated`:** Run
  `python -m alembic -c migrations/alembic.ini upgrade head`.
- **Port 8000 is already in use:** Stop the other local server or run Uvicorn
  on another port, for example `uvicorn app.main:app --reload --port 8001`.

## Commit and push your changes

After editing files in your clone, review what will be committed. Make sure
`.env`, candidate data, and local database files are not staged:

```powershell
git status
git add -A
git diff --cached --stat
git commit -m "Describe your change"
git push
```

For the first push of a new local branch, set its upstream:

```powershell
git push -u origin BRANCH_NAME
```

For example, the default project branch is `main`. After cloning, `git push`
normally works without `-u` because the branch already tracks `origin/main`.
If GitHub requests authentication, complete the Git Credential Manager browser
flow above. Never commit `.env`, passwords, tokens, database files, or real
candidate answers.
