import asyncio
from logging.config import fileConfig
from typing import Any

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.engine.url import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.core.database import Base, _normalize_async_database_url
import app.models.all_models  # noqa: F401 - register all models on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    return _normalize_async_database_url(settings.DATABASE_URL)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


def _build_engine_args() -> tuple[URL, dict[str, Any]]:
    url = make_url(get_database_url())
    query = dict(url.query)
    sslmode = query.pop("sslmode", None)
    if sslmode is not None:
        url = url.set(query=query)

    connect_args: dict[str, Any] = {}
    host = (url.host or "").lower()
    requires_ssl = "supabase" in host or (
        isinstance(sslmode, str) and sslmode.lower() in {"require", "verify-ca", "verify-full"}
    )
    if requires_ssl:
        connect_args["ssl"] = "require"

    return url, connect_args


async def run_async_migrations() -> None:
    """Run migrations in 'online' mode using an async engine."""
    url, connect_args = _build_engine_args()

    connectable = create_async_engine(
        url,
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
