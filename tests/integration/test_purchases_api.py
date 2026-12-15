"""Integration tests for purchase lifecycle, stock intake, rollback, idempotency & concurrency."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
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
    Purchase,
    PurchaseLine,
    StockLedger,
    Supplier,
    User,
)
from app.models.enums import InventoryBucket, LedgerTransactionType, PurchaseStatus, UserRole
from app.repositories.stock_ledger_repository import StockLedgerRepository
from app.services.purchase_service import PurchaseService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def pur_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[
    tuple[
        TestClient,
        sessionmaker,
        Settings,
        FastAPI,
        dict[UserRole, str],
        dict[str, str],
    ]
]:
    """Bootstrap isolated DB with 4 roles, 2 medicines (discrete + ml), and 1 supplier."""
    db_file = tmp_path / "pur_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("pur-integration-test-secret-minimum-32-bytes"),
        cors_allowed_origins=["http://localhost:3000"],
        log_level="WARNING",
    )
    engine: Engine = create_sqlite_engine(db_url)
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
        med_strip = Medicine(
            medicine_code="MED-STRIP",
            name="Azithromycin 500mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("10.000"),
            is_active=True,
        )
        med_syrup = Medicine(
            medicine_code="MED-ML",
            name="Cough Syrup",
            unit_of_measurement="ml",
            reorder_level=Decimal("100.000"),
            is_active=True,
        )
        med_inactive = Medicine(
            medicine_code="MED-INACTIVE",
            name="Retired Drug",
            unit_of_measurement="strip",
            reorder_level=Decimal("5.000"),
            is_active=False,
        )
        sup = Supplier(
            name="MedLine Distributors",
            contact_person="Arun",
            gstin="27AAACB1234C1Z5",
            is_active=True,
        )
        db.add_all([med_strip, med_syrup, med_inactive, sup])
        db.commit()
        ids["med_strip"] = str(med_strip.id)
        ids["med_syrup"] = str(med_syrup.id)
        ids["med_inactive"] = str(med_inactive.id)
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
        yield client, session_factory, settings, app, tokens, ids

    engine.dispose()


def test_full_purchase_draft_edit_receive_ledger_and_batch_endpoints(
    pur_env,
) -> None:
    """Create draft, add/update lines, receive stock, verify ledger, batches, and audits."""
    client, session_factory, _, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    # 1. Create empty DRAFT purchase
    r_create = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-2026-001",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-001",
            "notes": "Initial order",
        },
    )
    assert r_create.status_code == 201
    pur_id = r_create.json()["id"]
    assert r_create.json()["status"] == "DRAFT"

    # Draft does NOT create batches or stock yet
    assert client.get("/api/v1/batches", headers=mgr_hdr).json()["total"] == 0

    # 2. Update draft metadata + add line + update line + apply header discount
    r_patch = client.patch(
        f"/api/v1/purchases/{pur_id}",
        headers=mgr_hdr,
        json={"notes": "Updated draft note"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["notes"] == "Updated draft note"

    r_add_line = client.post(
        f"/api/v1/purchases/{pur_id}/lines",
        headers=mgr_hdr,
        json={
            "medicine_id": ids["med_strip"],
            "batch_number": "AZM-01",
            "manufacturing_date": "2026-06-01",
            "expiry_date": "2027-12-31",
            "ordered_quantity": "10.000",
            "unit_cost": "50.0000",
            "gst_rate": "12.00",
        },
    )
    assert r_add_line.status_code == 201
    line_id = r_add_line.json()["lines"][0]["id"]
    assert r_add_line.json()["lines"][0]["batch_id"] is None

    r_patch_disc = client.patch(
        f"/api/v1/purchases/{pur_id}",
        headers=mgr_hdr,
        json={"discount_type": "FLAT", "discount_value": "5.0000"},
    )
    assert r_patch_disc.status_code == 200

    r_edit_line = client.patch(
        f"/api/v1/purchases/{pur_id}/lines/{line_id}",
        headers=mgr_hdr,
        json={"received_quantity": "12.000"},
    )
    assert r_edit_line.status_code == 200
    assert r_edit_line.json()["lines"][0]["received_quantity"] == "12.000"

    # 3. Receive purchase atomically
    r_recv = client.post(f"/api/v1/purchases/{pur_id}/receive", headers=mgr_hdr)
    assert r_recv.status_code == 200
    recv_body = r_recv.json()
    assert recv_body["status"] == "RECEIVED"
    assert recv_body["received_at"] is not None
    batch_id = recv_body["lines"][0]["batch_id"]
    assert batch_id is not None

    # 4. Duplicate receive prevented (409) and editing RECEIVED purchase blocked (409)
    assert client.post(f"/api/v1/purchases/{pur_id}/receive", headers=mgr_hdr).status_code == 409
    assert (
        client.patch(
            f"/api/v1/purchases/{pur_id}",
            headers=mgr_hdr,
            json={"notes": "Cannot edit after receive"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/purchases/{pur_id}/cancel",
            headers=mgr_hdr,
            json={"reason": "Too late"},
        ).status_code
        == 409
    )

    # 5. Read-only batch endpoints reflect sellable bucket only (0 quarantined/blocked)
    r_batch = client.get(f"/api/v1/batches/{batch_id}", headers=mgr_hdr)
    assert r_batch.status_code == 200
    assert r_batch.json()["sellable_quantity"] == "12.000"
    assert r_batch.json()["quarantined_quantity"] == "0.000"
    assert r_batch.json()["blocked_quantity"] == "0.000"

    r_med_batches = client.get(
        f"/api/v1/medicines/{ids['med_strip']}/batches",
        headers=mgr_hdr,
    )
    assert r_med_batches.status_code == 200
    assert r_med_batches.json()["total"] == 1

    # Batch write routes must not exist
    assert client.post("/api/v1/batches", headers=mgr_hdr, json={}).status_code == 405

    # 6. Ledger reconciliation & audit logs
    with session_factory() as db:
        ledger_repo = StockLedgerRepository(db)
        assert ledger_repo.sum_bucket_balance(UUID(batch_id), InventoryBucket.SELLABLE) == Decimal(
            "12.000"
        )
        entries = ledger_repo.list_for_batch(UUID(batch_id))
        assert len(entries) == 1
        assert entries[0].transaction_type == LedgerTransactionType.PURCHASE_RECEIPT
        assert entries[0].reference_id == UUID(pur_id)

        actions = set(db.scalars(select(AuditEvent.action)).all())
        assert {
            "PURCHASE_CREATED",
            "PURCHASE_UPDATED",
            "PURCHASE_RECEIVED",
            "STOCK_RECEIVED",
            "BATCH_CREATED",
        }.issubset(actions)


def test_purchase_cancellation_and_pagination_filtering(pur_env) -> None:
    """Draft purchases can be cancelled with zero stock impact and queried via filters."""
    client, session_factory, _, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    r_p1 = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-CANCEL-1",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-10",
            "invoice_reference": "INV-C1",
            "lines": [
                {
                    "medicine_id": ids["med_syrup"],
                    "batch_number": "SYR-1",
                    "expiry_date": "2027-08-01",
                    "ordered_quantity": "12.500",
                    "unit_cost": "80.0000",
                }
            ],
        },
    )
    assert r_p1.status_code == 201
    p1_id = r_p1.json()["id"]

    r_cancel = client.post(
        f"/api/v1/purchases/{p1_id}/cancel",
        headers=mgr_hdr,
        json={"reason": "Supplier unable to fulfill"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    assert r_cancel.json()["cancel_reason"] == "Supplier unable to fulfill"

    # Cannot receive a cancelled purchase
    assert client.post(f"/api/v1/purchases/{p1_id}/receive", headers=mgr_hdr).status_code == 409

    # Filter & paginate
    r_list = client.get(
        "/api/v1/purchases?status=CANCELLED&search=INV-C1&page=1&page_size=10",
        headers=mgr_hdr,
    )
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 1

    with session_factory() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "PURCHASE_CANCELLED"))
        assert db.scalar(select(StockLedger)) is None


def test_same_batch_multiple_receipts_cost_preservation_and_date_guards(pur_env) -> None:
    """Same batch accepts multiple receipts with distinct costs; mismatched dates rejected."""
    client, session_factory, _, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    # Receipt #1 at unit_cost 40.0000
    p1 = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-SAME-1",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-01",
            "invoice_reference": "INV-S1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "SHARED-B1",
                    "manufacturing_date": "2026-01-10",
                    "expiry_date": "2027-10-31",
                    "ordered_quantity": "10.000",
                    "unit_cost": "40.0000",
                }
            ],
        },
    ).json()
    assert client.post(f"/api/v1/purchases/{p1['id']}/receive", headers=mgr_hdr).status_code == 200

    # Receipt #2 same batch at unit_cost 48.5000 (succeeds and preserves both costs)
    p2 = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-SAME-2",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-S2",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "SHARED-B1",
                    "manufacturing_date": "2026-01-10",
                    "expiry_date": "2027-10-31",
                    "ordered_quantity": "15.000",
                    "unit_cost": "48.5000",
                }
            ],
        },
    ).json()
    r2_recv = client.post(f"/api/v1/purchases/{p2['id']}/receive", headers=mgr_hdr)
    assert r2_recv.status_code == 200
    batch_id = r2_recv.json()["lines"][0]["batch_id"]

    # Receipt #3 with mismatched expiry_date -> rejected 409
    p3 = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-BAD-EXP",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-S3",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "SHARED-B1",
                    "expiry_date": "2028-01-01",
                    "ordered_quantity": "5.000",
                    "unit_cost": "50.0000",
                }
            ],
        },
    ).json()
    r3_recv = client.post(f"/api/v1/purchases/{p3['id']}/receive", headers=mgr_hdr)
    assert r3_recv.status_code == 409
    assert r3_recv.json()["code"] == "BATCH_EXPIRY_MISMATCH"

    # Receipt #4 with mismatched manufacturing_date -> rejected 409
    p4 = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-BAD-MFG",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-S4",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "SHARED-B1",
                    "manufacturing_date": "2026-03-01",
                    "expiry_date": "2027-10-31",
                    "ordered_quantity": "5.000",
                    "unit_cost": "50.0000",
                }
            ],
        },
    ).json()
    r4_recv = client.post(f"/api/v1/purchases/{p4['id']}/receive", headers=mgr_hdr)
    assert r4_recv.status_code == 409
    assert r4_recv.json()["code"] == "BATCH_MFG_DATE_MISMATCH"

    with session_factory() as db:
        batch = db.get(Batch, UUID(batch_id))
        assert batch is not None
        assert batch.sellable_quantity == Decimal("25.000")
        assert batch.purchase_cost_reference == Decimal("48.5000")
        line_costs = sorted(
            db.scalars(
                select(PurchaseLine.unit_cost).where(PurchaseLine.batch_id == batch.id)
            ).all()
        )
        assert line_costs == [Decimal("40.0000"), Decimal("48.5000")]


def test_validation_rules_and_atomic_rollback_on_line_failure(pur_env) -> None:
    """Reject inactive medicines, fractional discrete units, and roll back partial receipts."""
    client, session_factory, settings, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    # Inactive medicine rejected
    r_inact = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-INACT",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-I1",
            "lines": [
                {
                    "medicine_id": ids["med_inactive"],
                    "batch_number": "B-INACT",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "5.000",
                    "unit_cost": "10.0000",
                }
            ],
        },
    )
    assert r_inact.status_code == 422

    # Fractional discrete quantity rejected ("strip" must be integer)
    r_frac = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-FRAC",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-F1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "B-FRAC",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "2.500",
                    "unit_cost": "10.0000",
                }
            ],
        },
    )
    assert r_frac.status_code == 422

    # Atomic rollback: draft has 2 valid lines, then med_syrup is deactivated before receive
    r_rb = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-ROLLBACK",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-RB1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "RB-BATCH-1",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "10.000",
                    "unit_cost": "30.0000",
                },
                {
                    "medicine_id": ids["med_syrup"],
                    "batch_number": "RB-BATCH-2",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "5.000",
                    "unit_cost": "40.0000",
                },
            ],
        },
    )
    assert r_rb.status_code == 201
    rb_pur_id = r_rb.json()["id"]

    # Deactivate med_syrup so line #2 fails during receive_purchase
    assert (
        client.patch(
            f"/api/v1/medicines/{ids['med_syrup']}/status",
            headers=mgr_hdr,
            json={"is_active": False},
        ).status_code
        == 200
    )

    with session_factory() as db:
        mgr_id = db.query(User).filter_by(username="manager").one().id
        actor = ActorContext(
            user_id=mgr_id,
            username="manager",
            role=UserRole.MANAGER,
            permissions=permissions_for_role(UserRole.MANAGER),
            request_id="req_rb_test",
        )
        with pytest.raises(DomainValidationError, match="Inactive medicine"):
            PurchaseService(db, settings).receive_purchase(actor, UUID(rb_pur_id))

        # Verify ZERO partial batch or ledger rows from line #1 were committed
        assert db.scalar(select(Batch).where(Batch.batch_number == "RB-BATCH-1")) is None
        assert db.scalar(select(StockLedger)) is None
        pur_row = db.get(Purchase, UUID(rb_pur_id))
        assert pur_row is not None
        assert pur_row.status == PurchaseStatus.DRAFT


def test_idempotency_and_concurrent_receive_prevent_double_stock(pur_env) -> None:
    """Idempotency replays safely; concurrent receive requests increment stock only once."""
    client, session_factory, settings, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}

    p = client.post(
        "/api/v1/purchases",
        headers={**mgr_hdr, "Idempotency-Key": "idem-create-1"},
        json={
            "purchase_reference": "PUR-CONC-1",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-CONC-1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "CONC-B1",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "20.000",
                    "unit_cost": "25.0000",
                }
            ],
        },
    ).json()
    pur_id = p["id"]

    # Replaying create with same Idempotency-Key returns same purchase
    p_replay = client.post(
        "/api/v1/purchases",
        headers={**mgr_hdr, "Idempotency-Key": "idem-create-1"},
        json={
            "purchase_reference": "PUR-CONC-1",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-CONC-1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "CONC-B1",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "20.000",
                    "unit_cost": "25.0000",
                }
            ],
        },
    )
    assert p_replay.status_code == 201
    assert p_replay.json()["id"] == pur_id

    # Same Idempotency-Key with different payload -> 409 IDEMPOTENCY_CONFLICT
    r_conflict = client.post(
        "/api/v1/purchases",
        headers={**mgr_hdr, "Idempotency-Key": "idem-create-1"},
        json={
            "purchase_reference": "PUR-CONC-OTHER",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-CONC-OTHER",
        },
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"

    # Concurrent direct service receive calls (no idempotency key): only 1 succeeds!
    with session_factory() as db:
        mgr_id = db.query(User).filter_by(username="manager").one().id

    def _attempt_receive() -> int:
        with session_factory() as thread_db:
            actor = ActorContext(
                user_id=mgr_id,
                username="manager",
                role=UserRole.MANAGER,
                permissions=permissions_for_role(UserRole.MANAGER),
                request_id="req_conc_receive",
            )
            try:
                PurchaseService(thread_db, settings).receive_purchase(actor, UUID(pur_id))
                return 200
            except Exception:
                return 409

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: _attempt_receive(), range(4)))

    assert results.count(200) == 1
    assert results.count(409) == 3

    # Verify idempotent HTTP replay on /receive after already-received key
    p_idem_recv = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-IDEM-RECV",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-IDEM-RECV",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "CONC-B1",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "5.000",
                    "unit_cost": "25.0000",
                }
            ],
        },
    ).json()
    r_rec_1 = client.post(
        f"/api/v1/purchases/{p_idem_recv['id']}/receive",
        headers={**mgr_hdr, "Idempotency-Key": "idem-recv-key-1"},
    )
    r_rec_2 = client.post(
        f"/api/v1/purchases/{p_idem_recv['id']}/receive",
        headers={**mgr_hdr, "Idempotency-Key": "idem-recv-key-1"},
    )
    assert r_rec_1.status_code == 200
    assert r_rec_2.status_code == 200
    assert r_rec_1.json()["received_at"] == r_rec_2.json()["received_at"]

    # Total sellable quantity for CONC-B1 must be exactly 20 + 5 = 25 (never doubled!)
    with session_factory() as db:
        batch = db.scalar(select(Batch).where(Batch.batch_number == "CONC-B1"))
        assert batch is not None
        assert batch.sellable_quantity == Decimal("25.000")


def test_purchase_rbac_and_staff_cost_redaction(pur_env) -> None:
    """STAFF reads purchases/batches without costs; AUDITOR is read-only with costs."""
    client, _, _, _, tokens, ids = pur_env
    mgr_hdr = {"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"}
    staff_hdr = {"Authorization": f"Bearer {tokens[UserRole.STAFF]}"}
    auditor_hdr = {"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"}

    created = client.post(
        "/api/v1/purchases",
        headers=mgr_hdr,
        json={
            "purchase_reference": "PUR-RBAC-1",
            "supplier_id": ids["supplier"],
            "purchase_date": "2026-12-13",
            "invoice_reference": "INV-RBAC-1",
            "lines": [
                {
                    "medicine_id": ids["med_strip"],
                    "batch_number": "RBAC-B1",
                    "expiry_date": "2027-12-31",
                    "ordered_quantity": "10.000",
                    "unit_cost": "99.5000",
                }
            ],
        },
    ).json()
    pur_id = created["id"]
    client.post(f"/api/v1/purchases/{pur_id}/receive", headers=mgr_hdr)

    # STAFF & AUDITOR cannot write purchases
    for ro_hdr in (staff_hdr, auditor_hdr):
        assert (
            client.post(
                "/api/v1/purchases",
                headers=ro_hdr,
                json={
                    "purchase_reference": "PUR-DENIED",
                    "supplier_id": ids["supplier"],
                    "purchase_date": "2026-12-13",
                    "invoice_reference": "INV-DENIED",
                },
            ).status_code
            == 403
        )
        assert client.post(f"/api/v1/purchases/{pur_id}/receive", headers=ro_hdr).status_code == 403

    # STAFF sees purchases & batches WITHOUT any cost/monetary fields
    r_staff_pur = client.get(f"/api/v1/purchases/{pur_id}", headers=staff_hdr)
    assert r_staff_pur.status_code == 200
    staff_body = r_staff_pur.json()
    for hidden_header in ("subtotal", "tax_amount", "discount_amount", "total_amount"):
        assert hidden_header not in staff_body
    for hidden_line in ("unit_cost", "gst_rate", "tax_amount", "line_total"):
        assert hidden_line not in staff_body["lines"][0]

    r_staff_batches = client.get("/api/v1/batches", headers=staff_hdr)
    assert r_staff_batches.status_code == 200
    assert "purchase_cost_reference" not in r_staff_batches.json()["items"][0]

    # AUDITOR sees full costs on read-only endpoints
    r_aud_pur = client.get(f"/api/v1/purchases/{pur_id}", headers=auditor_hdr)
    assert r_aud_pur.status_code == 200
    assert r_aud_pur.json()["lines"][0]["unit_cost"] == "99.5000"
