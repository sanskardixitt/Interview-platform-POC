import logging
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL

logger = logging.getLogger(__name__)


def is_sqlite_url(url: str | None) -> bool:
    return bool(url) and url.startswith("sqlite")


def _ensure_sqlite_folder(url: str) -> None:
    database = make_url(url).database
    if database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)


if DATABASE_URL:
    connect_args: dict = {}
    if is_sqlite_url(DATABASE_URL):
        _ensure_sqlite_folder(DATABASE_URL)
        # Evaluation requests run in worker threads; wait instead of failing on a lock.
        connect_args = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
else:
    engine = None
    SessionLocal = None


def init_local_database() -> None:
    """Create tables and the default rubric when running on the local SQLite file.

    PostgreSQL keeps using Alembic migrations; this never touches it.
    """
    if engine is None or SessionLocal is None or not is_sqlite_url(DATABASE_URL):
        return
    from app.db_models import Base
    from app.evaluation.rubric import seed_rubric

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_rubric(db)
    logger.info("Local SQLite database ready at %s", make_url(DATABASE_URL).database)


def get_db() -> Iterator[Session | None]:
    if SessionLocal is None:
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
