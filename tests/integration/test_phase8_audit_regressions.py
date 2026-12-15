"""Phase 8.1 reporting integrity audit regression tests."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import (
    Batch,
    Medicine,
    PharmacySettings,
    StockLedger,
    Supplier,
    User,
)
from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    ExpiryCategory,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    ReturnCondition,
    ReturnInspectionClassification,
    UserRole,
)
from app.schemas.settings import PharmacySettingsRead
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def audit81_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]]]:
    """Isolated migrated DB configured with America/New_York timezone for DST checks."""
    db_file = tmp_path / "phase81_audit.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("phase81-audit-test-secret-minimum-32-bytes-ok"),
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
    )
    engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app(settings=settings, engine=engine)

    ids: dict[str, str] = {}
    with session_factory() as db:
        for role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
            db.add(
                User(
                    username=role.value.lower(),
                    full_name=f"{role.value} User",
                    password_hash=hash_password("RolePassword!2026"),
                    role=role,
                    is_active=True,
                )
            )
        cfg = PharmacySettings(
            pharmacy_name="NY Pharmacy",
            timezone="America/New_York",
            expiry_urgent_days=7,
            expiry_critical_days=30,
            expiry_warning_days=90,
        )
        med = Medicine(
            medicine_code="P81-MED",
            name="Audit Report Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            is_active=True,
        )
        sup = Supplier(name="NY Dist", is_active=True)
        db.add_all([cfg, med, sup])
        db.commit()
        ids["med"] = str(med.id)
        ids["sup"] = str(sup.id)
        ids["cfg"] = str(cfg.id)

    tokens: dict[UserRole, str] = {}
    with TestClient(app) as client:
        for role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
            resp = client.post(
                "/api/v1/auth/login",
                json={"username": role.value.lower(), "password": "RolePassword!2026"},
            )
            assert resp.status_code == 200
            tokens[role] = resp.json()["access_token"]
        yield client, session_factory, settings, tokens, ids

    engine.dispose()


def _receive(
    client: TestClient,
    token: str,
    *,
    ref: str,
    inv: str,
    sup_id: str,
    med_id: str,
    batch_number: str,
    expiry_date: date,
    qty: str,
    cost: str,
) -> dict:
    created = client.post(
        "/api/v1/purchases",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "purchase_reference": ref,
            "supplier_id": sup_id,
            "invoice_reference": inv,
            "purchase_date": "2026-10-01",
            "lines": [
                {
                    "medicine_id": med_id,
                    "batch_number": batch_number,
                    "expiry_date": expiry_date.isoformat(),
                    "ordered_quantity": qty,
                    "received_quantity": qty,
                    "unit_cost": cost,
                }
            ],
        },
    ).json()
    rec = client.post(
        f"/api/v1/purchases/{created['id']}/receive",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert rec.status_code == 200, rec.text
    return rec.json()


def test_expiry_exact_boundaries_and_settings_semantic_fields(
    audit81_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Verify exact 0/7/8/30/31/90/91 expiry boundaries and unambiguous PharmacySettingsRead."""
    client, session_factory, _settings, tokens, ids = audit81_env
    with session_factory() as db:
        cfg = db.get(PharmacySettings, UUID(ids["cfg"]))
        assert cfg is not None
        cfg_read = PharmacySettingsRead.model_validate(cfg)
        assert cfg_read.urgent_days == 7
        assert cfg_read.warning_days == 30
        assert cfg_read.upcoming_days == 90

    # Create 8 batches hitting exact boundaries: -1, 0, 7, 8, 30, 31, 90, 91 relative to biz_date
    admin_tok = tokens[UserRole.ADMIN]
    dash_biz = date.fromisoformat(
        client.get(
            "/api/v1/reports/dashboard",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).json()["business_date"]
    )
    boundaries = [
        ("BND-M1", -1, ExpiryCategory.CRITICAL),
        ("BND-0", 0, ExpiryCategory.URGENT),
        ("BND-7", 7, ExpiryCategory.URGENT),
        ("BND-8", 8, ExpiryCategory.WARNING),
        ("BND-30", 30, ExpiryCategory.WARNING),
        ("BND-31", 31, ExpiryCategory.UPCOMING),
        ("BND-90", 90, ExpiryCategory.UPCOMING),
        ("BND-91", 91, ExpiryCategory.SAFE),
    ]
    exp_batch_id: str | None = None
    for idx, (bnum, delta, _cat) in enumerate(boundaries):
        po_exp = dash_biz + timedelta(days=delta if delta >= 0 else 10)
        pur = _receive(
            client,
            admin_tok,
            ref=f"P81-BND-PO-{idx}",
            inv=f"P81-BND-INV-{idx}",
            sup_id=ids["sup"],
            med_id=ids["med"],
            batch_number=bnum,
            expiry_date=po_exp,
            qty="2.000",
            cost="10.0000",
        )
        if delta < 0:
            exp_batch_id = pur["lines"][0]["batch_id"]

    with session_factory() as db:
        assert exp_batch_id is not None
        b = db.get(Batch, UUID(exp_batch_id))
        assert b is not None
        b.expiry_date = dash_biz - timedelta(days=1)
        db.commit()

    rep = client.get(
        "/api/v1/reports/expiry",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()
    assert rep["counts"] == {
        "expired_with_stock_count": 1,
        "urgent_count": 2,
        "warning_count": 2,
        "upcoming_count": 2,
        "safe_count": 1,
        "zero_stock_expired_count": 0,
    }
    cats = {item["batch_number"]: item["expiry_category"] for item in rep["items"]}
    for bnum, _delta, expected_cat in boundaries:
        if expected_cat != ExpiryCategory.CRITICAL:
            assert cats[bnum] == expected_cat.value
    assert rep["expired_stock"][0]["batch_number"] == "BND-M1"
    assert rep["expired_stock"][0]["expiry_category"] == ExpiryCategory.CRITICAL.value


def test_valuation_across_all_lifecycle_events_including_disposal_and_block_writeoff(
    audit81_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Valuation reconciles across purchase, sale, return/inspect/dispose, supplier return & adj."""
    client, _sf, _settings, tokens, ids = audit81_env
    tok = tokens[UserRole.ADMIN]

    # Lot 1: 10 @ 10.00 = 100.00; Lot 2: 10 @ 15.00 = 150.00 (total purchased = 250.00)
    _receive(
        client,
        tok,
        ref="V81-PO1",
        inv="V81-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="V81-B1",
        expiry_date=date(2028, 12, 31),
        qty="10.000",
        cost="10.0000",
    )
    pur2 = _receive(
        client,
        tok,
        ref="V81-PO2",
        inv="V81-INV2",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="V81-B1",
        expiry_date=date(2028, 12, 31),
        qty="10.000",
        cost="15.0000",
    )
    batch_id = pur2["lines"][0]["batch_id"]
    pline2_id = pur2["lines"][0]["id"]

    # Sell 14 units -> 10 @ 10 + 4 @ 15 = 160 COGS consumed; remaining Lot 2 = 6 @ 15 = 90.00
    sale = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "sale_reference": "V81-SALE1",
            "items": [
                {"medicine_id": ids["med"], "requested_quantity": "14.000", "unit_price": "25.0000"}
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/sales/{sale['id']}/post",
            headers={"Authorization": f"Bearer {tok}"},
        ).status_code
        == 200
    )

    # Customer returns 5 units -> 4 @ 15 + 1 @ 10 = 70.00 in QUARANTINED
    ret = client.post(
        "/api/v1/sales/{}/returns".format(sale["id"]),
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "return_reference": "V81-RET1",
            "return_reason": "Partial return across both lots",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "5.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    ).json()
    rl_id = ret["lines"][0]["id"]

    # Inspect:
    # - 1 APPROVED_FOR_RESALE (consumes first ret_alloc @ 15 -> Lot 2 becomes 7 @ 15 = 105.00)
    # - 1 DAMAGED (consumes ret_alloc @ 15 -> BLOCKED = 1 @ 15 = 15.00)
    # - 1 DISPOSED (consumes ret_alloc @ 15 -> removed, 0 value)
    # Remaining in QUARANTINED: 1 @ 15 + 1 @ 10 = 25.00!
    assert (
        client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "reason": "1 resale, 1 damaged, 1 disposed",
                "lines": [
                    {
                        "sale_return_line_id": rl_id,
                        "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                        "quantity": "1.000",
                    },
                    {
                        "sale_return_line_id": rl_id,
                        "classification": ReturnInspectionClassification.DAMAGED,
                        "quantity": "1.000",
                    },
                    {
                        "sale_return_line_id": rl_id,
                        "classification": ReturnInspectionClassification.DISPOSED,
                        "quantity": "1.000",
                    },
                ],
            },
        ).status_code
        == 200
    )

    # Supplier returns 2 from Lot 2 -> Lot 2 = 5 @ 15 = 75.00
    assert (
        client.post(
            f"/api/v1/purchases/{pur2['id']}/returns",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "return_reference": "V81-SR1",
                "return_reason": "Return 2 to supplier",
                "lines": [{"purchase_line_id": pline2_id, "returned_quantity": "2.000"}],
            },
        ).status_code
        == 201
    )

    # Negative SELLABLE adjustment (-1 from Lot 2 -> Lot 2 = 4 @ 15 = 60.00)
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "adjustment_reference": "V81-ADJ-NEG",
                "medicine_id": ids["med"],
                "batch_id": batch_id,
                "adjustment_type": AdjustmentType.MISSING,
                "quantity_change": "-1.000",
                "reason": "1 missing from sellable",
            },
        ).status_code
        == 201
    )

    # Write off the 1 unit in BLOCKED -> BLOCKED becomes 0 -> MUST report 0 qty and 0.0000 value!
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "adjustment_reference": "V81-ADJ-BLK0",
                "medicine_id": ids["med"],
                "batch_id": batch_id,
                "adjustment_type": AdjustmentType.DAMAGED,
                "inventory_bucket": InventoryBucket.BLOCKED,
                "quantity_change": "-1.000",
                "reason": "Write off blocked damaged strip",
            },
        ).status_code
        == 201
    )

    # Positive adjustment (+6 on SELLABLE restores all 6 headroom on Lot 2: 4 -> 10 @ 15 = 150.00)
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "adjustment_reference": "V81-ADJ-POS",
                "medicine_id": ids["med"],
                "batch_id": batch_id,
                "adjustment_type": AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
                "source_classification": AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
                "quantity_change": "6.000",
                "reason": "Restores 6 units of Lot 2 receipt headroom",
            },
        ).status_code
        == 201
    )

    val = client.get(
        "/api/v1/reports/inventory-valuation",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert val.status_code == 200, val.text
    totals = val.json()["totals"]
    assert Decimal(totals["sellable_valued_quantity"]) == Decimal("10.000")
    assert Decimal(totals["sellable_receipt_value"]) == Decimal("150.0000")
    assert Decimal(totals["unvalued_sellable_quantity"]) == Decimal("0.000")
    assert Decimal(totals["quarantined_valued_quantity"]) == Decimal("2.000")
    assert Decimal(totals["quarantined_provenance_value"]) == Decimal("25.0000")
    # Blocked write-off reduced blocked to 0 -> value MUST be 0.0000 (not leaked 15.0000!)
    assert Decimal(totals["blocked_valued_quantity"]) == Decimal("0.000")
    assert Decimal(totals["blocked_provenance_value"]) == Decimal("0.0000")
    assert Decimal(totals["total_provenance_value"]) == Decimal("175.0000")


def test_stock_movements_dst_midnight_boundaries_and_equal_timestamp_ordering(
    audit81_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Verify America/New_York DST boundaries, inclusive date filters & deterministic tie sort."""
    client, session_factory, _settings, tokens, ids = audit81_env
    tok = tokens[UserRole.ADMIN]

    pur1 = _receive(
        client,
        tok,
        ref="DST-PO1",
        inv="DST-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="DST-B1",
        expiry_date=date(2028, 12, 31),
        qty="5.000",
        cost="10.0000",
    )
    pur2 = _receive(
        client,
        tok,
        ref="DST-PO2",
        inv="DST-INV2",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="DST-B2",
        expiry_date=date(2028, 12, 31),
        qty="5.000",
        cost="10.0000",
    )
    b1_id = UUID(pur1["lines"][0]["batch_id"])
    b2_id = UUID(pur2["lines"][0]["batch_id"])
    med_id = UUID(ids["med"])

    # Invalid date range date_from > date_to -> 422
    bad_range = client.get(
        "/api/v1/reports/stock-movements?date_from=2026-11-05&date_to=2026-11-01",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert bad_range.status_code == 422

    # Insert synthetic ledger movements around 2026-11-01 America/New_York DST fall-back day
    # (00:00 EDT = 04:00Z; 23:59:59 EST = 2026-11-02 04:59:59Z -> 25 hours!)
    t_before = datetime(2026, 11, 1, 3, 59, 59, tzinfo=UTC)  # 2026-10-31 23:59:59 EDT
    t_start = datetime(2026, 11, 1, 4, 0, 0, tzinfo=UTC)  # 2026-11-01 00:00:00 EDT
    t_end = datetime(2026, 11, 2, 4, 59, 59, tzinfo=UTC)  # 2026-11-01 23:59:59 EST
    t_after = datetime(2026, 11, 2, 5, 0, 0, tzinfo=UTC)  # 2026-11-02 00:00:00 EST

    # Insert two entries at exact equal timestamp t_start across b1 & b2 for deterministic sort
    id_low = UUID("00000000-0000-0000-0000-000000000001")
    id_high = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")

    with session_factory() as db:
        db.add_all(
            [
                StockLedger(
                    id=uuid4(),
                    medicine_id=med_id,
                    batch_id=b1_id,
                    transaction_type=LedgerTransactionType.ADJUSTMENT,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("1.000"),
                    reference_type=LedgerReferenceType.BATCH_ACTION,
                    reference_id=b1_id,
                    reason="Before DST day",
                    created_at=t_before,
                ),
                StockLedger(
                    id=id_low,
                    medicine_id=med_id,
                    batch_id=b1_id,
                    transaction_type=LedgerTransactionType.ADJUSTMENT,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("1.000"),
                    reference_type=LedgerReferenceType.BATCH_ACTION,
                    reference_id=b1_id,
                    reason="Equal ts low id",
                    created_at=t_start,
                ),
                StockLedger(
                    id=id_high,
                    medicine_id=med_id,
                    batch_id=b2_id,
                    transaction_type=LedgerTransactionType.ADJUSTMENT,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("1.000"),
                    reference_type=LedgerReferenceType.BATCH_ACTION,
                    reference_id=b2_id,
                    reason="Equal ts high id",
                    created_at=t_start,
                ),
                StockLedger(
                    id=uuid4(),
                    medicine_id=med_id,
                    batch_id=b1_id,
                    transaction_type=LedgerTransactionType.ADJUSTMENT,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("1.000"),
                    reference_type=LedgerReferenceType.BATCH_ACTION,
                    reference_id=b1_id,
                    reason="End of 25h DST day",
                    created_at=t_end,
                ),
                StockLedger(
                    id=uuid4(),
                    medicine_id=med_id,
                    batch_id=b1_id,
                    transaction_type=LedgerTransactionType.ADJUSTMENT,
                    inventory_bucket=InventoryBucket.SELLABLE,
                    quantity_change=Decimal("1.000"),
                    reference_type=LedgerReferenceType.BATCH_ACTION,
                    reference_id=b1_id,
                    reason="Next day midnight EST",
                    created_at=t_after,
                ),
            ]
        )
        db.commit()

    dst_day = client.get(
        "/api/v1/reports/stock-movements?date_from=2026-11-01&date_to=2026-11-01&sort_dir=asc",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert dst_day.status_code == 200, dst_day.text
    items = dst_day.json()["items"]
    reasons = [item["reason"] for item in items]
    # Includes t_start (both equal ts entries ordered deterministically by id asc) and t_end;
    # excludes t_before and t_after
    assert reasons == ["Equal ts low id", "Equal ts high id", "End of 25h DST day"]
