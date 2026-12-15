"""Database engine creation, SQLite/PostgreSQL policies, and transaction helpers."""

import os
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import Request
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings


def _configure_sqlite_pragmas(dbapi_connection: Any, *, enable_wal: bool) -> None:
    """Enforce foreign keys, busy timeout, and WAL mode on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA busy_timeout = 5000;")
        if enable_wal:
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA synchronous = NORMAL;")
    finally:
        cursor.close()


def create_sqlite_engine(database_url: str) -> Engine:
    """Create a SQLite SQLAlchemy engine with safe local development settings."""
    is_memory = ":memory:" in database_url
    engine_kwargs: dict[str, Any] = {
        "connect_args": {"check_same_thread": False},
        "future": True,
    }
    if is_memory:
        engine_kwargs["poolclass"] = StaticPool

    engine = create_engine(database_url, **engine_kwargs)
    event.listen(
        engine,
        "connect",
        lambda conn, _record: _configure_sqlite_pragmas(conn, enable_wal=not is_memory),
    )
    return engine


def create_postgres_engine(database_url: str) -> Engine:
    """Create a PostgreSQL SQLAlchemy engine configured for production concurrency."""
    is_serverless = bool(os.getenv("VERCEL"))
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=2 if is_serverless else 10,
        max_overflow=3 if is_serverless else 20,
        pool_recycle=300 if is_serverless else 1800,
        future=True,
    )


def build_engine(settings: Settings | None = None) -> Engine:
    """Build the appropriate synchronous SQLAlchemy engine for the configured DB."""
    cfg = settings or get_settings()
    if cfg.is_sqlite:
        return create_sqlite_engine(cfg.database_url)
    return create_postgres_engine(cfg.database_url)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured SQLAlchemy session factory."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db(request: Request) -> Generator[Session, None, None]:
    """FastAPI dependency yielding a request-scoped database session."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction_scope(db: Session) -> Iterator[Session]:
    """Execute an atomic transaction; uses BEGIN IMMEDIATE on SQLite writers."""
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite" and not db.in_transaction():
        db.execute(text("BEGIN IMMEDIATE"))
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
