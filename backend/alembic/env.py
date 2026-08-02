from logging.config import fileConfig

import app.models  # noqa: F401
from alembic import context
from app.core.config import get_settings
from app.db.base import Base
from sqlalchemy import engine_from_config, pool

settings = get_settings()
config = context.config

# The app talks to Postgres over asyncpg, but ``run_migrations_online`` below
# builds a *synchronous* engine (that is what Alembic's ``context.configure``
# wants a plain DBAPI connection for). Handing it a ``postgresql+asyncpg://``
# URL produced a driver that only works inside a greenlet, so every
# ``alembic upgrade head`` died with ``MissingGreenlet`` before running a single
# revision. Swap the driver to psycopg2 for the migration process only — same
# database, same credentials, a blocking DBAPI Alembic can actually drive.
config.set_main_option(
    "sqlalchemy.url",
    settings.database_url.replace("+asyncpg", "+psycopg2"),
)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


def run_migrations() -> None:
    if context.is_offline_mode():
        run_migrations_offline()
    else:
        run_migrations_online()


run_migrations()
