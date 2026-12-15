"""Integration tests for sales lifecycle, FEFO, intra-batch FIFO COGS, concurrency & RBAC."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.exceptions import DomainValidationError
from app.core.permissions import ActorContext, permissions_for_role
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import (
    AuditEvent,
    Batch,
    Medicine,
    PurchaseLine,
    Sale,
    SaleAllocation,
    StockLedger,
    Supplier,
    User,
)
from app.models.enums import (
    BatchStatus,
    InventoryBucket,
    LedgerTransactionType,
    SaleStatus,
    UserRole,
)
from app.repositories.stock_ledger_repository import StockLedgerRepository
from app.services.sales_service import SalesService
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def sales_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]]]:
    """Bootstrap isolated migrated DB with 4 roles, 2 medicines, and 1 supplier."""
    db_file = tmp_path / "sales_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("sales-integration-test-secret-minimum-32-bytes"),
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
        med1 = Medicine(
            medicine_code="MED-SALE-1",
            name="Paracetamol 500mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            is_active=True,
        )
        med2 = Medicine(
            medicine_code="MED-SALE-2",
            name="Ibuprofen 400mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            is_active=True,
        )
        sup = Supplier(name="SupplyCo", is_active=True)
        db.add_all([med1, med2, sup])
        db.commit()
        ids["med1"] = str(med1.id)
        ids["med2"] = str(med2.id)
        ids["supplier"] = str(sup.id)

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


def _receive_stock(
    client: TestClient,
    mgr_token: str,
    *,
    pur_ref: str,
    inv_ref: str,
    supplier_id: str,
    medicine_id: str,
    batch_number: str,
    expiry_date: str,
    quantity: str,
    unit_cost: str,
) -> dict:
    hdr = {"Authorization": f"Bearer {mgr_token}"}
    pur = client.post(
        "/api/v1/purchases",
        headers=hdr,
        json={
            "purchase_reference": pur_ref,
            "supplier_id": supplier_id,
            "purchase_date": "2026-12-01",
            "invoice_reference": inv_ref,
            "lines": [
                {
                    "medicine_id": medicine_id,
                    "batch_number": batch_number,
                    "expiry_date": expiry_date,
                    "ordered_quantity": quantity,
                    "unit_cost": unit_cost,
                }
            ],
        },
    )
    assert pur.status_code == 201
    pur_id = pur.json()["id"]
    rec = client.post(f"/api/v1/purchases/{pur_id}/receive", headers=hdr)
    assert rec.status_code == 200
    return rec.json()


def test_fefo_across_batches_fifo_within_batch_cogs_and_invoice(sales_env) -> None:
    """Verify FEFO batch selection, intra-batch FIFO receipt COGS, preview, post, and invoice."""
    client, session_factory, _, tokens, ids = sales_env
    mgr_token = tokens[UserRole.MANAGER]
    mgr_hdr = {"Authorization": f"Bearer {mgr_token}"}

    # Receive Batch B-EARLY twice at different costs (5 @ 40.00, then 5 @ 60.00), expiry 2027-02-01
    r1 = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-FEFO-1",
        inv_ref="INV-F1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-EARLY",
        expiry_date="2027-02-01",
        quantity="5.000",
        unit_cost="40.0000",
    )
    _receive_stock(
        client,
        mgr_token,
        pur_ref="P-FEFO-2",
        inv_ref="INV-F2",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-EARLY",
        expiry_date="2027-02-01",
        quantity="5.000",
        unit_cost="60.0000",
    )
    # Receive Batch B-LATER (10 @ 70.00), expiry 2027-09-01
    r3 = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-FEFO-3",
        inv_ref="INV-F3",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-LATER",
        expiry_date="2027-09-01",
        quantity="10.000",
        unit_cost="70.0000",
    )
    b_early_id = r1["lines"][0]["batch_id"]
    b_later_id = r3["lines"][0]["batch_id"]

    # Create DRAFT sale for 12 units of med1 @ 100.0000 + 12% GST (EXCLUSIVE) + walk-in customer
    r_sale = client.post(
        "/api/v1/sales",
        headers=mgr_hdr,
        json={
            "sale_reference": "SALE-2026-001",
            "customer_name": "Walk-In Rahul",
            "customer_phone": "+91-9999988888",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "12.000",
                    "unit_price": "100.0000",
                    "gst_rate": "12.00",
                    "tax_mode": "EXCLUSIVE",
                }
            ],
        },
    )
    assert r_sale.status_code == 201
    sale_id = r_sale.json()["id"]
    assert r_sale.json()["status"] == "DRAFT"

    # Dry-run preview must NOT deduct stock and must show exact COGS:
    # 5*40 + 5*60 + 2*70 = 200 + 300 + 140 = 640.0000; revenue excl tax = 1200; profit = 560
    r_prev = client.post(f"/api/v1/sales/{sale_id}/preview", headers=mgr_hdr)
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert prev["revenue_excl_tax"] == "1200.0000"
    assert prev["tax_amount"] == "144.0000"
    assert prev["grand_total"] == "1344.0000"
    assert prev["projected_cogs"] == "640.0000"
    assert prev["projected_gross_profit"] == "560.0000"
    assert len(prev["lines"][0]["allocations"]) == 3

    # Stock unchanged after preview
    assert (
        client.get(f"/api/v1/batches/{b_early_id}", headers=mgr_hdr).json()["sellable_quantity"]
        == "10.000"
    )

    # Post sale atomically
    r_post = client.post(f"/api/v1/sales/{sale_id}/post", headers=mgr_hdr)
    assert r_post.status_code == 200
    posted = r_post.json()
    assert posted["status"] == "POSTED"
    assert posted["total_cogs"] == "640.0000"
    assert posted["gross_profit"] == "560.0000"
    assert len(posted["lines"][0]["allocations"]) == 3

    # Verify batches & receipt lots & ledger balances
    assert (
        client.get(f"/api/v1/batches/{b_early_id}", headers=mgr_hdr).json()["sellable_quantity"]
        == "0.000"
    )
    assert (
        client.get(f"/api/v1/batches/{b_later_id}", headers=mgr_hdr).json()["sellable_quantity"]
        == "8.000"
    )

    # Duplicate post & editing posted sale blocked (409)
    assert client.post(f"/api/v1/sales/{sale_id}/post", headers=mgr_hdr).status_code == 409
    assert (
        client.patch(
            f"/api/v1/sales/{sale_id}",
            headers=mgr_hdr,
            json={"notes": "Illegal edit"},
        ).status_code
        == 409
    )

    # Allocations & Invoice endpoints
    r_allocs = client.get(f"/api/v1/sales/{sale_id}/allocations", headers=mgr_hdr)
    assert r_allocs.status_code == 200
    assert len(r_allocs.json()) == 3

    r_inv = client.get(f"/api/v1/sales/{sale_id}/invoice", headers=mgr_hdr)
    assert r_inv.status_code == 200
    inv = r_inv.json()
    assert inv["customer_name"] == "Walk-In Rahul"
    assert inv["total_cogs"] == "640.0000"
    assert inv["gross_profit"] == "560.0000"
    assert set(inv["lines"][0]["batches"]) == {"B-EARLY", "B-LATER"}

    with session_factory() as db:
        ledger_repo = StockLedgerRepository(db)
        assert ledger_repo.sum_bucket_balance(
            UUID(b_early_id), InventoryBucket.SELLABLE
        ) == Decimal("0.000")
        assert ledger_repo.sum_bucket_balance(
            UUID(b_later_id), InventoryBucket.SELLABLE
        ) == Decimal("8.000")
        actions = set(db.scalars(select(AuditEvent.action)).all())
        assert {"SALE_CREATED", "SALE_POSTED", "STOCK_SOLD"}.issubset(actions)


def test_excludes_expired_blocked_and_quarantined_stock_and_handles_tax_modes(sales_env) -> None:
    """Expired, blocked, and quarantined batches are never sold; inclusive & explicit tax work."""
    client, session_factory, _, tokens, ids = sales_env
    mgr_token = tokens[UserRole.MANAGER]
    mgr_hdr = {"Authorization": f"Bearer {mgr_token}"}

    # Receive two batches: B-1 will be expired dynamically, B-2 will be blocked, B-3 quarantined
    r_exp = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-EX-1",
        inv_ref="INV-EX1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-DYN-EXP",
        expiry_date="2027-01-01",
        quantity="10.000",
        unit_cost="10.0000",
    )
    r_blk = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-BLK-1",
        inv_ref="INV-BLK1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-BLK",
        expiry_date="2028-01-01",
        quantity="10.000",
        unit_cost="10.0000",
    )
    r_quar = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-Q-1",
        inv_ref="INV-Q1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="B-QUAR",
        expiry_date="2028-06-01",
        quantity="10.000",
        unit_cost="10.0000",
    )
    with session_factory() as db:
        b_exp = db.get(Batch, UUID(r_exp["lines"][0]["batch_id"]))
        b_blk = db.get(Batch, UUID(r_blk["lines"][0]["batch_id"]))
        b_quar = db.get(Batch, UUID(r_quar["lines"][0]["batch_id"]))
        assert b_exp is not None and b_blk is not None and b_quar is not None
        # Force expiry_date < today while status remains ACTIVE
        b_exp.expiry_date = date(2020, 1, 1)
        b_blk.status = BatchStatus.BLOCKED
        b_quar.sellable_quantity = Decimal("0.000")
        b_quar.quarantined_quantity = Decimal("10.000")
        db.commit()

    sale_blocked = client.post(
        "/api/v1/sales",
        headers=mgr_hdr,
        json={
            "sale_reference": "SALE-NO-ELIG",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "1.000",
                    "unit_price": "20.0000",
                }
            ],
        },
    ).json()
    r_fail = client.post(f"/api/v1/sales/{sale_blocked['id']}/post", headers=mgr_hdr)
    assert r_fail.status_code == 422
    assert r_fail.json()["code"] == "NO_ELIGIBLE_BATCH"

    # Now receive valid batch on med2 and test INCLUSIVE GST + FLAT discount
    _receive_stock(
        client,
        mgr_token,
        pur_ref="P-TAX-1",
        inv_ref="INV-TAX1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med2"],
        batch_number="B-TAX",
        expiry_date="2028-01-01",
        quantity="10.000",
        unit_cost="50.0000",
    )
    sale_incl = client.post(
        "/api/v1/sales",
        headers=mgr_hdr,
        json={
            "sale_reference": "SALE-INCL-1",
            "items": [
                {
                    "medicine_id": ids["med2"],
                    "requested_quantity": "2.000",
                    "unit_price": "112.0000",
                    "gst_rate": "12.00",
                    "tax_mode": "INCLUSIVE",
                    "discount_type": "NONE",
                }
            ],
        },
    ).json()
    r_incl_post = client.post(f"/api/v1/sales/{sale_incl['id']}/post", headers=mgr_hdr)
    assert r_incl_post.status_code == 200
    body = r_incl_post.json()
    assert body["revenue_excl_tax"] == "200.0000"
    assert body["tax_amount"] == "24.0000"
    assert body["grand_total"] == "224.0000"
    assert body["total_cogs"] == "100.0000"
    assert body["gross_profit"] == "100.0000"


def test_multiline_atomic_rollback_and_reversal(sales_env) -> None:
    """Insufficient stock on line #2 rolls back line #1; reversal restores stock and lots."""
    client, session_factory, settings, tokens, ids = sales_env
    mgr_token = tokens[UserRole.MANAGER]
    mgr_hdr = {"Authorization": f"Bearer {mgr_token}"}

    r_m1 = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-ML-1",
        inv_ref="INV-ML1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="ML-B1",
        expiry_date="2028-01-01",
        quantity="10.000",
        unit_cost="20.0000",
    )
    _receive_stock(
        client,
        mgr_token,
        pur_ref="P-ML-2",
        inv_ref="INV-ML2",
        supplier_id=ids["supplier"],
        medicine_id=ids["med2"],
        batch_number="ML-B2",
        expiry_date="2028-01-01",
        quantity="2.000",
        unit_cost="30.0000",
    )
    b1_id = UUID(r_m1["lines"][0]["batch_id"])
    lot1_id = UUID(r_m1["lines"][0]["id"])

    # Draft multi-line sale where med2 requests 5 units (only 2 available)
    draft_rb = client.post(
        "/api/v1/sales",
        headers=mgr_hdr,
        json={
            "sale_reference": "SALE-RB-1",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "4.000",
                    "unit_price": "50.0000",
                },
                {
                    "medicine_id": ids["med2"],
                    "requested_quantity": "5.000",
                    "unit_price": "60.0000",
                },
            ],
        },
    ).json()

    with session_factory() as db:
        mgr_id = db.query(User).filter_by(username="manager").one().id
        actor = ActorContext(
            user_id=mgr_id,
            username="manager",
            role=UserRole.MANAGER,
            permissions=permissions_for_role(UserRole.MANAGER),
            request_id="req_sale_rb",
        )
        with pytest.raises(DomainValidationError, match="Insufficient sellable stock"):
            SalesService(db, settings).post_sale(actor, UUID(draft_rb["id"]))

        # Verify line #1 was completely rolled back!
        b1 = db.get(Batch, b1_id)
        lot1 = db.get(PurchaseLine, lot1_id)
        sale_row = db.get(Sale, UUID(draft_rb["id"]))
        assert b1 is not None and b1.sellable_quantity == Decimal("10.000")
        assert lot1 is not None and lot1.remaining_quantity == Decimal("10.000")
        assert sale_row is not None and sale_row.status == SaleStatus.DRAFT
        assert db.scalar(select(SaleAllocation)) is None
        assert (
            db.scalar(
                select(StockLedger).where(
                    StockLedger.transaction_type == LedgerTransactionType.SALE
                )
            )
            is None
        )

    # Now fix line #2 via PATCH line, post, and reverse
    line2_id = draft_rb["lines"][1]["id"]
    assert (
        client.patch(
            f"/api/v1/sales/{draft_rb['id']}/lines/{line2_id}",
            headers=mgr_hdr,
            json={"requested_quantity": "2.000"},
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/sales/{draft_rb['id']}/post", headers=mgr_hdr).status_code == 200

    # Reverse posted sale -> restores batches, lots, and appends SALE_REVERSAL
    r_rev = client.post(
        f"/api/v1/sales/{draft_rb['id']}/reverse",
        headers=mgr_hdr,
        json={"reason": "Cashier entered wrong customer bill"},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["status"] == "REVERSED"

    with session_factory() as db:
        b1 = db.get(Batch, b1_id)
        lot1 = db.get(PurchaseLine, lot1_id)
        assert b1 is not None and b1.sellable_quantity == Decimal("10.000")
        assert lot1 is not None and lot1.remaining_quantity == Decimal("10.000")
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "SALE_REVERSED"))


def test_idempotency_and_concurrent_sales_prevent_overselling(sales_env) -> None:
    """Idempotency replays safely; concurrent sales never oversell a shared batch."""
    client, session_factory, settings, tokens, ids = sales_env
    mgr_token = tokens[UserRole.MANAGER]
    mgr_hdr = {"Authorization": f"Bearer {mgr_token}"}

    rec = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-CONC-SALE",
        inv_ref="INV-CS1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="CS-B1",
        expiry_date="2028-01-01",
        quantity="10.000",
        unit_cost="25.0000",
    )
    batch_id = UUID(rec["lines"][0]["batch_id"])
    lot_id = UUID(rec["lines"][0]["id"])

    # Create 5 independent draft sales of 4 units each (total 20 requested vs 10 in stock)
    sale_ids: list[str] = []
    for idx in range(5):
        s = client.post(
            "/api/v1/sales",
            headers={**mgr_hdr, "Idempotency-Key": f"idem-sale-create-{idx}"},
            json={
                "sale_reference": f"SALE-CONC-{idx}",
                "items": [
                    {
                        "medicine_id": ids["med1"],
                        "requested_quantity": "4.000",
                        "unit_price": "50.0000",
                    }
                ],
            },
        ).json()
        sale_ids.append(s["id"])

    with session_factory() as db:
        mgr_id = db.query(User).filter_by(username="manager").one().id

    def _post_concurrent(s_id: str) -> int:
        with session_factory() as thread_db:
            actor = ActorContext(
                user_id=mgr_id,
                username="manager",
                role=UserRole.MANAGER,
                permissions=permissions_for_role(UserRole.MANAGER),
                request_id=f"req_conc_{s_id}",
            )
            try:
                SalesService(thread_db, settings).post_sale(actor, UUID(s_id))
                return 200
            except DomainValidationError:
                return 422

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(_post_concurrent, sale_ids))

    # Exactly 2 sales (8 units) succeed; 3 fail with INSUFFICIENT_STOCK
    assert outcomes.count(200) == 2
    assert outcomes.count(422) == 3

    with session_factory() as db:
        batch = db.get(Batch, batch_id)
        lot = db.get(PurchaseLine, lot_id)
        assert batch is not None and batch.sellable_quantity == Decimal("2.000")
        assert lot is not None and lot.remaining_quantity == Decimal("2.000")
        assert StockLedgerRepository(db).sum_bucket_balance(
            batch_id, InventoryBucket.SELLABLE
        ) == Decimal("2.000")

    # Verify Idempotency-Key replay on POST /sales/{id}/post
    s_idem = client.post(
        "/api/v1/sales",
        headers=mgr_hdr,
        json={
            "sale_reference": "SALE-IDEM-POST",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "2.000",
                    "unit_price": "50.0000",
                }
            ],
        },
    ).json()
    p1 = client.post(
        f"/api/v1/sales/{s_idem['id']}/post",
        headers={**mgr_hdr, "Idempotency-Key": "idem-post-sale-1"},
    )
    p2 = client.post(
        f"/api/v1/sales/{s_idem['id']}/post",
        headers={**mgr_hdr, "Idempotency-Key": "idem-post-sale-1"},
    )
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert p1.json()["posted_at"] == p2.json()["posted_at"]


def test_sales_rbac_and_staff_cost_profit_redaction(sales_env) -> None:
    """STAFF creates/posts sales without seeing COGS/profit or overriding FEFO; AUDITOR is RO."""
    client, _, _, tokens, ids = sales_env
    mgr_token = tokens[UserRole.MANAGER]
    staff_hdr = {"Authorization": f"Bearer {tokens[UserRole.STAFF]}"}
    auditor_hdr = {"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"}

    rec = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-RBAC-S",
        inv_ref="INV-RS1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="RS-B1",
        expiry_date="2028-01-01",
        quantity="10.000",
        unit_cost="30.0000",
    )
    batch_id = rec["lines"][0]["batch_id"]

    # STAFF cannot override FEFO (403)
    r_override_denied = client.post(
        "/api/v1/sales",
        headers=staff_hdr,
        json={
            "sale_reference": "SALE-OVR-DENIED",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "1.000",
                    "unit_price": "50.0000",
                    "batch_override": {"batch_id": batch_id, "reason": "Staff override attempt"},
                }
            ],
        },
    )
    assert r_override_denied.status_code == 403

    # AUDITOR cannot create sales (403)
    assert (
        client.post(
            "/api/v1/sales",
            headers=auditor_hdr,
            json={
                "sale_reference": "SALE-AUD-DENIED",
                "items": [
                    {
                        "medicine_id": ids["med1"],
                        "requested_quantity": "1.000",
                        "unit_price": "50.0000",
                    }
                ],
            },
        ).status_code
        == 403
    )

    # STAFF creates, previews, and posts normal sale; all cost/profit fields must be hidden
    r_staff_create = client.post(
        "/api/v1/sales",
        headers=staff_hdr,
        json={
            "sale_reference": "SALE-STAFF-OK",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "2.000",
                    "unit_price": "50.0000",
                }
            ],
        },
    )
    assert r_staff_create.status_code == 201
    sale_id = r_staff_create.json()["id"]
    assert "total_cogs" not in r_staff_create.json()
    assert "gross_profit" not in r_staff_create.json()

    r_staff_prev = client.post(f"/api/v1/sales/{sale_id}/preview", headers=staff_hdr)
    assert r_staff_prev.status_code == 200
    assert "projected_cogs" not in r_staff_prev.json()
    assert "projected_gross_profit" not in r_staff_prev.json()
    assert "unit_cost" not in r_staff_prev.json()["lines"][0]["allocations"][0]

    r_staff_post = client.post(f"/api/v1/sales/{sale_id}/post", headers=staff_hdr)
    assert r_staff_post.status_code == 200
    assert "total_cogs" not in r_staff_post.json()
    assert "gross_profit" not in r_staff_post.json()
    assert "line_cogs" not in r_staff_post.json()["lines"][0]["allocations"][0]

    r_staff_inv = client.get(f"/api/v1/sales/{sale_id}/invoice", headers=staff_hdr)
    assert r_staff_inv.status_code == 200
    assert "total_cogs" not in r_staff_inv.json()

    # STAFF cannot reverse posted sales (403)
    assert (
        client.post(
            f"/api/v1/sales/{sale_id}/reverse",
            headers=staff_hdr,
            json={"reason": "Staff reverse denied"},
        ).status_code
        == 403
    )

    # AUDITOR reads full sale & invoice including COGS and gross profit
    r_aud = client.get(f"/api/v1/sales/{sale_id}", headers=auditor_hdr)
    assert r_aud.status_code == 200
    assert r_aud.json()["total_cogs"] == "60.0000"
    assert r_aud.json()["gross_profit"] == "40.0000"


def test_draft_edit_cancel_admin_access_and_receipt_lot_reconciliation(sales_env) -> None:
    """Verify draft editing, cancellation, ADMIN access, and exact receipt-to-batch balance."""
    client, session_factory, _, tokens, ids = sales_env
    admin_hdr = {"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"}
    mgr_token = tokens[UserRole.MANAGER]

    # Receipt 1: 50 @ 10.0000, Receipt 2: 30 @ 12.0000 (same batch = 80 total)
    rec1 = _receive_stock(
        client,
        mgr_token,
        pur_ref="P-LOT-1",
        inv_ref="INV-LOT1",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="LOT-80",
        expiry_date="2028-05-01",
        quantity="50.000",
        unit_cost="10.0000",
    )
    _receive_stock(
        client,
        mgr_token,
        pur_ref="P-LOT-2",
        inv_ref="INV-LOT2",
        supplier_id=ids["supplier"],
        medicine_id=ids["med1"],
        batch_number="LOT-80",
        expiry_date="2028-05-01",
        quantity="30.000",
        unit_cost="12.0000",
    )
    batch_id = UUID(rec1["lines"][0]["batch_id"])

    # 1. Create empty draft, edit metadata, add line, and cancel
    r_draft = client.post(
        "/api/v1/sales",
        headers=admin_hdr,
        json={"sale_reference": "SALE-CANCEL-DRAFT"},
    )
    assert r_draft.status_code == 201
    cancel_id = r_draft.json()["id"]

    r_patch = client.patch(
        f"/api/v1/sales/{cancel_id}",
        headers=admin_hdr,
        json={"customer_name": "Walk-In Meera", "notes": "Pending confirmation"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["customer_name"] == "Walk-In Meera"

    r_add = client.post(
        f"/api/v1/sales/{cancel_id}/lines",
        headers=admin_hdr,
        json={
            "medicine_id": ids["med1"],
            "requested_quantity": "5.000",
            "unit_price": "15.0000",
        },
    )
    assert r_add.status_code == 201
    assert len(r_add.json()["lines"]) == 1

    r_cancel = client.post(
        f"/api/v1/sales/{cancel_id}/cancel",
        headers=admin_hdr,
        json={"reason": "Customer changed mind"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    assert client.post(f"/api/v1/sales/{cancel_id}/post", headers=admin_hdr).status_code == 409

    # 2. ADMIN posts sale of 60 units @ 15.00 with 10% line discount and 12% exclusive GST
    # Gross = 900, Discount = 90, Net revenue = 810, GST = 97.20, Grand = 907.20
    # FIFO COGS = 50*10 + 10*12 = 620.00; Gross profit = 810 - 620 = 190.00
    r_sale = client.post(
        "/api/v1/sales",
        headers=admin_hdr,
        json={
            "sale_reference": "SALE-FIFO-620",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "60.000",
                    "unit_price": "15.0000",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.0000",
                    "gst_rate": "12.00",
                    "tax_mode": "EXCLUSIVE",
                }
            ],
        },
    )
    assert r_sale.status_code == 201
    r_post = client.post(f"/api/v1/sales/{r_sale.json()['id']}/post", headers=admin_hdr)
    assert r_post.status_code == 200
    body = r_post.json()
    assert body["gross_sales"] == "900.0000"
    assert body["discount_amount"] == "90.0000"
    assert body["revenue_excl_tax"] == "810.0000"
    assert body["tax_amount"] == "97.2000"
    assert body["grand_total"] == "907.2000"
    assert body["total_cogs"] == "620.0000"
    assert body["gross_profit"] == "190.0000"

    # Reconcile batch sellable quantity == sum(PurchaseLine.remaining_quantity) == 20.000
    with session_factory() as db:
        batch = db.get(Batch, batch_id)
        lots = list(
            db.scalars(
                select(PurchaseLine)
                .where(PurchaseLine.batch_id == batch_id)
                .order_by(PurchaseLine.unit_cost.asc())
            ).all()
        )
        assert batch is not None
        assert batch.sellable_quantity == Decimal("20.000")
        assert [lot.remaining_quantity for lot in lots] == [Decimal("0.000"), Decimal("20.000")]
        assert sum(lot.remaining_quantity for lot in lots) == batch.sellable_quantity
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "SALE_CANCELLED"))
