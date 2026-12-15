"""Unit tests for Phase 7 schemas, validation rules, and SQLite ledger immutability."""

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.db.session import create_sqlite_engine
from app.models import Batch, Medicine, StockLedger, User
from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    ReturnCondition,
    UserRole,
)
from app.schemas.sale_return import SaleReturnCreate
from app.schemas.stock_adjustment import StockAdjustmentCreate
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker


def test_stock_adjustment_create_validation_rules() -> None:
    """Enforce source classification on positive adjustments and bucket transfer invariants."""
    med_id = uuid4()
    batch_id = uuid4()

    # Zero delta rejected
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            adjustment_reference="ADJ-ZERO",
            medicine_id=med_id,
            batch_id=batch_id,
            adjustment_type=AdjustmentType.APPROVED_CORRECTION,
            quantity_change=Decimal("0.000"),
            reason="Invalid zero adjustment",
        )

    # Positive adjustment without source_classification rejected
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            adjustment_reference="ADJ-POS-NOSRC",
            medicine_id=med_id,
            batch_id=batch_id,
            adjustment_type=AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
            quantity_change=Decimal("5.000"),
            reason="Missing classification",
        )

    # Positive adjustment with DAMAGED / EXPIRED / MISSING type rejected
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            adjustment_reference="ADJ-POS-DMG",
            medicine_id=med_id,
            batch_id=batch_id,
            adjustment_type=AdjustmentType.DAMAGED,
            source_classification=AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
            quantity_change=Decimal("2.000"),
            reason="Cannot add damaged as positive sellable",
        )

    # Positive adjustment with loss-only classification rejected
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            adjustment_reference="ADJ-POS-LOSSSRC",
            medicine_id=med_id,
            batch_id=batch_id,
            adjustment_type=AdjustmentType.APPROVED_CORRECTION,
            source_classification=AdjustmentSourceClassification.SHRINKAGE_LOSS,
            quantity_change=Decimal("2.000"),
            reason="Invalid loss source for positive",
        )

    # Bucket transfer must be negative on source bucket
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            adjustment_reference="ADJ-XFER-POS",
            medicine_id=med_id,
            batch_id=batch_id,
            adjustment_type=AdjustmentType.DAMAGED,
            inventory_bucket=InventoryBucket.SELLABLE,
            target_bucket=InventoryBucket.BLOCKED,
            quantity_change=Decimal("3.000"),
            reason="Transfer must deduct from source",
        )

    # Valid positive adjustment passes
    valid_pos = StockAdjustmentCreate(
        adjustment_reference="ADJ-POS-OK",
        medicine_id=med_id,
        batch_id=batch_id,
        adjustment_type=AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
        source_classification=AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
        quantity_change=Decimal("4.000"),
        reason="Found extra sealed packs during audit",
    )
    assert valid_pos.quantity_change == Decimal("4.000")


def test_sale_return_supports_all_phase7_conditions() -> None:
    """SaleReturnCreate accepts SEALED_GOOD, OPENED, DAMAGED, and UNKNOWN conditions."""
    for cond in (
        ReturnCondition.SEALED_GOOD,
        ReturnCondition.OPENED,
        ReturnCondition.DAMAGED,
        ReturnCondition.UNKNOWN,
    ):
        payload = SaleReturnCreate(
            return_reference=f"RET-{cond.value}",
            return_reason=f"Customer return with condition {cond.value}",
            lines=[
                {
                    "batch_id": uuid4(),
                    "returned_quantity": "2.000",
                    "return_condition": cond,
                }
            ],
        )
        assert payload.lines[0].return_condition == cond


def test_stock_ledger_sqlite_triggers_remain_active_after_phase7_migration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SQLite BEFORE UPDATE/DELETE triggers prevent mutating stock_ledger after migration."""
    from datetime import date

    db_url = f"sqlite:///{tmp_path / 'trigger_check.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        with session_factory() as db:
            user = User(
                username="trigger_admin",
                full_name="Trigger Admin",
                password_hash="hash",
                role=UserRole.ADMIN,
                is_active=True,
            )
            med = Medicine(
                medicine_code="TRG-1",
                name="Trigger Med",
                unit_of_measurement="strip",
                reorder_level=Decimal("1.000"),
                is_active=True,
            )
            db.add_all([user, med])
            db.flush()
            batch = Batch(
                medicine_id=med.id,
                batch_number="TRG-B1",
                expiry_date=date(2028, 12, 31),
                received_date=date(2026, 12, 1),
                sellable_quantity=Decimal("5.000"),
                quarantined_quantity=Decimal("0.000"),
                blocked_quantity=Decimal("0.000"),
            )
            db.add(batch)
            db.flush()
            ledger = StockLedger(
                medicine_id=med.id,
                batch_id=batch.id,
                transaction_type=LedgerTransactionType.PURCHASE_RECEIPT,
                inventory_bucket=InventoryBucket.SELLABLE,
                quantity_change=Decimal("5.000"),
                bucket_balance_after=Decimal("5.000"),
                reference_type=LedgerReferenceType.PURCHASE,
                reference_id=uuid4(),
                performed_by=user.id,
                reason="Initial test seed",
            )
            db.add(ledger)
            db.commit()
            ledger_id = str(ledger.id).replace("-", "")

        with session_factory() as db:
            with pytest.raises(IntegrityError, match="immutable"):
                db.execute(
                    text("UPDATE stock_ledger SET quantity_change = 99 WHERE id = :lid"),
                    {"lid": ledger_id},
                )
            db.rollback()
            with pytest.raises(IntegrityError, match="immutable"):
                db.execute(
                    text("DELETE FROM stock_ledger WHERE id = :lid"),
                    {"lid": ledger_id},
                )
            db.rollback()
    finally:
        engine.dispose()
