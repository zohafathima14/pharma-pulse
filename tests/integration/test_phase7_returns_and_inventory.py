"""Integration tests for Phase 7: returns, quarantine, adjustments, and reconciliation."""

from collections.abc import Iterator
from datetime import date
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
    AuditEvent,
    Batch,
    Medicine,
    PurchaseLine,
    StockLedger,
    Supplier,
    User,
)
from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    ReturnCondition,
    ReturnInspectionClassification,
    UserRole,
)
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def phase7_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]]]:
    """Bootstrap isolated migrated DB with 4 roles, 2 medicines, and 1 supplier."""
    db_file = tmp_path / "phase7_test.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("phase7-integration-test-secret-minimum-32-bytes"),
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
            medicine_code="P7-MED-1",
            name="Azithromycin 500mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("2.000"),
            is_active=True,
        )
        med2 = Medicine(
            medicine_code="P7-MED-2",
            name="Cetirizine 10mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("2.000"),
            is_active=True,
        )
        sup = Supplier(name="Phase7 PharmaDist", is_active=True)
        db.add_all([med1, med2, sup])
        db.commit()
        ids["med1"] = str(med1.id)
        ids["med2"] = str(med2.id)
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
        yield client, session_factory, settings, tokens, ids

    engine.dispose()


def _create_and_receive_purchase(
    client: TestClient,
    token: str,
    *,
    ref: str,
    inv_ref: str,
    supplier_id: str,
    medicine_id: str,
    batch_number: str,
    expiry_date: str,
    quantity: str,
    unit_cost: str,
    gst_rate: str = "12.00",
) -> dict:
    created = client.post(
        "/api/v1/purchases",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "purchase_reference": ref,
            "supplier_id": supplier_id,
            "invoice_reference": inv_ref,
            "purchase_date": "2026-12-01",
            "lines": [
                {
                    "medicine_id": medicine_id,
                    "batch_number": batch_number,
                    "expiry_date": expiry_date,
                    "ordered_quantity": quantity,
                    "received_quantity": quantity,
                    "unit_cost": unit_cost,
                    "gst_rate": gst_rate,
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    purchase_id = created.json()["id"]
    received = client.post(
        f"/api/v1/purchases/{purchase_id}/receive",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert received.status_code == 200, received.text
    return received.json()


def _create_and_post_sale(
    client: TestClient,
    token: str,
    *,
    ref: str,
    medicine_id: str,
    quantity: str,
    unit_price: str,
    gst_rate: str = "10.00",
) -> dict:
    created = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "sale_reference": ref,
            "sale_date": "2026-12-10",
            "items": [
                {
                    "medicine_id": medicine_id,
                    "requested_quantity": quantity,
                    "unit_price": unit_price,
                    "gst_rate": gst_rate,
                    "tax_mode": "EXCLUSIVE",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    sale_id = created.json()["id"]
    posted = client.post(
        f"/api/v1/sales/{sale_id}/post",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert posted.status_code == 200, posted.text
    return posted.json()


def test_customer_sale_returns_quarantine_partial_returns_and_cogs_reversal(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Customer returns enter quarantine, prevent over-return, and redact STAFF costs."""
    client, session_factory, _settings, tokens, ids = phase7_env

    # Two receipts on same batch: 5 @ 10 + 5 @ 12 = 10 units
    _create_and_receive_purchase(
        client,
        tokens[UserRole.MANAGER],
        ref="P7-PO-1",
        inv_ref="P7-INV-1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-B1",
        expiry_date="2028-06-30",
        quantity="5.000",
        unit_cost="10.0000",
    )
    pur2 = _create_and_receive_purchase(
        client,
        tokens[UserRole.MANAGER],
        ref="P7-PO-2",
        inv_ref="P7-INV-2",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-B1",
        expiry_date="2028-06-30",
        quantity="5.000",
        unit_cost="12.0000",
    )
    batch_id = pur2["lines"][0]["batch_id"]

    # Create a DRAFT sale and ensure returns against DRAFT are rejected (409)
    draft = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "sale_reference": "P7-SALE-DRAFT",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "1.000",
                    "unit_price": "20.0000",
                }
            ],
        },
    ).json()
    draft_ret = client.post(
        f"/api/v1/sales/{draft['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "RET-DRAFT-FAIL",
            "return_reason": "Cannot return draft",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "1.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    )
    assert draft_ret.status_code == 409
    assert draft_ret.json()["code"] == "INVALID_SALE_STATUS"

    # Post sale of 8 units @ 20 + 10% GST -> 5*10 + 3*12 = 86.0000 COGS, 2 left sellable
    sale = _create_and_post_sale(
        client,
        tokens[UserRole.STAFF],
        ref="P7-SALE-1",
        medicine_id=ids["med1"],
        quantity="8.000",
        unit_price="20.0000",
        gst_rate="10.00",
    )
    sale_id = sale["id"]
    sale_line_id = sale["lines"][0]["id"]

    # STAFF records partial return #1 of 4 units -> must enter QUARANTINED and omit COGS
    r1 = client.post(
        f"/api/v1/sales/{sale_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-SRET-1",
            "return_reason": "Customer bought excess",
            "lines": [
                {
                    "original_sale_line_id": sale_line_id,
                    "batch_id": batch_id,
                    "returned_quantity": "4.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    )
    assert r1.status_code == 201, r1.text
    r1_data = r1.json()
    assert r1_data["approval_status"] == "PENDING_INSPECTION"
    assert Decimal(r1_data["refund_subtotal"]) == Decimal("80.0000")
    assert Decimal(r1_data["refund_tax"]) == Decimal("8.0000")
    assert Decimal(r1_data["refund_total"]) == Decimal("88.0000")
    assert "total_cogs_reversed" not in r1_data
    assert "cogs_reversed" not in r1_data["lines"][0]
    assert Decimal(r1_data["lines"][0]["quarantined_quantity"]) == Decimal("4.000")

    # MANAGER reads the same return -> sees exact reverse-FIFO COGS reversal (3*12 + 1*10 = 46.0000)
    r1_mgr = client.get(
        f"/api/v1/returns/{r1_data['id']}",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert r1_mgr.status_code == 200
    assert Decimal(r1_mgr.json()["total_cogs_reversed"]) == Decimal("46.0000")

    # Quarantined stock must NOT be included in FEFO (only 2 sellable left, so 3 fails)
    quarantined_sale = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "sale_reference": "P7-SALE-FAIL-QUAR",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "3.000",
                    "unit_price": "20.0000",
                }
            ],
        },
    ).json()
    fail_post = client.post(
        f"/api/v1/sales/{quarantined_sale['id']}/post",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert fail_post.status_code == 422
    assert fail_post.json()["code"] == "INSUFFICIENT_STOCK"

    # Second partial return of 2 units (OPENED) succeeds -> total 6 of 8 returned
    r2 = client.post(
        f"/api/v1/sales/{sale_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-SRET-2",
            "return_reason": "Opened outer box",
            "lines": [
                {
                    "original_sale_line_id": sale_line_id,
                    "batch_id": batch_id,
                    "returned_quantity": "2.000",
                    "return_condition": ReturnCondition.OPENED,
                }
            ],
        },
    )
    assert r2.status_code == 201

    # Third return trying 3 units (cumulative 9 > 8) fails
    r3 = client.post(
        f"/api/v1/sales/{sale_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-SRET-OVER",
            "return_reason": "Over-return attempt",
            "lines": [
                {
                    "original_sale_line_id": sale_line_id,
                    "batch_id": batch_id,
                    "returned_quantity": "3.000",
                    "return_condition": ReturnCondition.UNKNOWN,
                }
            ],
        },
    )
    assert r3.status_code == 422
    assert r3.json()["code"] == "RETURN_QUANTITY_EXCEEDED"

    # Reversing a sale that already has returns must be blocked
    rev_blocked = client.post(
        f"/api/v1/sales/{sale_id}/reverse",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={"reason": "Attempt reversal after returns"},
    )
    assert rev_blocked.status_code == 409
    assert rev_blocked.json()["code"] == "SALE_HAS_RETURNS"

    # List returns for sale
    listed = client.get(
        f"/api/v1/sales/{sale_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 2


def test_quarantine_inspection_release_damaged_disposed_and_expiry_guard(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """ADMIN/MANAGER inspect quarantine; expired stock blocked; double release rejected."""
    client, session_factory, _settings, tokens, ids = phase7_env

    pur = _create_and_receive_purchase(
        client,
        tokens[UserRole.ADMIN],
        ref="P7-INSP-PO1",
        inv_ref="P7-INSP-INV1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-INSP-B1",
        expiry_date="2028-09-30",
        quantity="10.000",
        unit_cost="15.0000",
    )
    batch_id = pur["lines"][0]["batch_id"]
    sale = _create_and_post_sale(
        client,
        tokens[UserRole.STAFF],
        ref="P7-INSP-SALE1",
        medicine_id=ids["med1"],
        quantity="6.000",
        unit_price="25.0000",
    )
    ret = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-INSP-RET1",
            "return_reason": "Mixed batch condition return",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "4.000",
                    "return_condition": ReturnCondition.DAMAGED,
                }
            ],
        },
    ).json()
    ret_id = ret["id"]
    ret_line_id = ret["lines"][0]["id"]

    # STAFF and AUDITOR cannot inspect/release quarantine (403)
    for denied_role in (UserRole.STAFF, UserRole.AUDITOR):
        denied = client.post(
            f"/api/v1/returns/{ret_id}/inspect",
            headers={"Authorization": f"Bearer {tokens[denied_role]}"},
            json={
                "reason": "Unauthorized release attempt",
                "lines": [
                    {
                        "sale_return_line_id": ret_line_id,
                        "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                    }
                ],
            },
        )
        assert denied.status_code == 403

    # MANAGER classifies 2 APPROVED_FOR_RESALE, 1 DAMAGED (to BLOCKED), 1 DISPOSED
    insp = client.post(
        f"/api/v1/returns/{ret_id}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "reason": "2 strips intact, 1 crushed, 1 torn blister",
            "lines": [
                {
                    "sale_return_line_id": ret_line_id,
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                    "quantity": "2.000",
                },
                {
                    "sale_return_line_id": ret_line_id,
                    "classification": ReturnInspectionClassification.DAMAGED,
                    "quantity": "1.000",
                },
                {
                    "sale_return_line_id": ret_line_id,
                    "classification": ReturnInspectionClassification.DISPOSED,
                    "quantity": "1.000",
                },
            ],
        },
    )
    assert insp.status_code == 200, insp.text
    summary = insp.json()
    line_out = summary["sale_return"]["lines"][0]
    assert Decimal(line_out["quarantined_quantity"]) == Decimal("0.000")
    assert Decimal(line_out["approved_quantity"]) == Decimal("2.000")
    assert Decimal(line_out["damaged_quantity"]) == Decimal("1.000")
    assert Decimal(line_out["disposed_quantity"]) == Decimal("1.000")
    assert line_out["inspection_status"] == "MIXED_INSPECTION"
    assert len(summary["inspections"]) == 3

    # Batch buckets: initial 10 - 6 sold = 4 + 2 restocked = 6 sellable; 0 quarantined; 1 blocked
    batch_resp = client.get(
        f"/api/v1/batches/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    ).json()
    assert Decimal(batch_resp["sellable_quantity"]) == Decimal("6.000")
    assert Decimal(batch_resp["quarantined_quantity"]) == Decimal("0.000")
    assert Decimal(batch_resp["blocked_quantity"]) == Decimal("1.000")

    # Double release from quarantine must fail (409 QUARANTINE_ALREADY_RELEASED)
    double_rel = client.post(
        f"/api/v1/returns/{ret_id}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "reason": "Double release check",
            "lines": [
                {
                    "sale_return_line_id": ret_line_id,
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                }
            ],
        },
    )
    assert double_rel.status_code == 409
    assert double_rel.json()["code"] == "QUARANTINE_ALREADY_RELEASED"

    # Expired batch test: another return, expire batch, verify ADMIN cannot release to sellable
    ret_exp = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-INSP-RET-EXP",
            "return_reason": "Late customer return",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "2.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    ).json()
    with session_factory() as db:
        b = db.get(Batch, UUID(batch_id))
        assert b is not None
        b.expiry_date = date(2025, 1, 1)
        db.commit()

    exp_release = client.post(
        f"/api/v1/returns/{ret_exp['id']}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "reason": "Admin tries to restock expired batch",
            "lines": [
                {
                    "sale_return_line_id": ret_exp["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                }
            ],
        },
    )
    assert exp_release.status_code == 422
    assert exp_release.json()["code"] == "EXPIRED_STOCK_CANNOT_BE_RELEASED"

    # Disposal of expired batch succeeds
    exp_dispose = client.post(
        f"/api/v1/returns/{ret_exp['id']}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "reason": "Dispose expired quarantine",
            "lines": [
                {
                    "sale_return_line_id": ret_exp["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.DISPOSED,
                }
            ],
        },
    )
    assert exp_dispose.status_code == 200

    # GET inspection history as STAFF omits COGS
    insp_get = client.get(
        f"/api/v1/returns/{ret_id}/inspection",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert insp_get.status_code == 200
    assert "total_cogs_reversed" not in insp_get.json()["sale_return"]


def test_supplier_purchase_returns_and_consumed_stock_protection(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Supplier returns reduce remaining lot & sellable stock while rejecting sold stock."""
    client, session_factory, _settings, tokens, ids = phase7_env

    # Draft purchase cannot have supplier returns
    draft_po = client.post(
        "/api/v1/purchases",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "purchase_reference": "P7-SR-DRAFT",
            "supplier_id": ids["sup"],
            "invoice_reference": "P7-SR-DRAFT-INV",
            "purchase_date": "2026-12-01",
            "lines": [
                {
                    "medicine_id": ids["med1"],
                    "batch_number": "P7-SR-B0",
                    "expiry_date": "2028-05-01",
                    "ordered_quantity": "10.000",
                    "received_quantity": "10.000",
                    "unit_cost": "15.0000",
                }
            ],
        },
    ).json()
    draft_sr = client.post(
        f"/api/v1/purchases/{draft_po['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "SR-DRAFT-FAIL",
            "return_reason": "Cannot return unreceived PO",
            "lines": [
                {"purchase_line_id": draft_po["lines"][0]["id"], "returned_quantity": "1.000"}
            ],
        },
    )
    assert draft_sr.status_code == 409

    # Receive 20 units @ 15.00 + 12% GST
    pur = _create_and_receive_purchase(
        client,
        tokens[UserRole.MANAGER],
        ref="P7-SR-PO1",
        inv_ref="P7-SR-INV1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-SR-B1",
        expiry_date="2028-05-01",
        quantity="20.000",
        unit_cost="15.0000",
        gst_rate="12.00",
    )
    pur_id = pur["id"]
    pline_id = pur["lines"][0]["id"]
    batch_id = pur["lines"][0]["batch_id"]

    # Sell 12 units -> remaining_quantity = 8
    _create_and_post_sale(
        client,
        tokens[UserRole.STAFF],
        ref="P7-SR-SALE1",
        medicine_id=ids["med1"],
        quantity="12.000",
        unit_price="25.0000",
    )

    # STAFF and AUDITOR cannot create supplier returns (403)
    for denied in (UserRole.STAFF, UserRole.AUDITOR):
        r = client.post(
            f"/api/v1/purchases/{pur_id}/returns",
            headers={"Authorization": f"Bearer {tokens[denied]}"},
            json={
                "return_reference": f"SR-DENY-{denied.value}",
                "return_reason": "Unauthorized",
                "lines": [{"purchase_line_id": pline_id, "returned_quantity": "1.000"}],
            },
        )
        assert r.status_code == 403

    # Returning 10 units (> 8 unconsumed) must fail (consumed inventory protected)
    over_sr = client.post(
        f"/api/v1/purchases/{pur_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "SR-OVER-1",
            "return_reason": "Returning sold goods attempt",
            "lines": [{"purchase_line_id": pline_id, "returned_quantity": "10.000"}],
        },
    )
    assert over_sr.status_code == 422
    assert over_sr.json()["code"] == "INSUFFICIENT_RECEIPT_QUANTITY"

    # Valid return of 5 units with Idempotency-Key -> 5 * 15 = 75.0000 + 9.0000 GST = 84.0000
    sr_payload = {
        "return_reference": "SR-OK-1",
        "return_reason": "Short expiry credit note agreed with supplier",
        "lines": [{"purchase_line_id": pline_id, "returned_quantity": "5.000"}],
    }
    sr1 = client.post(
        f"/api/v1/purchases/{pur_id}/returns",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.MANAGER]}",
            "Idempotency-Key": "idem-sr-001",
        },
        json=sr_payload,
    )
    assert sr1.status_code == 201, sr1.text
    sr1_data = sr1.json()
    assert Decimal(sr1_data["total_return_value"]) == Decimal("84.0000")
    assert Decimal(sr1_data["lines"][0]["unit_cost"]) == Decimal("15.0000")

    # Idempotent replay does NOT double return
    sr1_replay = client.post(
        f"/api/v1/purchases/{pur_id}/returns",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.MANAGER]}",
            "Idempotency-Key": "idem-sr-001",
        },
        json=sr_payload,
    )
    assert sr1_replay.status_code == 201
    assert sr1_replay.json()["id"] == sr1_data["id"]

    # Check PurchaseLine.remaining_quantity == 3 and Batch.sellable_quantity == 3
    with session_factory() as db:
        pl = db.get(PurchaseLine, UUID(pline_id))
        b = db.get(Batch, UUID(batch_id))
        assert pl is not None and b is not None
        assert pl.remaining_quantity == Decimal("3.000")
        assert b.sellable_quantity == Decimal("3.000")

    # STAFF reads supplier returns without internal cost/value fields
    staff_list = client.get(
        f"/api/v1/purchases/{pur_id}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert staff_list.status_code == 200
    item = staff_list.json()["items"][0]
    assert "total_return_value" not in item
    assert "unit_cost" not in item["lines"][0]


def test_inventory_adjustments_rbac_negative_guard_and_idempotency(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Test DAMAGED, EXPIRED, MISSING, positive/negative adjustments, RBAC, and idempotency."""
    client, session_factory, _settings, tokens, ids = phase7_env

    pur = _create_and_receive_purchase(
        client,
        tokens[UserRole.ADMIN],
        ref="P7-ADJ-PO1",
        inv_ref="P7-ADJ-INV1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-ADJ-B1",
        expiry_date="2028-10-15",
        quantity="20.000",
        unit_cost="10.0000",
    )
    batch_id = pur["lines"][0]["batch_id"]

    # STAFF and AUDITOR cannot create adjustments (403)
    for denied in (UserRole.STAFF, UserRole.AUDITOR):
        r = client.post(
            "/api/v1/inventory/adjustments",
            headers={"Authorization": f"Bearer {tokens[denied]}"},
            json={
                "adjustment_reference": f"ADJ-DENY-{denied.value}",
                "medicine_id": ids["med1"],
                "batch_id": batch_id,
                "adjustment_type": AdjustmentType.MISSING,
                "quantity_change": "-1.000",
                "reason": "Unauthorized attempt",
            },
        )
        assert r.status_code == 403

    # 1. DAMAGED transfer from SELLABLE -> BLOCKED (-3 sellable, +3 blocked)
    adj_dmg = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "adjustment_reference": "ADJ-DMG-1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.DAMAGED,
            "inventory_bucket": InventoryBucket.SELLABLE,
            "target_bucket": InventoryBucket.BLOCKED,
            "quantity_change": "-3.000",
            "reason": "Shelf water leak damaged 3 strips",
        },
    )
    assert adj_dmg.status_code == 201, adj_dmg.text
    assert Decimal(adj_dmg.json()["new_quantity"]) == Decimal("17.000")
    assert Decimal(adj_dmg.json()["target_new_quantity"]) == Decimal("3.000")

    # 2. MISSING shrinkage write-off (-2 sellable -> 15 sellable)
    adj_miss = client.post(
        "/api/v1/inventory/adjustments",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.ADMIN]}",
            "Idempotency-Key": "idem-adj-miss",
        },
        json={
            "adjustment_reference": "ADJ-MISS-1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.MISSING,
            "quantity_change": "-2.000",
            "reason": "Missing units found during cycle count",
            "reference_note": "CC-2026-12",
        },
    )
    assert adj_miss.status_code == 201
    # Replay idempotency key does NOT subtract again
    adj_miss_replay = client.post(
        "/api/v1/inventory/adjustments",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.ADMIN]}",
            "Idempotency-Key": "idem-adj-miss",
        },
        json={
            "adjustment_reference": "ADJ-MISS-1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.MISSING,
            "quantity_change": "-2.000",
            "reason": "Missing units found during cycle count",
            "reference_note": "CC-2026-12",
        },
    )
    assert adj_miss_replay.status_code == 201
    assert adj_miss_replay.json()["id"] == adj_miss.json()["id"]

    # 3. Positive PHYSICAL_COUNT_DISCREPANCY (+1 -> restores 1 lot unit -> 16 sellable)
    adj_pos = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "ADJ-POS-1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
            "source_classification": AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
            "quantity_change": "1.000",
            "reason": "Found misplaced unopened strip on upper rack",
        },
    )
    assert adj_pos.status_code == 201
    assert Decimal(adj_pos.json()["new_quantity"]) == Decimal("16.000")

    # 4. EXPIRED write-off from BLOCKED (-3 blocked -> 0 blocked)
    adj_exp = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "ADJ-EXP-1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.EXPIRED,
            "inventory_bucket": InventoryBucket.BLOCKED,
            "quantity_change": "-3.000",
            "reason": "Destroyed blocked damaged/expired stock",
        },
    )
    assert adj_exp.status_code == 201
    assert Decimal(adj_exp.json()["new_quantity"]) == Decimal("0.000")

    # 5. Negative inventory rejection (-50 > 16)
    adj_neg_fail = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "ADJ-NEG-FAIL",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.INCORRECT_RECORD,
            "quantity_change": "-50.000",
            "reason": "Over-deduction test",
        },
    )
    assert adj_neg_fail.status_code == 422
    assert adj_neg_fail.json()["code"] == "INSUFFICIENT_STOCK"

    # STAFF & AUDITOR can read adjustment history (read-only)
    adj_list = client.get(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )
    assert adj_list.status_code == 200
    assert adj_list.json()["total"] == 4
    single = client.get(
        f"/api/v1/inventory/adjustments/{adj_pos.json()['id']}",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert single.status_code == 200


def test_inventory_reconciliation_detection_and_rbac(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Reconciliation reports CONSISTENT on clean state, detects corruption without auto-fixing."""
    client, session_factory, _settings, tokens, ids = phase7_env

    pur = _create_and_receive_purchase(
        client,
        tokens[UserRole.ADMIN],
        ref="P7-REC-PO1",
        inv_ref="P7-REC-INV1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-REC-B1",
        expiry_date="2028-11-30",
        quantity="25.000",
        unit_cost="10.0000",
    )
    batch_id = pur["lines"][0]["batch_id"]
    pline_id = pur["lines"][0]["id"]

    sale = _create_and_post_sale(
        client,
        tokens[UserRole.STAFF],
        ref="P7-REC-SALE1",
        medicine_id=ids["med1"],
        quantity="10.000",
        unit_price="20.0000",
    )
    ret = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-REC-RET1",
            "return_reason": "Return 3 strips",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "3.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    ).json()
    # Inspect 2 restock, 1 damaged
    client.post(
        f"/api/v1/returns/{ret['id']}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "reason": "Inspect mixed",
            "lines": [
                {
                    "sale_return_line_id": ret["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                    "quantity": "2.000",
                },
                {
                    "sale_return_line_id": ret["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.DAMAGED,
                    "quantity": "1.000",
                },
            ],
        },
    )
    # Also run a supplier return of 4 and a positive adjustment of +1 (unlinked surplus check)
    client.post(
        f"/api/v1/purchases/{pur['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "P7-REC-SR1",
            "return_reason": "Return 4 unsold",
            "lines": [{"purchase_line_id": pline_id, "returned_quantity": "4.000"}],
        },
    )
    client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "P7-REC-ADJ1",
            "medicine_id": ids["med1"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
            "source_classification": AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
            "quantity_change": "1.000",
            "reason": "Audit surplus check",
        },
    )

    # STAFF gets 403 Forbidden on reconciliation endpoints
    assert (
        client.get(
            "/api/v1/inventory/reconciliation",
            headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        ).status_code
        == 403
    )

    # ADMIN & AUDITOR get full financial report (CONSISTENT, zero discrepancies)
    rec_admin = client.get(
        "/api/v1/inventory/reconciliation",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    )
    assert rec_admin.status_code == 200, rec_admin.text
    admin_data = rec_admin.json()
    assert admin_data["status"] == "CONSISTENT"
    assert admin_data["discrepancy_count"] == 0
    assert Decimal(admin_data["total_receipt_value_remaining"]) == Decimal("140.0000")

    rec_auditor = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert rec_auditor.status_code == 200
    assert "receipt_value_remaining" in rec_auditor.json()
    assert rec_auditor.json()["is_consistent"] is True

    # MANAGER gets operational report WITHOUT receipt_value_remaining
    rec_mgr = client.get(
        "/api/v1/inventory/reconciliation",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert rec_mgr.status_code == 200
    mgr_data = rec_mgr.json()
    assert "total_receipt_value_remaining" not in mgr_data
    assert "receipt_value_remaining" not in mgr_data["batches"][0]
    assert mgr_data["status"] == "CONSISTENT"

    # Intentionally corrupt DB:
    # 1) Change batch.sellable_quantity directly without ledger
    # 2) Change purchase_line.remaining_quantity directly
    # 3) Insert orphan StockLedger entry pointing to missing Purchase
    with session_factory() as db:
        b = db.get(Batch, UUID(batch_id))
        pl = db.get(PurchaseLine, UUID(pline_id))
        assert b is not None and pl is not None
        original_sellable = b.sellable_quantity
        b.sellable_quantity = original_sellable + Decimal("5.000")
        pl.remaining_quantity = pl.remaining_quantity - Decimal("2.000")
        db.add(
            StockLedger(
                medicine_id=UUID(ids["med1"]),
                batch_id=UUID(batch_id),
                transaction_type=LedgerTransactionType.PURCHASE_RECEIPT,
                inventory_bucket=InventoryBucket.SELLABLE,
                quantity_change=Decimal("3.000"),
                bucket_balance_after=Decimal("999.000"),
                reference_type=LedgerReferenceType.PURCHASE,
                reference_id=uuid4(),
                reason="Corrupted orphan entry",
            )
        )
        db.commit()

    rec_broken = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    )
    assert rec_broken.status_code == 200
    broken_data = rec_broken.json()
    assert broken_data["is_consistent"] is False
    codes = {d["code"] for d in broken_data["discrepancies"]}
    assert "LEDGER_SELLABLE_MISMATCH" in codes
    assert "RECEIPT_BATCH_MISMATCH" in codes
    assert "INVALID_MOVEMENT_SEQUENCE" in codes
    assert "MISSING_LEDGER_REFERENCE" in codes

    # Verify reconciliation did NOT auto-repair inventory
    with session_factory() as db:
        b_after = db.get(Batch, UUID(batch_id))
        pl_after = db.get(PurchaseLine, UUID(pline_id))
        assert b_after is not None and pl_after is not None
        assert b_after.sellable_quantity == original_sellable + Decimal("5.000")
        assert pl_after.remaining_quantity == Decimal("12.000")
        mismatch_audit = db.scalar(
            select(AuditEvent).where(AuditEvent.action == "RECONCILIATION_MISMATCH").limit(1)
        )
        assert mismatch_audit is not None


def test_phase7_atomic_rollback_and_idempotency(
    phase7_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Failed multi-line return rolls back completely; idempotency blocks duplicate intake."""
    client, session_factory, _settings, tokens, ids = phase7_env

    pur1 = _create_and_receive_purchase(
        client,
        tokens[UserRole.ADMIN],
        ref="P7-ATOM-PO1",
        inv_ref="P7-ATOM-INV1",
        supplier_id=ids["sup"],
        medicine_id=ids["med1"],
        batch_number="P7-ATOM-B1",
        expiry_date="2028-12-31",
        quantity="5.000",
        unit_cost="10.0000",
    )
    pur2 = _create_and_receive_purchase(
        client,
        tokens[UserRole.ADMIN],
        ref="P7-ATOM-PO2",
        inv_ref="P7-ATOM-INV2",
        supplier_id=ids["sup"],
        medicine_id=ids["med2"],
        batch_number="P7-ATOM-B2",
        expiry_date="2028-12-31",
        quantity="5.000",
        unit_cost="12.0000",
    )
    b1_id = pur1["lines"][0]["batch_id"]
    b2_id = pur2["lines"][0]["batch_id"]

    sale = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "sale_reference": "P7-ATOM-SALE",
            "items": [
                {
                    "medicine_id": ids["med1"],
                    "requested_quantity": "3.000",
                    "unit_price": "20.0000",
                },
                {
                    "medicine_id": ids["med2"],
                    "requested_quantity": "2.000",
                    "unit_price": "25.0000",
                },
            ],
        },
    ).json()
    client.post(
        f"/api/v1/sales/{sale['id']}/post",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
    )

    # Line 1 valid (2 <= 3), Line 2 exceeds sold qty (5 > 2) -> complete rollback!
    failed_ret = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P7-ATOM-RET-FAIL",
            "return_reason": "Partial failure rollback check",
            "lines": [
                {
                    "batch_id": b1_id,
                    "returned_quantity": "2.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                },
                {
                    "batch_id": b2_id,
                    "returned_quantity": "5.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                },
            ],
        },
    )
    assert failed_ret.status_code == 422
    with session_factory() as db:
        b1 = db.get(Batch, UUID(b1_id))
        assert b1 is not None
        assert b1.quarantined_quantity == Decimal("0.000")

    # Idempotent customer return creation
    ret_payload = {
        "return_reference": "P7-ATOM-RET-IDEM",
        "return_reason": "Idempotent return test",
        "lines": [
            {
                "batch_id": b1_id,
                "returned_quantity": "2.000",
                "return_condition": ReturnCondition.SEALED_GOOD,
            }
        ],
    }
    first = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.STAFF]}",
            "Idempotency-Key": "idem-cust-ret-1",
        },
        json=ret_payload,
    )
    second = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={
            "Authorization": f"Bearer {tokens[UserRole.STAFF]}",
            "Idempotency-Key": "idem-cust-ret-1",
        },
        json=ret_payload,
    )
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    with session_factory() as db:
        b1 = db.get(Batch, UUID(b1_id))
        assert b1 is not None
        assert b1.quarantined_quantity == Decimal("2.000")
