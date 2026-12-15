"""Unit tests for SQLite database foundation pragmas and transaction scope."""

import pytest
from app.db.session import create_session_factory, transaction_scope
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError


def test_sqlite_enforces_foreign_keys_and_wal_mode(test_engine: Engine) -> None:
    """SQLite connections enable foreign keys and WAL journal mode automatically."""
    with test_engine.connect() as conn:
        fk_enabled = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar_one()

    assert fk_enabled == 1
    assert str(journal_mode).lower() == "wal"


def test_sqlite_foreign_key_violation_raises_integrity_error(test_engine: Engine) -> None:
    """Inserting a child row with missing parent fails when FK pragma is active."""
    with test_engine.begin() as conn:
        conn.execute(text("CREATE TABLE parent_test (id INTEGER PRIMARY KEY)"))
        conn.execute(
            text(
                "CREATE TABLE child_test ("
                "id INTEGER PRIMARY KEY, "
                "parent_id INTEGER NOT NULL REFERENCES parent_test(id)"
                ")"
            )
        )

    session_factory = create_session_factory(test_engine)
    with session_factory() as db, pytest.raises(IntegrityError), transaction_scope(db):
        db.execute(text("INSERT INTO child_test (id, parent_id) VALUES (1, 999)"))


def test_transaction_scope_rolls_back_on_error(test_engine: Engine) -> None:
    """transaction_scope rolls back changes when an exception occurs mid-block."""
    with test_engine.begin() as conn:
        conn.execute(text("CREATE TABLE tx_test (id INTEGER PRIMARY KEY)"))

    session_factory = create_session_factory(test_engine)
    with session_factory() as db:
        with pytest.raises(RuntimeError), transaction_scope(db):
            db.execute(text("INSERT INTO tx_test (id) VALUES (1)"))
            raise RuntimeError("Simulated mid-transaction failure")

        count = db.execute(text("SELECT COUNT(*) FROM tx_test")).scalar_one()
        assert count == 0
