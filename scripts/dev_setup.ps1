param(
    [switch]$Postgres
)

$ErrorActionPreference = "Stop"

# Create .env when it is missing OR empty (an empty file used to block setup).
if (-not (Test-Path -LiteralPath ".env") -or (Get-Item -LiteralPath ".env").Length -eq 0) {
    Copy-Item -LiteralPath ".env.example" -Destination ".env" -Force
    Write-Output "Created .env from .env.example."
}

if (-not $Postgres) {
    Write-Output "Using the local SQLite database (data/interview_poc.db). No Docker needed."
    Write-Output "Next: activate venv, start Ollama with qwen3:8b, then run uvicorn app.main:app --reload."
    exit 0
}

# Optional PostgreSQL mode: .\scripts\dev_setup.ps1 -Postgres
Write-Output "Edit .env and un-comment the DATABASE_URL line for PostgreSQL first."
docker compose up -d postgres
$containerId = docker compose ps -q postgres
if (-not $containerId) {
    throw "PostgreSQL container did not start."
}

$deadline = (Get-Date).AddMinutes(2)
do {
    $health = docker inspect --format '{{.State.Health.Status}}' $containerId
    if ($health -eq "healthy") {
        break
    }
    if ((Get-Date) -ge $deadline) {
        throw "Timed out waiting for PostgreSQL to become healthy."
    }
    Start-Sleep -Seconds 2
} while ($true)

python -m alembic -c migrations/alembic.ini upgrade head
Write-Output "PostgreSQL is ready and migrations are applied."
Write-Output "Next: activate venv, start Ollama with qwen3:8b, then run uvicorn app.main:app --reload."
