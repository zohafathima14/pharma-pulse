"""Phase 7.1 inventory integrity audit regression tests."""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models import Batch, Medicine, PurchaseLine, Supplier, User
from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    ReturnCondition,
    ReturnInspectionClassification,
    UserRole,
)
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def audit_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]]]:
    """Isolated migrated DB fixture for Phase 7.1 regression tests."""
    db_file = tmp_path / "phase7_audit.db"
    db_url = f"sqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    command.upgrade(Config("alembic.ini"), "head")
    get_settings.cache_clear()

    settings = Settings(
        _env_file=None,
        environment="testing",
        database_url=db_url,
        jwt_secret=SecretStr("phase71-audit-test-secret-minimum-32-bytes-ok"),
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
        med = Medicine(
            medicine_code="P71-MED-1",
            name="Amoxicillin 250mg",
            unit_of_measurement="strip",
            reorder_level=Decimal("2.000"),
            is_active=True,
        )
        sup = Supplier(name="Audit Pharma Supply", is_active=True)
        db.add_all([med, sup])
        db.commit()
        ids["med"] = str(med.id)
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


def _receive_po(
    client: TestClient,
    token: str,
    *,
    ref: str,
    inv: str,
    sup_id: str,
    med_id: str,
    batch_number: str,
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
                    "expiry_date": "2028-12-31",
                    "ordered_quantity": qty,
                    "received_quantity": qty,
                    "unit_cost": cost,
                    "gst_rate": "12.00",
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


def test_positive_surplus_adjustment_allows_fefo_preview_post_and_reconciles(
    audit_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Positive SELLABLE adjustment above receipt quantity allocates in FEFO and reconciles."""
    client, session_factory, _settings, tokens, ids = audit_env

    pur = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-POS-PO1",
        inv="P71-POS-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-POS-B1",
        qty="10.000",
        cost="10.0000",
    )
    batch_id = pur["lines"][0]["batch_id"]
    pline_id = pur["lines"][0]["id"]

    # Positive surplus adjustment (+5) with no receipt headroom -> 15 total sellable
    adj = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "P71-POS-ADJ1",
            "medicine_id": ids["med"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.PHYSICAL_COUNT_DISCREPANCY,
            "source_classification": AdjustmentSourceClassification.PHYSICAL_COUNT_SURPLUS,
            "quantity_change": "5.000",
            "reason": "Physical surplus verified on shelf",
        },
    )
    assert adj.status_code == 201, adj.text
    assert Decimal(adj.json()["new_quantity"]) == Decimal("15.000")
    assert Decimal(adj.json()["unlinked_lot_quantity_delta"]) == Decimal("5.000")

    # FEFO sale of 13 units (10 from receipt lot @ 10 + 3 from unlinked surplus @ 0 = 100 COGS)
    draft = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "sale_reference": "P71-POS-SALE1",
            "items": [
                {
                    "medicine_id": ids["med"],
                    "requested_quantity": "13.000",
                    "unit_price": "20.0000",
                    "gst_rate": "5.00",
                }
            ],
        },
    ).json()
    preview = client.post(
        f"/api/v1/sales/{draft['id']}/preview",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert preview.status_code == 200, preview.text
    assert Decimal(preview.json()["projected_cogs"]) == Decimal("100.0000")

    posted = client.post(
        f"/api/v1/sales/{draft['id']}/post",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert posted.status_code == 200, posted.text
    assert Decimal(posted.json()["total_cogs"]) == Decimal("100.0000")

    # Reconciliation must report CONSISTENT with 2 unlinked remaining and 0 receipt remaining
    rec1 = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    )
    assert rec1.status_code == 200
    assert rec1.json()["is_consistent"] is True
    assert Decimal(rec1.json()["stored_sellable_quantity"]) == Decimal("2.000")
    assert Decimal(rec1.json()["unlinked_sellable_adjustments"]) == Decimal("2.000")
    assert Decimal(rec1.json()["receipt_remaining_quantity"]) == Decimal("0.000")

    # Sell remaining 2 units -> batch sellable becomes 0 and reconciliation stays CONSISTENT
    draft2 = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "sale_reference": "P71-POS-SALE2",
            "items": [
                {
                    "medicine_id": ids["med"],
                    "requested_quantity": "2.000",
                    "unit_price": "20.0000",
                }
            ],
        },
    ).json()
    posted2 = client.post(
        f"/api/v1/sales/{draft2['id']}/post",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    )
    assert posted2.status_code == 200, posted2.text

    rec2 = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    )
    assert rec2.status_code == 200
    assert rec2.json()["is_consistent"] is True
    with session_factory() as db:
        pl = db.get(PurchaseLine, UUID(pline_id))
        assert pl is not None and pl.remaining_quantity == Decimal("0.000")


def test_quarantined_stock_cannot_be_returned_to_supplier(
    audit_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Quarantined customer returns remain ineligible for supplier returns until released."""
    client, _sf, _settings, tokens, ids = audit_env

    pur = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-QS-PO1",
        inv="P71-QS-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-QS-B1",
        qty="10.000",
        cost="10.0000",
    )
    batch_id = pur["lines"][0]["batch_id"]
    pline_id = pur["lines"][0]["id"]

    # Sell all 10 units -> sellable=0, remaining=0
    sale = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "sale_reference": "P71-QS-SALE1",
            "items": [
                {"medicine_id": ids["med"], "requested_quantity": "10.000", "unit_price": "20.0000"}
            ],
        },
    ).json()
    assert (
        client.post(
            f"/api/v1/sales/{sale['id']}/post",
            headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        ).status_code
        == 200
    )

    # Customer returns 4 units with UNKNOWN condition -> enters QUARANTINED
    ret = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.STAFF]}"},
        json={
            "return_reference": "P71-QS-RET1",
            "return_reason": "Unlabeled customer return",
            "lines": [
                {
                    "batch_id": batch_id,
                    "returned_quantity": "4.000",
                    "return_condition": ReturnCondition.UNKNOWN,
                }
            ],
        },
    )
    assert ret.status_code == 201, ret.text
    assert ret.json()["lines"][0]["return_condition"] == "UNKNOWN"

    # Attempt supplier return while stock is still quarantined -> MUST reject
    sr_fail = client.post(
        f"/api/v1/purchases/{pur['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "P71-QS-SR-FAIL",
            "return_reason": "Attempt supplier return from quarantine",
            "lines": [{"purchase_line_id": pline_id, "returned_quantity": "2.000"}],
        },
    )
    assert sr_fail.status_code == 422
    assert sr_fail.json()["code"] == "INSUFFICIENT_RECEIPT_QUANTITY"

    # Approve 2 for resale -> now 2 can be returned to supplier cleanly
    insp = client.post(
        f"/api/v1/returns/{ret.json()['id']}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "reason": "2 strips intact, approved for resale",
            "lines": [
                {
                    "sale_return_line_id": ret.json()["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                    "quantity": "2.000",
                }
            ],
        },
    )
    assert insp.status_code == 200

    sr_ok = client.post(
        f"/api/v1/purchases/{pur['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "P71-QS-SR-OK",
            "return_reason": "Return released unsold stock",
            "lines": [{"purchase_line_id": pline_id, "returned_quantity": "2.000"}],
        },
    )
    assert sr_ok.status_code == 201


def test_multilot_partial_return_cogs_refund_and_lot_restoration(
    audit_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Partial return across 2 receipt lots preserves discounts/GST, COGS & restores lots."""
    client, session_factory, _settings, tokens, ids = audit_env

    pur1 = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-ML-PO1",
        inv="P71-ML-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-ML-B1",
        qty="5.000",
        cost="10.0000",
    )
    pur2 = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-ML-PO2",
        inv="P71-ML-INV2",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-ML-B1",
        qty="5.000",
        cost="14.0000",
    )
    pline1_id = pur1["lines"][0]["id"]
    pline2_id = pur2["lines"][0]["id"]
    batch_id = pur1["lines"][0]["batch_id"]

    # Sell 8 units @ 25.00 with 10% discount + 10% exclusive GST
    # Net/unit = 22.50, GST/unit = 2.25, Total/unit = 24.75 -> Line total = 198.0000
    # COGS = 5*10 + 3*14 = 92.0000
    sale = client.post(
        "/api/v1/sales",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "sale_reference": "P71-ML-SALE1",
            "items": [
                {
                    "medicine_id": ids["med"],
                    "requested_quantity": "8.000",
                    "unit_price": "25.0000",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.0000",
                    "gst_rate": "10.00",
                    "tax_mode": "EXCLUSIVE",
                }
            ],
        },
    ).json()
    posted = client.post(
        f"/api/v1/sales/{sale['id']}/post",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
    ).json()
    assert Decimal(posted["total_cogs"]) == Decimal("92.0000")
    assert Decimal(posted["grand_total"]) == Decimal("198.0000")

    # Partial return of 4 units spans Lot 2 (3 @ 14 = 42) + Lot 1 (1 @ 10 = 10) -> COGS rev = 52
    # Refund = 4/8 of (180 net, 18 tax, 198 total) = (90.0000, 9.0000, 99.0000)
    ret = client.post(
        f"/api/v1/sales/{sale['id']}/returns",
        headers={"Authorization": f"Bearer {tokens[UserRole.MANAGER]}"},
        json={
            "return_reference": "P71-ML-RET1",
            "return_reason": "Partial multi-lot customer return",
            "lines": [
                {
                    "original_sale_line_id": posted["lines"][0]["id"],
                    "batch_id": batch_id,
                    "returned_quantity": "4.000",
                    "return_condition": ReturnCondition.SEALED_GOOD,
                }
            ],
        },
    )
    assert ret.status_code == 201, ret.text
    ret_data = ret.json()
    assert Decimal(ret_data["refund_subtotal"]) == Decimal("90.0000")
    assert Decimal(ret_data["refund_tax"]) == Decimal("9.0000")
    assert Decimal(ret_data["refund_total"]) == Decimal("99.0000")
    assert Decimal(ret_data["total_cogs_reversed"]) == Decimal("52.0000")
    assert len(ret_data["lines"][0]["return_allocations"]) == 2

    # Approve all 4 for resale -> restores Lot 2 (+3 -> 5) and Lot 1 (+1 -> 1)
    insp = client.post(
        f"/api/v1/returns/{ret_data['id']}/inspect",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "reason": "All 4 strips sealed and within expiry",
            "lines": [
                {
                    "sale_return_line_id": ret_data["lines"][0]["id"],
                    "classification": ReturnInspectionClassification.APPROVED_FOR_RESALE,
                }
            ],
        },
    )
    assert insp.status_code == 200

    with session_factory() as db:
        p1 = db.get(PurchaseLine, UUID(pline1_id))
        p2 = db.get(PurchaseLine, UUID(pline2_id))
        b = db.get(Batch, UUID(batch_id))
        assert p1 is not None and p2 is not None and b is not None
        assert p1.remaining_quantity == Decimal("1.000")
        assert p2.remaining_quantity == Decimal("5.000")
        assert b.sellable_quantity == Decimal("6.000")

    rec = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.AUDITOR]}"},
    )
    assert rec.status_code == 200
    assert rec.json()["is_consistent"] is True


def test_negative_adjustment_receipt_limit_and_isolated_receipt_mismatch(
    audit_env: tuple[TestClient, sessionmaker, Settings, dict[UserRole, str], dict[str, str]],
) -> None:
    """Negative adjustment rejects excess lot deduction; reconciliation detects receipt drift."""
    client, session_factory, _settings, tokens, ids = audit_env

    pur1 = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-NEG-PO1",
        inv="P71-NEG-INV1",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-NEG-B1",
        qty="3.000",
        cost="10.0000",
    )
    pur2 = _receive_po(
        client,
        tokens[UserRole.ADMIN],
        ref="P71-NEG-PO2",
        inv="P71-NEG-INV2",
        sup_id=ids["sup"],
        med_id=ids["med"],
        batch_number="P71-NEG-B1",
        qty="7.000",
        cost="12.0000",
    )
    pline1_id = pur1["lines"][0]["id"]
    batch_id = pur1["lines"][0]["batch_id"]

    # Negative adjustment explicitly targeting Lot 1 with -5 (> 3 remaining) MUST fail (422)
    adj_fail = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "P71-NEG-ADJ-FAIL",
            "medicine_id": ids["med"],
            "batch_id": batch_id,
            "purchase_line_id": pline1_id,
            "adjustment_type": AdjustmentType.DAMAGED,
            "quantity_change": "-5.000",
            "reason": "Exceeds Lot 1 remaining balance",
        },
    )
    assert adj_fail.status_code == 422
    assert adj_fail.json()["code"] == "INSUFFICIENT_RECEIPT_QUANTITY"

    # Deliberately corrupt ONLY purchase_line.remaining_quantity (3 -> 1) without touching batch
    with session_factory() as db:
        pl = db.get(PurchaseLine, UUID(pline1_id))
        assert pl is not None
        pl.remaining_quantity = Decimal("1.000")
        db.commit()

    # Reconciliation detects RECEIPT_BATCH_MISMATCH without auto-repairing
    rec = client.get(
        f"/api/v1/inventory/reconciliation/{batch_id}",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
    )
    assert rec.status_code == 200
    data = rec.json()
    assert data["is_consistent"] is False
    codes = {d["code"] for d in data["discrepancies"]}
    assert codes == {"RECEIPT_BATCH_MISMATCH"}

    # Verify inventory & receipt remained un-mutated after reconciliation
    with session_factory() as db:
        pl_after = db.get(PurchaseLine, UUID(pline1_id))
        b_after = db.get(Batch, UUID(batch_id))
        assert pl_after is not None and b_after is not None
        assert pl_after.remaining_quantity == Decimal("1.000")
        assert b_after.sellable_quantity == Decimal("10.000")

    # Trying a -10 negative adjustment when receipt lots only sum to 8 fails safely
    adj_over_lots = client.post(
        "/api/v1/inventory/adjustments",
        headers={"Authorization": f"Bearer {tokens[UserRole.ADMIN]}"},
        json={
            "adjustment_reference": "P71-NEG-OVERLOTS",
            "medicine_id": ids["med"],
            "batch_id": batch_id,
            "adjustment_type": AdjustmentType.MISSING,
            "quantity_change": "-10.000",
            "reason": "Attempt full deduction on mismatched lots",
        },
    )
    assert adj_over_lots.status_code == 422
    assert adj_over_lots.json()["code"] == "INSUFFICIENT_RECEIPT_QUANTITY"
    _ = pur2
