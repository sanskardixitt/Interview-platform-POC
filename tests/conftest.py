import os
import tempfile
from pathlib import Path

# Keep tests away from the real data/interview_poc.db file.
_test_dir = Path(tempfile.mkdtemp(prefix="interview_poc_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_test_dir / 'test.db').as_posix()}"
