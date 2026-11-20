# R04 Question Generation POC

A local FastAPI application that generates 10 interview questions and evaluates
typed candidate answers with Qwen3-8B through Ollama. PostgreSQL stores
interviews, questions, direct candidate answers, and evaluations. By default it
saves to a local SQLite file (`data/interview_poc.db`), so no Docker or database
password is needed. PostgreSQL is optional. No external LLM API or authentication
is used.

## Requirements

- Python 3.14 or newer
- Docker Desktop (only if you choose PostgreSQL)
- Ollama 0.9 or newer
- Qwen3-8B

## Install

```powershell
py -3.14 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
ollama pull qwen3:8b
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` locally if needed. Do not commit `.env`.

## Database

Nothing to do. On first start the app creates `data/interview_poc.db`, all
tables, and the default rubric. Your questions, answers, and evaluations stay
in that file between restarts. Delete the file to start fresh.

### Optional: PostgreSQL

In `.env`, un-comment the `DATABASE_URL=postgresql+psycopg://...` line, then:

```powershell
docker compose up -d postgres
alembic -c migrations/alembic.ini upgrade head
```

The development credentials are placeholders in `docker-compose.yml`. The
container listens on port **5433** to avoid clashing with a Windows PostgreSQL.
If you see `password authentication failed`, an old Docker volume has a
different password: run `docker compose down -v` and start again.
For an automated setup, run `.\scripts\dev_setup.ps1 -Postgres`.

## Start Ollama and FastAPI

```powershell
ollama serve
```

In another terminal:

```powershell
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` and `http://127.0.0.1:8000/docs`.

## Candidate answers

The candidate types an answer directly into the answer box below a question.
The submitted text is stored verbatim in `answers.answer_text`. A new answer
and evaluation row are created for every submission; earlier submissions remain
available in append-only history. There is no transcript or audio layer.

## Scoring

For each rubric dimension:

`dimension_points = (dimension_score / 5) * weight`

The backend rounds the final weighted total to one decimal place. The specified
formula has a minimum score of **20/100**, because every dimension is scored
from 1 to 5. Qwen suggests dimension scores only; the backend calculates the
weighted result.

## Tests

```powershell
python -m pytest -q
```

Live model tests require `RUN_LIVE=1`. The benchmark does not require a database:

```powershell
$env:RUN_LIVE="1"
python scripts/run_benchmark.py
```

Draft benchmark ranges are agent estimates, not verified ground truth. Human
review scores are required before model quality can be claimed.

## Database troubleshooting

Open `http://127.0.0.1:8000/api/health`. `database` should be `ok`.

- Answer boxes missing: the questions were not saved. Check `/api/health`, then
  remove any `DATABASE_URL` line from `.env` and restart the app.
- PostgreSQL mode only: `unreachable` means the container is not running;
  `not_migrated` means run `alembic -c migrations/alembic.ini upgrade head`.

Question generation continues when persistence is unavailable, but the response
then has null interview/question IDs and answer evaluation is disabled.
