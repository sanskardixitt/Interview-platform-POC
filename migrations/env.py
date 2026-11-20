from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import DATABASE_URL
from app.db_models import Base

config = context.config
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is required to run Alembic migrations; configure it in .env."
    )
if DATABASE_URL.startswith("sqlite"):
    raise RuntimeError(
        "SQLite mode creates its tables automatically when the app starts. "
        "Alembic is only needed for PostgreSQL; set a postgresql+psycopg DATABASE_URL in .env."
    )
if DATABASE_URL in {"sqlite:///:memory:", "sqlite+pysqlite:///:memory:"}:
    raise RuntimeError("Alembic migrations cannot target in-memory SQLite.")
if config.config_file_name:
    fileConfig(config.config_file_name)
config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=DATABASE_URL, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
