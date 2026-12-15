"""Integration tests for Phase 8 expiry alerts, low-stock, dashboard, valuation & movements."""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.domain.expiry import get_business_date
from app.main import create_app
from app.models import Batch, Medicine, PharmacySettings, StockLedger, Supplier, User
from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    ExpiryCategory,
    InventoryBucket,
    LedgerTransactionType,
    ReturnCondition,
    ReturnInspectionClassification,
    UserRole,
)
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def phase8_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str], date]]:
    """Isolated migrated DB fixture with 4 roles, PharmacySettings, 4 medicines & 1 supplier."""
    db_file = tmp_path / "phase8_reports.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("phase8-reports-test-secret-minimum-32-bytes"),
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
    )
    engine = create_sqlite_engine(db_url)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    app = create_app(settings=settings, engine=engine)
    biz_date = get_business_date("Asia/Kolkata")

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
        db.add(
            PharmacySettings(
                pharmacy_name="Phase8 Pharmacy",
                timezone="Asia/Kolkata",
                expiry_urgent_days=7,
                expiry_critical_days=30,
                expiry_warning_days=90,
            )
        )
        m_ok = Medicine(
            medicine_code="P8-ADEQ",
            name="Adequate Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            target_stock=Decimal("25.000"),
            is_active=True,
        )
        m_low = Medicine(
            medicine_code="P8-LOW",
            name="Low Stock Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("10.000"),
            target_stock=Decimal("30.000"),
            is_active=True,
        )
        m_oos = Medicine(
            medicine_code="P8-OOS",
            name="Out Of Stock Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            target_stock=Decimal("20.000"),
            is_active=True,
        )
        m_quar = Medicine(
            medicine_code="P8-QUAR",
            name="Only Quarantined/Expired Med",
            unit_of_measurement="strip",
            reorder_level=Decimal("4.000"),
            target_stock=Decimal("15.000"),
            is_active=True,
        )
        sup = Supplier(name="Phase8 Dist", is_active=True)
        db.add_all([m_ok, m_low, m_oos, m_quar, sup])
        db.commit()
        ids["med_ok"] = str(m_ok.id)
        ids["med_low"] = str(m_low.id)
        ids["med_oos"] = str(m_oos.id)
        ids["med_quar"] = str(m_quar.id)
        ids["sup"] = str(sup.id)

    tokens: dict[UserRole, str] = {}
    with TestClient(app) as client:
        for role in (UserRole.ADMIN, UserRole.MANAGER, UserRole.STAFF, UserRole.AUDITOR):
            resp = client.post(
                "/api/v1/auth/login",
                json={"username": role.value.lower(), "password": "RolePassword!2026"},
            )
            assert resp.status_code == 200
            tokens[role] = resp.json()["access_token"]
        yield client, session_factory, settings, tokens, ids, biz_date

    engine.dispose()


def _receive_po(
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
            "purchase_date": "2026-12-01",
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
    )
    assert created.status_code == 201, created.text
    po_id = created.json()["id"]
    rec = client.post(
        f"/api/v1/purchases/{po_id}/receive",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert rec.status_code == 200, rec.text
    return rec.json()


def test_expiry_monitoring_categories_zero_stock_and_exact_business_date(
    phase8_env: tuple[
        TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str], date
    ],
) -> None:
    """Verify CRITICAL, URGENT (exact business_date), WARNING, UPCOMING, SAFE & 0-stock."""
    client, session_factory, _settings, tokens, ids, biz_date = phase8_env
    admin_tok = tokens[UserRole.ADMIN]

    # Urgent on exact business_date (days_remaining=0, NOT expired!)
    _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-TODAY",
        inv="EXP-INV-TODAY",
        sup_id=ids["sup"],
        med_id=ids["med_ok"],
        batch_number="B-TODAY",
        expiry_date=biz_date,
        qty="4.000",
        cost="10.0000",
    )
    # Warning (20 days)
    _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-WARN",
        inv="EXP-INV-WARN",
        sup_id=ids["sup"],
        med_id=ids["med_ok"],
        batch_number="B-WARN",
        expiry_date=biz_date + timedelta(days=20),
        qty="6.000",
        cost="10.0000",
    )
    # Upcoming (60 days)
    _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-UP",
        inv="EXP-INV-UP",
        sup_id=ids["sup"],
        med_id=ids["med_low"],
        batch_number="B-UP",
        expiry_date=biz_date + timedelta(days=60),
        qty="5.000",
        cost="12.0000",
    )
    # Safe (150 days)
    _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-SAFE",
        inv="EXP-INV-SAFE",
        sup_id=ids["sup"],
        med_id=ids["med_ok"],
        batch_number="B-SAFE",
        expiry_date=biz_date + timedelta(days=150),
        qty="10.000",
        cost="10.0000",
    )
    # Batch that will become expired with stock (5 units) + zero-stock expired batch
    pur_exp = _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-CRIT",
        inv="EXP-INV-CRIT",
        sup_id=ids["sup"],
        med_id=ids["med_quar"],
        batch_number="B-EXP-STOCK",
        expiry_date=biz_date + timedelta(days=30),
        qty="5.000",
        cost="8.0000",
    )
    pur_exp_zero = _receive_po(
        client,
        admin_tok,
        ref="EXP-PO-ZERO",
        inv="EXP-INV-ZERO",
        sup_id=ids["sup"],
        med_id=ids["med_quar"],
        batch_number="B-EXP-ZERO",
        expiry_date=biz_date + timedelta(days=30),
        qty="3.000",
        cost="8.0000",
    )
    # Sell out B-EXP-ZERO completely -> 0 physical stock, then expire both in DB
    sale_z = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "sale_reference": "EXP-SALE-ZERO",
            "items": [
                {
                    "medicine_id": ids["med_quar"],
                    "requested_quantity": "3.000",
                    "unit_price": "12.0000",
                    "batch_override": {
                        "batch_id": pur_exp_zero["lines"][0]["batch_id"],
                        "reason": "Sell zero batch",
                    },
                }
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/sales/{sale_z['id']}/post",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 200
    )

    with session_factory() as db:
        for b_id in (
            pur_exp["lines"][0]["batch_id"],
            pur_exp_zero["lines"][0]["batch_id"],
        ):
            b = db.get(Batch, UUID(b_id))
            assert b is not None
            b.expiry_date = biz_date - timedelta(days=2)
        db.commit()

    # STAFF calls GET /reports/expiry -> permitted, zero-stock excluded by default
    rep = client.get(
        "/api/v1/reports/expiry",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert rep.status_code == 200, rep.text
    data = rep.json()
    assert data["counts"] == {
        "expired_with_stock_count": 1,
        "urgent_count": 1,
        "warning_count": 1,
        "upcoming_count": 1,
        "safe_count": 1,
        "zero_stock_expired_count": 1,
    }
    assert len(data["expired_stock"]) == 1
    assert data["expired_stock"][0]["batch_number"] == "B-EXP-STOCK"
    assert data["expired_stock"][0]["days_remaining"] == -2
    assert data["expired_stock"][0]["is_expired"] is True
    assert Decimal(data["expired_stock"][0]["available_sellable_quantity"]) == Decimal("0.000")

    by_batch = {item["batch_number"]: item for item in data["items"]}
    assert "B-EXP-ZERO" not in by_batch
    assert by_batch["B-TODAY"]["expiry_category"] == ExpiryCategory.URGENT
    assert by_batch["B-TODAY"]["days_remaining"] == 0
    assert by_batch["B-TODAY"]["is_expired"] is False
    assert by_batch["B-WARN"]["expiry_category"] == ExpiryCategory.WARNING
    assert by_batch["B-UP"]["expiry_category"] == ExpiryCategory.UPCOMING
    assert by_batch["B-SAFE"]["expiry_category"] == ExpiryCategory.SAFE

    # Filtering by include_zero_stock=true shows depleted expired batch in expired_stock
    rep_zero = client.get(
        "/api/v1/reports/expiry?include_zero_stock=true",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert rep_zero.status_code == 200
    assert len(rep_zero.json()["expired_stock"]) == 2


def test_low_stock_dashboard_valuation_movements_and_rbac_non_mutation(
    phase8_env: tuple[
        TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str], date
    ],
) -> None:
    """Verify low-stock exclusion, dashboard metrics, multi-lot valuation, movements & RBAC."""
    client, session_factory, _settings, tokens, ids, biz_date = phase8_env
    admin_tok = tokens[UserRole.ADMIN]

    # m_ok: Lot 1 = 10 @ 10.00, Lot 2 = 10 @ 14.00 (total 20, reorder_level=5 -> ADEQUATE)
    _receive_po(
        client,
        admin_tok,
        ref="P8-VAL-PO1",
        inv="P8-VAL-INV1",
        sup_id=ids["sup"],
        med_id=ids["med_ok"],
        batch_number="V-OK-1",
        expiry_date=biz_date + timedelta(days=120),
        qty="10.000",
        cost="10.0000",
    )
    pur2 = _receive_po(
        client,
        admin_tok,
        ref="P8-VAL-PO2",
        inv="P8-VAL-INV2",
        sup_id=ids["sup"],
        med_id=ids["med_ok"],
        batch_number="V-OK-1",
        expiry_date=biz_date + timedelta(days=120),
        qty="10.000",
        cost="14.0000",
    )
    ok_batch_id = pur2["lines"][0]["batch_id"]
    ok_pline2_id = pur2["lines"][0]["id"]

    # Sell 12 units (10 @ 10 + 2 @ 14) -> Lot 1 = 0, Lot 2 = 8 (sellable=8, still ADEQUATE > 5)
    sale1 = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "sale_reference": "P8-VAL-SALE1",
            "items": [
                {
                    "medicine_id": ids["med_ok"],
                    "requested_quantity": "12.000",
                    "unit_price": "25.0000",
                }
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/sales/{sale1['id']}/post",
            headers={"Authorization": f"Bearer {admin_tok}"},
        ).status_code
        == 200
    )

    # Customer returns 3 units (2 @ 14 + 1 @ 10 = 38 value in QUARANTINED)
    ret = client.post(
        f"/api/v1/sales/{sale1['id']}/returns",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "return_reference": "P8-VAL-RET1",
            "return_reason": "Partial return for valuation test",
            "lines": [
                {
                    "batch_id": ok_batch_id,
                    "returned_quantity": "3.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    ).json()
    # Inspect: 1 APPROVED_FOR_RESALE (from Lot 2 @ 14 -> Lot 2 = 9), 1 DAMAGED -> BLOCKED (@ 14),
    # leaving 1 in QUARANTINED (@ 10)
    ret_line_id = ret["lines"][0]["id"]
    assert (
        client.post(
            f"/api/v1/returns/{ret['id']}/inspect",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "reason": "1 restock, 1 damaged",
                "lines": [
                    {
                        "sale_return_line_id": ret_line_id,
                        "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                        "quantity": "1.000",
                    },
                    {
                        "sale_return_line_id": ret_line_id,
                        "classification": ReturnInspectionClassification.DAMAGED,
                        "quantity": "1.000",
                    },
                ],
            },
        ).status_code
        == 200
    )

    # Supplier return 2 units from Lot 2 -> Lot 2 = 7 @ 14 = 98.0000
    assert (
        client.post(
            f"/api/v1/purchases/{pur2['id']}/returns",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "return_reference": "P8-VAL-SR1",
                "return_reason": "Supplier return 2 units",
                "lines": [{"purchase_line_id": ok_pline2_id, "returned_quantity": "2.000"}],
            },
        ).status_code
        == 201
    )

    # Positive unlinked surplus adjustment (+4 units on m_low, which had 5 received @ 20) -> 9 total
    # (reorder_level = 10 -> m_low is LOW_STOCK even with 9 <= 10!)
    pur_low = _receive_po(
        client,
        admin_tok,
        ref="P8-VAL-LOWPO",
        inv="P8-VAL-LOWINV",
        sup_id=ids["sup"],
        med_id=ids["med_low"],
        batch_number="V-LOW-1",
        expiry_date=biz_date + timedelta(days=25),
        qty="5.000",
        cost="20.0000",
    )
    low_batch_id = pur_low["lines"][0]["batch_id"]
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "adjustment_reference": "P8-VAL-ADJ1",
                "medicine_id": ids["med_low"],
                "batch_id": low_batch_id,
                "adjustment_type": AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
                "source_classification": AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
                "quantity_change": "4.000",
                "reason": "Unlinked surplus 4 strips",
            },
        ).status_code
        == 201
    )

    # m_quar gets 1 batch expired with 3 units + 0 non-expired sellable -> should be OUT_OF_STOCK!
    pur_q = _receive_po(
        client,
        admin_tok,
        ref="P8-VAL-QPO",
        inv="P8-VAL-QINV",
        sup_id=ids["sup"],
        med_id=ids["med_quar"],
        batch_number="V-EXP-1",
        expiry_date=biz_date + timedelta(days=10),
        qty="3.000",
        cost="5.0000",
    )
    with session_factory() as db:
        bq = db.get(Batch, UUID(pur_q["lines"][0]["batch_id"]))
        assert bq is not None
        bq.expiry_date = biz_date - timedelta(days=1)
        db.commit()

    # Snapshot DB counts before calling any reporting endpoint (verify zero mutation)
    with session_factory() as db:
        ledger_count_before = int(db.scalar(select(func.count(StockLedger.id))) or 0)
        batch_totals_before = [
            (b.id, b.sellable_quantity, b.quarantined_quantity, b.blocked_quantity)
            for b in db.scalars(select(Batch).order_by(Batch.id)).all()
        ]

    # 1. Low-stock report check
    low_rep = client.get(
        "/api/v1/reports/low-stock",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert low_rep.status_code == 200, low_rep.text
    low_data = low_rep.json()
    assert low_data["out_of_stock_count"] == 2  # m_oos (0) & m_quar (3 expired = 0 avail)
    assert low_data["low_stock_count"] == 1  # m_low (9 <= 10)
    assert low_data["adequate_count"] == 1  # m_ok (7 > 5)
    by_code = {item["medicine_code"]: item for item in low_data["items"]}
    assert Decimal(by_code["P8-OOS"]["suggested_reorder_quantity"]) == Decimal("20.000")
    assert Decimal(by_code["P8-QUAR"]["expired_sellable_quantity"]) == Decimal("3.000")
    assert Decimal(by_code["P8-QUAR"]["available_sellable_quantity"]) == Decimal("0.000")
    assert by_code["P8-QUAR"]["stock_status"] == "OUT_OF_STOCK"

    # 2. Dashboard summary check (counts vs unit totals cleanly separated)
    dash = client.get(
        "/api/v1/reports/dashboard",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert dash.status_code == 200
    d = dash.json()
    assert d["total_active_medicines"] == 4
    assert d["total_active_batches"] == 3
    assert Decimal(d["total_sellable_units"]) == Decimal("16.000")  # 7 (m_ok) + 9 (m_low)
    assert Decimal(d["total_quarantined_units"]) == Decimal("1.000")
    assert Decimal(d["total_blocked_units"]) == Decimal("1.000")
    assert Decimal(d["expired_sellable_units"]) == Decimal("3.000")
    assert d["expired_batch_count"] == 1
    assert d["expiring_soon_batch_count"] == 1  # V-LOW-1 (25 days)
    assert d["low_stock_medicine_count"] == 1
    assert d["out_of_stock_medicine_count"] == 2

    # 3. Valuation RBAC: STAFF denied (403); AUDITOR & ADMIN & MANAGER allowed
    assert (
        client.get(
            "/api/v1/reports/inventory-valuation",
            headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        ).status_code
        == 403
    )

    val_resp = client.get(
        "/api/v1/reports/inventory-valuation",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert val_resp.status_code == 200, val_resp.text
    v = val_resp.json()
    assert v["valuation_basis"] == "FIFO_RECEIPT_LOT_COST_OPERATIONAL_ESTIMATE"
    assert "Not an audited" in v["valuation_disclaimer"]
    # Expected valued:
    # - V-OK-1 sellable: 7 * 14 = 98.0000; V-LOW-1 receipt: 5 * 20 = 100.0000 (4 unvalued surplus);
    #   V-EXP-1: 3 * 5 = 15.0000 -> total sellable receipt value = 213.0000 (15 valued + 4 unvalued)
    # - V-OK-1 quarantined: 1 * 10 = 10.0000
    # - V-OK-1 blocked: 1 * 14 = 14.0000
    totals = v["totals"]
    assert Decimal(totals["sellable_valued_quantity"]) == Decimal("15.000")
    assert Decimal(totals["sellable_receipt_value"]) == Decimal("213.0000")
    assert Decimal(totals["unvalued_sellable_quantity"]) == Decimal("4.000")
    assert Decimal(totals["quarantined_valued_quantity"]) == Decimal("1.000")
    assert Decimal(totals["quarantined_provenance_value"]) == Decimal("10.0000")
    assert Decimal(totals["blocked_valued_quantity"]) == Decimal("1.000")
    assert Decimal(totals["blocked_provenance_value"]) == Decimal("14.0000")
    assert Decimal(totals["total_provenance_value"]) == Decimal("237.0000")
    assert Decimal(totals["total_unvalued_quantity"]) == Decimal("4.000")

    # 4. Stock movement report check (filters, pagination, source/destination, ref_doc)
    mov = client.get(
        f"/api/v1/reports/stock-movements?date_from={biz_date.isoformat()}"
        f"&date_to={biz_date.isoformat()}&batch_id={ok_batch_id}&page=1&page_size=5",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert mov.status_code == 200, mov.text
    mov_data = mov.json()
    assert mov_data["total"] >= 5
    assert len(mov_data["items"]) == 5
    # Verify RETURN_RESTOCK filter shows QUARANTINED -> SELLABLE and reference document code
    mov_restock = client.get(
        f"/api/v1/reports/stock-movements?transaction_type={LedgerTransactionType.RETURN_RESTOCK.value}",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert mov_restock.status_code == 200
    restock_items = mov_restock.json()["items"]
    assert len(restock_items) == 2
    assert all(i["source_bucket"] == InventoryBucket.QUARANTINED.value for i in restock_items)
    assert all(i["destination_bucket"] == InventoryBucket.SELLABLE.value for i in restock_items)
    assert all(i["reference_document"] == "P8-VAL-RET1" for i in restock_items)
    # No cost fields anywhere on movement rows
    assert "unit_cost" not in restock_items[0]

    # Confirm zero DB mutation occurred during all reporting calls
    with session_factory() as db:
        ledger_count_after = int(db.scalar(select(func.count(StockLedger.id))) or 0)
        batch_totals_after = [
            (b.id, b.sellable_quantity, b.quarantined_quantity, b.blocked_quantity)
            for b in db.scalars(select(Batch).order_by(Batch.id)).all()
        ]
        assert ledger_count_after == ledger_count_before
        assert batch_totals_after == batch_totals_before
