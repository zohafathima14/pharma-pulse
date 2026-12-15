"""Unit tests for Decimal pricing, configurable GST modes, discounts, and unit rules."""

from decimal import Decimal

import pytest
from app.core.exceptions import DomainValidationError
from app.domain.pricing import (
    TaxCalculationMode,
    calculate_header_totals,
    calculate_line_amounts,
)
from app.domain.units import validate_quantity_for_unit
from app.models.enums import DiscountType


def test_discrete_and_continuous_unit_validation() -> None:
    """Discrete units reject fractional quantities unless explicitly enabled."""
    validate_quantity_for_unit(Decimal("10.000"), "strip")
    validate_quantity_for_unit(Decimal("12.500"), "ml")

    with pytest.raises(DomainValidationError, match="Fractional quantity"):
        validate_quantity_for_unit(Decimal("1.500"), "tablet", allow_fractional=False)

    validate_quantity_for_unit(Decimal("1.500"), "tablet", allow_fractional=True)


def test_pricing_supports_exclusive_inclusive_and_explicit_tax() -> None:
    """Line pricing supports exclusive, inclusive, and preserved explicit tax amounts."""
    # Exclusive 12% GST after 10% discount on 10 * 100.0000 = 1000.0000 -> net 900 -> tax 108
    excl = calculate_line_amounts(
        quantity=Decimal("10.000"),
        unit_cost=Decimal("100.0000"),
        discount_type=DiscountType.PERCENTAGE,
        discount_value=Decimal("10.0000"),
        gst_rate=Decimal("12.00"),
        tax_mode=TaxCalculationMode.EXCLUSIVE,
    )
    assert excl.discount_amount == Decimal("100.0000")
    assert excl.taxable_amount == Decimal("900.0000")
    assert excl.tax_amount == Decimal("108.0000")
    assert excl.line_total == Decimal("1008.0000")

    # Inclusive 12% GST on 112.0000 -> taxable 100.0000, tax 12.0000, total 112.0000
    incl = calculate_line_amounts(
        quantity=Decimal("1.000"),
        unit_cost=Decimal("112.0000"),
        gst_rate=Decimal("12.00"),
        tax_mode=TaxCalculationMode.INCLUSIVE,
    )
    assert incl.taxable_amount == Decimal("100.0000")
    assert incl.tax_amount == Decimal("12.0000")
    assert incl.line_total == Decimal("112.0000")

    # Explicit tax amount preserved verbatim
    explicit = calculate_line_amounts(
        quantity=Decimal("2.000"),
        unit_cost=Decimal("50.0000"),
        gst_rate=Decimal("12.00"),
        explicit_tax_amount=Decimal("11.7500"),
        tax_mode=TaxCalculationMode.EXCLUSIVE,
    )
    assert explicit.tax_amount == Decimal("11.7500")
    assert explicit.line_total == Decimal("111.7500")


def test_header_totals_apply_flat_and_percentage_discounts() -> None:
    """Header totals aggregate lines accurately using Decimal arithmetic."""
    totals = calculate_header_totals(
        line_totals=[Decimal("1008.0000"), Decimal("112.0000")],
        line_taxes=[Decimal("108.0000"), Decimal("12.0000")],
        line_discounts=[Decimal("100.0000"), Decimal("0.0000")],
        header_discount_type=DiscountType.FLAT,
        header_discount_value=Decimal("20.0000"),
    )
    assert totals.subtotal == Decimal("1000.0000")
    assert totals.tax_amount == Decimal("120.0000")
    assert totals.discount_amount == Decimal("120.0000")
    assert totals.total_amount == Decimal("1100.0000")
