import logging
from typing import Any

import requests
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.config import DATABASE_URL, LLM_PROVIDER, OLLAMA_BASE_URL
from app.database import engine, is_sqlite_url
from app.db_models import Base

logger = logging.getLogger(__name__)


def expected_migration_head() -> str:
    config = Config("migrations/alembic.ini")
    return ScriptDirectory.from_config(config).get_current_head() or ""


def check_database() -> tuple[str, str]:
    if not DATABASE_URL or engine is None:
        message = "DATABASE_URL is not configured."
        logger.error(message)
        return "unconfigured", message
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error("Database health check failed: %s", type(exc).__name__)
        return "unreachable", "Configured database could not be reached."
    if is_sqlite_url(DATABASE_URL):
        try:
            inspector = inspect(engine)
            existing_tables = set(inspector.get_table_names())
            expected_tables = set(Base.metadata.tables)
            if not expected_tables.issubset(existing_tables):
                return (
                    "schema_mismatch",
                    "Local database schema is outdated. Stop the app, delete "
                    "data/interview_poc.db, and restart.",
                )
            for table_name, table in Base.metadata.tables.items():
                existing_columns = {
                    column["name"] for column in inspector.get_columns(table_name)
                }
                expected_columns = {column.name for column in table.columns}
                if not expected_columns.issubset(existing_columns):
                    return (
                        "schema_mismatch",
                        "Local database schema is outdated. Stop the app, delete "
                        "data/interview_poc.db, and restart.",
                    )
        except SQLAlchemyError as exc:
            logger.error("Database schema check failed: %s", type(exc).__name__)
            return "unreachable", "Configured database could not be reached."
        return "ok", "Local SQLite database is ready."
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
        if revision != expected_migration_head():
            return "not_migrated", "Database migrations are not at the current head."
    except SQLAlchemyError:
        return "not_migrated", "Database migrations have not been applied."
    return "ok", "Database connection and migration revision are healthy."


def check_ollama() -> tuple[str, str]:
    if LLM_PROVIDER == "groq":
        from app.llm_client import check_groq

        return check_groq()
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Ollama health check failed: %s", type(exc).__name__)
        return "unreachable", "Ollama could not be reached."
    return "ok", "Ollama is reachable."


def collect_health() -> dict[str, Any]:
    database, database_detail = check_database()
    ollama, ollama_detail = check_ollama()
    return {
        "database": database,
        "ollama": ollama,
        "details": {
            "database": database_detail,
            "ollama": ollama_detail,
        },
    }
