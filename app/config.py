import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Default: a local SQLite file, so the POC saves data with no Docker or password.
# Set DATABASE_URL in .env to a postgresql+psycopg://... URL to use PostgreSQL instead.
DEFAULT_SQLITE_PATH = PROJECT_ROOT / "data" / "interview_poc.db"
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip() or (
    f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")
EVAL_NUM_CTX = int(os.getenv("EVAL_NUM_CTX", "8192"))
EVAL_NUM_PREDICT = int(os.getenv("EVAL_NUM_PREDICT", "3072"))
EVAL_TEMPERATURE = float(os.getenv("EVAL_TEMPERATURE", "0"))
EVAL_SEED = int(os.getenv("EVAL_SEED", "42"))
EVAL_THINK = os.getenv("EVAL_THINK", "false").strip().lower() in {"1", "true", "yes"}
EVAL_MAX_ANSWER_CHARS = int(os.getenv("EVAL_MAX_ANSWER_CHARS", "5000"))
