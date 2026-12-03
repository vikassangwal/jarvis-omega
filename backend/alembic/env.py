"""
JARVIS OMEGA - Alembic Migration Environment
=============================================
Supports synchronous SQLite/PostgreSQL URLs and normalizes ``sqlite+aiosqlite``
to synchronous ``sqlite`` so migrations run reliably without requiring greenlet.
"""
from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import MetaData, engine_from_config, pool, text
from sqlalchemy.engine import Connection

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata target for future declarative models / autogenerate
target_metadata = MetaData()

ASYNC_DRIVERS = ("+asyncpg", "+aiomysql")


def _normalize_url(url: str) -> str:
    """Normalize async SQLite driver URLs to standard sync sqlite:// for Alembic."""
    if url.startswith("sqlite+aiosqlite://"):
        return "sqlite://" + url[len("sqlite+aiosqlite://"):]
    return url


def _resolve_database_url() -> str:
    """Resolve database URL from Alembic -x args, env vars, or alembic.ini."""
    x_args = context.get_x_argument(as_dictionary=True)
    raw_url = (
        x_args.get("sqlalchemy.url")
        or x_args.get("db_url")
        or os.getenv("ALEMBIC_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or config.get_main_option("sqlalchemy.url")
    )
    if not raw_url:
        raise RuntimeError("No database URL configured for Alembic migrations.")

    url = _normalize_url(raw_url.strip())

    # Ensure parent directory exists for file-backed SQLite databases
    if _is_sqlite(url) and ":memory:" not in url:
        raw_path = url.split(":///", 1)[-1] if ":///" in url else ""
        if raw_path:
            db_path = Path(raw_path.split("?", 1)[0])
            db_path.parent.mkdir(parents=True, exist_ok=True)

    return url


def _is_sqlite(url: str) -> bool:
    return url.lstrip().lower().startswith("sqlite")


def _is_async(url: str) -> bool:
    lowered = url.lower()
    return any(driver in lowered for driver in ASYNC_DRIVERS)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without a live DBAPI connection."""
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=_is_sqlite(url),
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute migrations within a connection context."""
    is_sqlite = connection.dialect.name == "sqlite"
    if is_sqlite:
        connection.execute(text("PRAGMA foreign_keys=ON"))

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(url: str) -> None:
    """Run migrations using an async SQLAlchemy engine."""
    from sqlalchemy.ext.asyncio import async_engine_from_config

    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = url
    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (async or sync depending on URL)."""
    url = _resolve_database_url()
    config.set_main_option("sqlalchemy.url", url)

    if _is_async(url):
        asyncio.run(run_async_migrations(url))
        return

    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = url
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:
            do_run_migrations(connection)
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
