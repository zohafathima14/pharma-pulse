"""Unit tests for Pydantic v2 schema validation, Decimal precision, and exact dates."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from app.models.enums import DiscountType, ReturnCondition, UserRole
from app.schemas import (
    BatchCreate,
    BatchReadPublic,
    MedicineCreate,
    PharmacySettingsCreate,
    PurchaseLineCreate,
    SaleCreate,
    SaleReturnCreate,
    SupplierCreate,
    UserCreate,
    UserRead,
)
from pydantic import ValidationError


def test_exact_date_accepts_iso_and_rejects_month_year() -> None:
    """Expiry dates require exact YYYY-MM-DD and reject MM/YYYY or YYYY-MM."""
    valid = BatchCreate(
        medicine_id=uuid4(),
        batch_number="B-2027-01",
        expiry_date="2027-06-30",
        received_date="2026-12-13",
        sellable_quantity="10.000",
    )
    assert valid.expiry_date == date(2027, 6, 30)

    for bad_date in ("06/2027", "2027-06", "30-06-2027", "2027/06/30"):
        with pytest.raises(ValidationError, match="MM/YYYY"):
            BatchCreate(
                medicine_id=uuid4(),
                batch_number="B-BAD",
                expiry_date=bad_date,
                received_date="2026-12-13",
            )


def test_decimal_precision_and_float_rejection() -> None:
    """Decimal fields preserve exact scale and reject binary floats."""
    line = PurchaseLineCreate(
        medicine_id=uuid4(),
        batch_number="B-100",
        expiry_date="2027-12-31",
        received_quantity="12.500",
        unit_cost="145.2575",
        gst_rate="12.00",
        discount_type=DiscountType.PERCENTAGE,
        discount_value="5.0000",
    )
    assert line.received_quantity == Decimal("12.500")
    assert line.unit_cost == Decimal("145.2575")

    with pytest.raises(ValidationError, match="Floating-point"):
        PurchaseLineCreate(
            medicine_id=uuid4(),
            batch_number="B-100",
            expiry_date="2027-12-31",
            received_quantity=10.5,  # type: ignore[arg-type]
            unit_cost="10.0000",
        )

    with pytest.raises(ValidationError):
        PurchaseLineCreate(
            medicine_id=uuid4(),
            batch_number="B-100",
            expiry_date="2027-12-31",
            received_quantity="1.1234",  # > 3 decimal places
            unit_cost="10.0000",
        )


def test_negative_and_zero_quantity_validations() -> None:
    """Negative quantities are rejected; purchase/sale lines require positive quantity."""
    with pytest.raises(ValidationError):
        MedicineCreate(
            medicine_code="MED-001",
            name="Paracetamol",
            unit_of_measurement="strip",
            reorder_level="-1.000",
        )

    with pytest.raises(ValidationError):
        BatchCreate(
            medicine_id=uuid4(),
            batch_number="B-NEG",
            expiry_date="2027-01-01",
            received_date="2026-12-13",
            sellable_quantity="-0.001",
        )

    with pytest.raises(ValidationError):
        PurchaseLineCreate(
            medicine_id=uuid4(),
            batch_number="B-ZERO",
            expiry_date="2027-01-01",
            received_quantity="0.000",
            unit_cost="10.0000",
        )


def test_manufacturing_date_cannot_follow_expiry_date() -> None:
    """BatchCreate rejects manufacturing_date after expiry_date."""
    with pytest.raises(ValidationError, match="manufacturing_date"):
        BatchCreate(
            medicine_id=uuid4(),
            batch_number="B-DATES",
            manufacturing_date="2028-01-01",
            expiry_date="2027-01-01",
            received_date="2026-12-13",
        )


def test_supplier_gstin_and_settings_timezone_validation() -> None:
    """Supplier validates optional GSTIN; PharmacySettings validates IANA timezone."""
    supplier = SupplierCreate(name="MedSupply India", gstin="27aaacb1234c1z5")
    assert supplier.gstin == "27AAACB1234C1Z5"

    with pytest.raises(ValidationError, match="GSTIN"):
        SupplierCreate(name="Bad GSTIN", gstin="INVALID123")

    with pytest.raises(ValidationError, match="timezone"):
        PharmacySettingsCreate(pharmacy_name="Main", timezone="Mars/Olympus")

    with pytest.raises(ValidationError, match="expiry_critical_days"):
        PharmacySettingsCreate(
            pharmacy_name="Main",
            expiry_warning_days=30,
            expiry_critical_days=60,
        )


def test_user_and_batch_read_schemas_redact_internals() -> None:
    """UserRead omits password_hash and BatchReadPublic omits purchase_cost_reference."""
    user = UserCreate(
        username="  PharmacistOne ",
        full_name="Asha Rao",
        password="VeryStrongPassword2026!",
        role=UserRole.MANAGER,
    )
    assert user.username == "pharmacistone"
    assert "password_hash" not in UserRead.model_fields
    assert "purchase_cost_reference" not in BatchReadPublic.model_fields

    now = datetime.now(UTC)
    public_batch = BatchReadPublic(
        id=uuid4(),
        medicine_id=uuid4(),
        supplier_id=None,
        batch_number="B-1",
        manufacturing_date=None,
        expiry_date="2027-12-31",
        received_date="2026-12-13",
        sellable_quantity="5.000",
        quarantined_quantity="0.000",
        blocked_quantity="0.000",
        selling_price="25.0000",
        status="ACTIVE",
        block_reason=None,
        created_at=now,
        updated_at=now,
    )
    assert "purchase_cost_reference" not in public_batch.model_dump()


def test_sale_and_return_schemas_require_valid_lines() -> None:
    """SaleCreate and SaleReturnCreate enforce non-empty line lists and valid values."""
    sale = SaleCreate(
        sale_reference="SALE-001",
        items=[
            {
                "medicine_id": uuid4(),
                "requested_quantity": "2.000",
                "unit_price": "50.0000",
            }
        ],
    )
    assert len(sale.items) == 1

    ret = SaleReturnCreate(
        return_reference="RET-001",
        return_reason="Customer returned unopened box",
        lines=[
            {
                "batch_id": uuid4(),
                "returned_quantity": "1.000",
                "return_condition": ReturnCondition.UNOPENED_INTACT,
            }
        ],
    )
    assert len(ret.lines) == 1
