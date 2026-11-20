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

Use `/docs` for request and response schemas. A database save failure during
generation returns HTTP 503 with a user-safe message. Evaluation requires saved
interview and question IDs, so it is unavailable when the database is not
configured or reachable.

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
