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

# LLM provider: "ollama" (local, default) or "groq" (hosted, OpenAI-compatible API).
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
ACTIVE_MODEL_NAME = GROQ_MODEL if LLM_PROVIDER == "groq" else OLLAMA_MODEL
EVAL_NUM_CTX = int(os.getenv("EVAL_NUM_CTX", "8192"))
EVAL_NUM_PREDICT = int(os.getenv("EVAL_NUM_PREDICT", "3072"))
EVAL_TEMPERATURE = float(os.getenv("EVAL_TEMPERATURE", "0"))
EVAL_SEED = int(os.getenv("EVAL_SEED", "42"))
EVAL_THINK = os.getenv("EVAL_THINK", "false").strip().lower() in {"1", "true", "yes"}
EVAL_MAX_ANSWER_CHARS = int(os.getenv("EVAL_MAX_ANSWER_CHARS", "5000"))

# --- POC inspector -----------------------------------------------------------
# Records every API request with the vendor/LLM calls it made, and serves them at
# /api/v2/traces. Traces include evaluation prompts and signals, so this must stay
# OFF anywhere a real candidate can reach the app.
INSPECTOR_ENABLED = os.getenv("INSPECTOR_ENABLED", "false").strip().lower() in {"1", "true", "yes"}

# LLM list prices (USD per 1M tokens) for cost estimates. Groq gpt-oss-120b,
# Nov 2026 third-party trackers; check console.groq.com for the live number.
_LLM_PRICE_DEFAULTS = {"groq": (0.15, 0.60), "ollama": (0.0, 0.0)}
LLM_USD_PER_M_INPUT = float(os.getenv("LLM_USD_PER_M_INPUT") or _LLM_PRICE_DEFAULTS.get(LLM_PROVIDER, (0, 0))[0])
LLM_USD_PER_M_OUTPUT = float(os.getenv("LLM_USD_PER_M_OUTPUT") or _LLM_PRICE_DEFAULTS.get(LLM_PROVIDER, (0, 0))[1])
