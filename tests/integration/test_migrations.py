"""Integration tests verifying Alembic upgrade/downgrade and model parity."""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from app.core.config import get_settings
from app.db.session import create_sqlite_engine
from app.models import Base
from sqlalchemy import inspect

EXPECTED_TABLES = {
    "audit_events",
    "batches",
    "idempotency_records",
    "medicines",
    "pharmacy_settings",
    "purchase_lines",
    "purchases",
    "refresh_tokens",
    "return_inspections",
    "sale_allocations",
    "sale_lines",
    "sale_return_allocations",
    "sale_return_lines",
    "sale_returns",
    "sales",
    "stock_adjustments",
    "stock_ledger",
    "supplier_return_lines",
    "supplier_returns",
    "suppliers",
    "users",
}


def test_alembic_upgrade_downgrade_and_schema_matches_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Alembic upgrades, downgrades, re-upgrades cleanly and matches ORM Base.metadata."""
    db_url = f"sqlite:///{tmp_path / 'migration_verify.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    alembic_cfg = Config("alembic.ini")
    try:
        command.upgrade(alembic_cfg, "head")
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")
    finally:
        get_settings.cache_clear()

    engine = create_sqlite_engine(db_url)
    try:
        inspector = inspect(engine)
        actual_tables = set(inspector.get_table_names()) - {"alembic_version"}
        assert actual_tables == EXPECTED_TABLES

        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn,
                opts={"compare_type": True, "render_as_batch": True},
            )
            diffs = compare_metadata(ctx, Base.metadata)
        assert diffs == []
    finally:
        engine.dispose()
