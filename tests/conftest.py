import os
import tempfile
from pathlib import Path

# Keep tests away from the real data/interview_poc.db file.
_test_dir = Path(tempfile.mkdtemp(prefix="interview_poc_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_test_dir / 'test.db').as_posix()}"

# Unit tests mock the Ollama HTTP API; keep them on the Ollama provider even when
# a developer's .env selects Groq. Live runs (RUN_LIVE=1) use the .env setting.
if os.getenv("RUN_LIVE") != "1":
    os.environ["LLM_PROVIDER"] = "ollama"
