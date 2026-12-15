"""Integration tests for ORM models, DB constraints, costing, and immutability."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.models import (
    AuditEvent,
    Batch,
    ImmutableRecordError,
    Medicine,
    PharmacySettings,
    Purchase,
    PurchaseLine,
    RefreshToken,
    Sale,
    SaleAllocation,
    SaleLine,
    SaleReturn,
    SaleReturnLine,
    StockLedger,
    Supplier,
    User,
)
from app.models.enums import (
    BatchStatus,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    PurchaseStatus,
    ReturnApprovalStatus,
    ReturnCondition,
    ReturnLineStatus,
    SaleStatus,
    UserRole,
)
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture
def migrated_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """Run Alembic migrations on an isolated SQLite DB and yield an engine."""
    db_file = tmp_path / "domain_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    # Clear cached settings so alembic/env.py reads the isolated test DATABASE_URL
    from app.core.config import get_settings

    get_settings.cache_clear()
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    get_settings.cache_clear()

    engine = create_sqlite_engine(db_url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Session]:
    """Provide a clean SQLAlchemy session bound to the migrated test DB."""
    factory = sessionmaker(bind=migrated_engine, autoflush=False, autocommit=False)
    with factory() as session:
        yield session


def _seed_actor(db: Session, username: str = "manager1") -> User:
    user = User(
        username=username,
        full_name="Manager One",
        password_hash=hash_password("ManagerStrongPass!2026"),
        role=UserRole.MANAGER,
    )
    db.add(user)
    db.flush()
    return user


def _seed_medicine(db: Session, code: str = "MED-001") -> Medicine:
    med = Medicine(
        medicine_code=code,
        name="Amoxicillin 500mg",
        generic_name="Amoxicillin",
        brand="Amoxil",
        manufacturer="PharmaCorp",
        category="Antibiotic",
        dosage_form="Capsule",
        strength="500mg",
        unit_of_measurement="strip",
        barcode="8901234567890",
        reorder_level=Decimal("10.000"),
        target_stock=Decimal("50.000"),
    )
    db.add(med)
    db.flush()
    return med


def _seed_supplier(db: Session, name: str = "Apex Pharma Distributors") -> Supplier:
    supplier = Supplier(
        name=name,
        contact_person="Ravi Kumar",
        phone="+91-9876543210",
        email="orders@apexpharma.example",
        gstin="27AAACB1234C1Z5",
    )
    db.add(supplier)
    db.flush()
    return supplier


def test_core_models_creation_and_decimal_persistence(db: Session) -> None:
    """All core and supporting models persist cleanly with exact Decimal precision."""
    user = _seed_actor(db)
    med = _seed_medicine(db)
    supplier = _seed_supplier(db)
    settings = PharmacySettings(
        pharmacy_name="Central Pharmacy",
        timezone="Asia/Kolkata",
        expiry_warning_days=90,
        expiry_critical_days=30,
        default_gst_rate=Decimal("12.00"),
        updated_by=user.id,
    )
    batch = Batch(
        medicine_id=med.id,
        supplier_id=supplier.id,
        batch_number="AMX-2026-01",
        manufacturing_date=date(2026, 1, 15),
        expiry_date=date(2027, 12, 31),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("25.500"),
        quarantined_quantity=Decimal("2.000"),
        blocked_quantity=Decimal("1.500"),
        purchase_cost_reference=Decimal("42.1250"),
        selling_price=Decimal("60.0000"),
    )
    token = RefreshToken(
        user_id=user.id,
        token_hash="a" * 64,
        expires_at=user.created_at,
    )
    db.add_all([settings, batch, token])
    db.commit()

    fetched = db.get(Batch, batch.id)
    assert fetched is not None
    assert fetched.sellable_quantity == Decimal("25.500")
    assert fetched.purchase_cost_reference == Decimal("42.1250")
    assert fetched.total_physical_quantity == Decimal("29.000")


def test_unique_medicine_code_and_duplicate_batch_prevention(db: Session) -> None:
    """Duplicate medicine_code and duplicate (medicine_id, batch_number) fail at DB."""
    med = _seed_medicine(db, code="MED-UNIQUE")
    db.commit()

    dup_med = Medicine(
        medicine_code="MED-UNIQUE",
        name="Duplicate Med",
        unit_of_measurement="tablet",
        reorder_level=Decimal("0.000"),
    )
    db.add(dup_med)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    b1 = Batch(
        medicine_id=med.id,
        batch_number="BATCH-01",
        expiry_date=date(2027, 5, 1),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("10.000"),
    )
    db.add(b1)
    db.commit()

    b2 = Batch(
        medicine_id=med.id,
        batch_number="BATCH-01",
        expiry_date=date(2027, 8, 1),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("5.000"),
    )
    db.add(b2)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_foreign_key_integrity_and_restrict_delete(db: Session) -> None:
    """Missing FKs fail and referenced medicines cannot be deleted (ON DELETE RESTRICT)."""
    orphan_batch = Batch(
        medicine_id=uuid4(),
        batch_number="ORPHAN",
        expiry_date=date(2027, 5, 1),
        received_date=date(2026, 12, 13),
    )
    db.add(orphan_batch)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    med = _seed_medicine(db, code="MED-RESTRICT")
    batch = Batch(
        medicine_id=med.id,
        batch_number="B-LOCK",
        expiry_date=date(2027, 5, 1),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("5.000"),
    )
    db.add(batch)
    db.commit()

    db.delete(med)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_db_check_constraints_reject_negative_quantities(db: Session) -> None:
    """Database CHECK constraints reject negative quantities in any stock bucket."""
    med = _seed_medicine(db, code="MED-NEG")
    db.commit()

    for field in ("sellable_quantity", "quarantined_quantity", "blocked_quantity"):
        kwargs = {
            "medicine_id": med.id,
            "batch_number": f"B-{field}",
            "expiry_date": date(2027, 5, 1),
            "received_date": date(2026, 12, 13),
            field: Decimal("-1.000"),
        }
        db.add(Batch(**kwargs))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_dynamic_expiry_rule_behaviour(db: Session) -> None:
    """Batch is expired strictly when expiry_date < business_date, independent of status."""
    med = _seed_medicine(db, code="MED-EXP")
    batch = Batch(
        medicine_id=med.id,
        batch_number="B-EXP-DAY",
        expiry_date=date(2026, 12, 13),
        received_date=date(2026, 1, 1),
        sellable_quantity=Decimal("10.000"),
        status=BatchStatus.ACTIVE,
    )
    db.add(batch)
    db.commit()

    # On expiry_date itself: not expired (< business_date is False)
    assert batch.is_expired_on(date(2026, 12, 13)) is False
    assert batch.is_eligible_for_sale(date(2026, 12, 13)) is True

    # Day after expiry_date: expired dynamically even though status is ACTIVE
    assert batch.is_expired_on(date(2026, 12, 14)) is True
    assert batch.is_eligible_for_sale(date(2026, 12, 14)) is False


def test_multiple_purchase_receipts_preserve_distinct_unit_costs(db: Session) -> None:
    """Same medicine + batch across two purchases preserves each historical unit_cost."""
    user = _seed_actor(db)
    med = _seed_medicine(db, code="MED-COST")
    supplier = _seed_supplier(db)
    batch = Batch(
        medicine_id=med.id,
        supplier_id=supplier.id,
        batch_number="SAME-BATCH-01",
        expiry_date=date(2027, 10, 1),
        received_date=date(2026, 12, 1),
        sellable_quantity=Decimal("30.000"),
        purchase_cost_reference=Decimal("55.0000"),
    )
    db.add(batch)
    db.flush()

    p1 = Purchase(
        purchase_reference="PUR-001",
        supplier_id=supplier.id,
        supplier_snapshot={"name": supplier.name, "gstin": supplier.gstin},
        purchase_date=date(2026, 12, 1),
        invoice_reference="INV-1001",
        status=PurchaseStatus.RECEIVED,
        subtotal=Decimal("500.0000"),
        total_amount=Decimal("500.0000"),
        created_by=user.id,
        lines=[
            PurchaseLine(
                medicine_id=med.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                expiry_date=batch.expiry_date,
                ordered_quantity=Decimal("10.000"),
                received_quantity=Decimal("10.000"),
                unit_cost=Decimal("50.0000"),
                line_total=Decimal("500.0000"),
            )
        ],
    )
    p2 = Purchase(
        purchase_reference="PUR-002",
        supplier_id=supplier.id,
        supplier_snapshot={"name": supplier.name, "gstin": supplier.gstin},
        purchase_date=date(2026, 12, 13),
        invoice_reference="INV-1002",
        status=PurchaseStatus.RECEIVED,
        subtotal=Decimal("1100.0000"),
        total_amount=Decimal("1100.0000"),
        created_by=user.id,
        lines=[
            PurchaseLine(
                medicine_id=med.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                expiry_date=batch.expiry_date,
                ordered_quantity=Decimal("20.000"),
                received_quantity=Decimal("20.000"),
                unit_cost=Decimal("55.0000"),
                line_total=Decimal("1100.0000"),
            )
        ],
    )
    db.add_all([p1, p2])
    db.commit()

    db.refresh(batch)
    costs = sorted(line.unit_cost for line in batch.purchase_lines)
    assert costs == [Decimal("50.0000"), Decimal("55.0000")]


def test_sale_line_splits_across_multiple_batches_and_returns_link_cleanly(db: Session) -> None:
    """One SaleLine links to multiple SaleAllocations; SaleReturnLinks track quarantine."""
    user = _seed_actor(db)
    med = _seed_medicine(db, code="MED-SPLIT")
    b1 = Batch(
        medicine_id=med.id,
        batch_number="B-EARLY",
        expiry_date=date(2027, 1, 15),
        received_date=date(2026, 11, 1),
        sellable_quantity=Decimal("3.000"),
    )
    b2 = Batch(
        medicine_id=med.id,
        batch_number="B-LATER",
        expiry_date=date(2027, 6, 15),
        received_date=date(2026, 12, 1),
        sellable_quantity=Decimal("10.000"),
    )
    db.add_all([b1, b2])
    db.flush()

    sale_line = SaleLine(
        medicine_id=med.id,
        requested_quantity=Decimal("5.000"),
        unit_price=Decimal("20.0000"),
        line_total=Decimal("100.0000"),
        allocations=[
            SaleAllocation(batch_id=b1.id, allocated_quantity=Decimal("3.000")),
            SaleAllocation(batch_id=b2.id, allocated_quantity=Decimal("2.000")),
        ],
    )
    sale = Sale(
        sale_reference="SALE-100",
        sale_date=date(2026, 12, 13),
        status=SaleStatus.POSTED,
        subtotal=Decimal("100.0000"),
        grand_total=Decimal("100.0000"),
        created_by=user.id,
        lines=[sale_line],
    )
    db.add(sale)
    db.flush()

    sale_return = SaleReturn(
        return_reference="RET-100",
        original_sale_id=sale.id,
        return_reason="Customer returned surplus strip",
        approval_status=ReturnApprovalStatus.PENDING_INSPECTION,
        return_date=date(2026, 12, 13),
        processed_by=user.id,
        lines=[
            SaleReturnLine(
                original_sale_line_id=sale_line.id,
                batch_id=b2.id,
                returned_quantity=Decimal("2.000"),
                quarantined_quantity=Decimal("2.000"),
                approved_quantity=Decimal("0.000"),
                disposed_quantity=Decimal("0.000"),
                return_condition=ReturnCondition.UNOPENED_INTACT,
                inspection_status=ReturnLineStatus.PENDING_INSPECTION,
            )
        ],
    )
    db.add(sale_return)
    db.commit()

    persisted_sale = db.get(Sale, sale.id)
    assert persisted_sale is not None
    assert len(persisted_sale.lines[0].allocations) == 2
    assert (
        sum(a.allocated_quantity for a in persisted_sale.lines[0].allocations)
        == persisted_sale.lines[0].requested_quantity
    )

    persisted_return = db.get(SaleReturn, sale_return.id)
    assert persisted_return is not None
    assert persisted_return.lines[0].original_sale_line_id == sale_line.id
    assert persisted_return.lines[0].quarantined_quantity == Decimal("2.000")


def test_stock_ledger_and_audit_constraints_and_immutability(db: Session) -> None:
    """Zero-delta ledger rows fail; ORM and DB triggers block UPDATE/DELETE on ledger & audit."""
    user = _seed_actor(db)
    med = _seed_medicine(db, code="MED-LEDGER")
    batch = Batch(
        medicine_id=med.id,
        batch_number="B-LED",
        expiry_date=date(2027, 5, 1),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("10.000"),
    )
    db.add(batch)
    db.flush()

    # 1. Zero quantity_change rejected by DB CHECK constraint
    bad_ledger = StockLedger(
        medicine_id=med.id,
        batch_id=batch.id,
        transaction_type=LedgerTransactionType.ADJUSTMENT,
        inventory_bucket=InventoryBucket.SELLABLE,
        quantity_change=Decimal("0.000"),
        reference_type=LedgerReferenceType.ADJUSTMENT,
        reference_id=uuid4(),
        performed_by=user.id,
    )
    db.add(bad_ledger)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # Re-seed cleanly after rollback
    user = _seed_actor(db, username="manager2")
    med = _seed_medicine(db, code="MED-LEDGER-2")
    batch = Batch(
        medicine_id=med.id,
        batch_number="B-LED-2",
        expiry_date=date(2027, 5, 1),
        received_date=date(2026, 12, 13),
        sellable_quantity=Decimal("10.000"),
    )
    db.add(batch)
    db.flush()

    entry = StockLedger(
        medicine_id=med.id,
        batch_id=batch.id,
        transaction_type=LedgerTransactionType.PURCHASE_RECEIPT,
        inventory_bucket=InventoryBucket.SELLABLE,
        quantity_change=Decimal("10.000"),
        bucket_balance_after=Decimal("10.000"),
        reference_type=LedgerReferenceType.PURCHASE,
        reference_id=uuid4(),
        performed_by=user.id,
        reason="Opening receipt",
    )
    audit = AuditEvent(
        actor_user_id=user.id,
        actor_role=user.role.value,
        action="PURCHASE_POSTED",
        entity_type="batch",
        entity_id=str(batch.id),
        request_id="req_test_ledger",
    )
    db.add_all([entry, audit])
    db.commit()

    # 2. ORM flush guard blocks update and delete
    entry.reason = "Tampered"
    with pytest.raises(ImmutableRecordError):
        db.flush()
    db.rollback()

    db.delete(audit)
    with pytest.raises(ImmutableRecordError):
        db.flush()
    db.rollback()

    # 3. DB-level SQLite triggers also block raw SQL UPDATE/DELETE
    with pytest.raises((IntegrityError, OperationalError)):
        db.execute(
            text("UPDATE stock_ledger SET reason = 'Bypassed' WHERE id = :id"),
            {"id": entry.id.hex},
        )
    db.rollback()

    with pytest.raises((IntegrityError, OperationalError)):
        db.execute(
            text("DELETE FROM audit_events WHERE id = :id"),
            {"id": audit.id.hex},
        )
    db.rollback()


def test_raw_sqlite_engine_helper_enforces_fk_without_alembic(tmp_path: Path) -> None:
    """Plain SQLAlchemy engine built via create_sqlite_engine rejects raw FK bypass."""
    engine = create_engine(f"sqlite:///{tmp_path / 'raw.db'}")
    event.listen(
        engine,
        "connect",
        lambda conn, _: conn.cursor().execute("PRAGMA foreign_keys = ON;"),
    )
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE p (id INTEGER PRIMARY KEY)"))
            conn.execute(text("CREATE TABLE c (id INTEGER PRIMARY KEY, p_id REFERENCES p(id))"))
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(text("INSERT INTO c (id, p_id) VALUES (1, 42)"))
    finally:
        engine.dispose()
