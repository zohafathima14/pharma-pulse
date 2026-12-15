"""Decimal-safe configurable GST and discount calculations."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from app.core.exceptions import DomainValidationError
from app.models.enums import DiscountType

_MONEY_QUANT = Decimal("0.0001")
_HUNDRED = Decimal("100")


class TaxCalculationMode(StrEnum):
    """Explicit GST calculation modes avoiding silent inclusive/exclusive assumptions."""

    EXCLUSIVE = "EXCLUSIVE"
    INCLUSIVE = "INCLUSIVE"


@dataclass(frozen=True, slots=True)
class LineAmountBreakdown:
    """Computed Decimal monetary breakdown for a purchase or sale line."""

    gross_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal
    line_total: Decimal


@dataclass(frozen=True, slots=True)
class HeaderTotalsBreakdown:
    """Computed Decimal header totals."""

    subtotal: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal


@dataclass(frozen=True, slots=True)
class SaleFinancialsBreakdown:
    """Computed Decimal financial metrics distinguishing revenue, GST, COGS, and gross profit."""

    subtotal: Decimal
    revenue_excl_tax: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    grand_total: Decimal
    total_cogs: Decimal
    gross_profit: Decimal


def quantize_money(value: Decimal) -> Decimal:
    """Round monetary Decimal to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def compute_discount_amount(
    base_amount: Decimal,
    discount_type: DiscountType,
    discount_value: Decimal,
) -> Decimal:
    """Calculate flat or percentage discount without exceeding base_amount."""
    if discount_value < Decimal("0"):
        raise DomainValidationError("Discount value cannot be negative.")

    if discount_type == DiscountType.NONE:
        if discount_value != Decimal("0"):
            raise DomainValidationError("Discount value must be 0 when discount_type is NONE.")
        return Decimal("0.0000")

    if discount_type == DiscountType.FLAT:
        if discount_value > base_amount:
            raise DomainValidationError("Flat discount cannot exceed gross line/invoice amount.")
        return quantize_money(discount_value)

    if discount_type == DiscountType.PERCENTAGE:
        if discount_value > _HUNDRED:
            raise DomainValidationError("Percentage discount cannot exceed 100.")
        return quantize_money(base_amount * discount_value / _HUNDRED)

    raise DomainValidationError(f"Unsupported discount_type: {discount_type}")


def calculate_line_amounts(
    *,
    quantity: Decimal,
    unit_cost: Decimal,
    discount_type: DiscountType = DiscountType.NONE,
    discount_value: Decimal = Decimal("0.0000"),
    gst_rate: Decimal = Decimal("0.00"),
    explicit_tax_amount: Decimal | None = None,
    tax_mode: TaxCalculationMode = TaxCalculationMode.EXCLUSIVE,
) -> LineAmountBreakdown:
    """Compute line discount, GST tax, and total using exact Decimal arithmetic."""
    if quantity <= Decimal("0"):
        raise DomainValidationError("Line quantity must be positive.")
    if unit_cost < Decimal("0"):
        raise DomainValidationError("Unit cost cannot be negative.")
    if gst_rate < Decimal("0") or gst_rate > _HUNDRED:
        raise DomainValidationError("GST rate must be between 0 and 100.")

    gross = quantize_money(quantity * unit_cost)
    discount_amount = compute_discount_amount(gross, discount_type, discount_value)
    net_after_discount = quantize_money(gross - discount_amount)

    if explicit_tax_amount is not None:
        if explicit_tax_amount < Decimal("0"):
            raise DomainValidationError("Explicit tax amount cannot be negative.")
        tax_amount = quantize_money(explicit_tax_amount)
        if tax_mode == TaxCalculationMode.INCLUSIVE:
            taxable_amount = quantize_money(max(Decimal("0.0000"), net_after_discount - tax_amount))
            line_total = net_after_discount
        else:
            taxable_amount = net_after_discount
            line_total = quantize_money(net_after_discount + tax_amount)
    elif tax_mode == TaxCalculationMode.INCLUSIVE:
        if gst_rate == Decimal("0"):
            tax_amount = Decimal("0.0000")
            taxable_amount = net_after_discount
        else:
            divisor = Decimal("1") + (gst_rate / _HUNDRED)
            taxable_amount = quantize_money(net_after_discount / divisor)
            tax_amount = quantize_money(net_after_discount - taxable_amount)
        line_total = net_after_discount
    else:
        taxable_amount = net_after_discount
        tax_amount = quantize_money(taxable_amount * gst_rate / _HUNDRED)
        line_total = quantize_money(taxable_amount + tax_amount)

    return LineAmountBreakdown(
        gross_amount=gross,
        discount_amount=discount_amount,
        taxable_amount=taxable_amount,
        tax_amount=tax_amount,
        line_total=line_total,
    )


def calculate_header_totals(
    *,
    line_totals: list[Decimal],
    line_taxes: list[Decimal],
    line_discounts: list[Decimal],
    header_discount_type: DiscountType = DiscountType.NONE,
    header_discount_value: Decimal = Decimal("0.0000"),
) -> HeaderTotalsBreakdown:
    """Aggregate line totals and apply optional header-level discount."""
    sum_line_totals = quantize_money(sum(line_totals, Decimal("0.0000")))
    sum_tax = quantize_money(sum(line_taxes, Decimal("0.0000")))
    sum_line_discounts = quantize_money(sum(line_discounts, Decimal("0.0000")))

    # Subtotal represents pre-tax line sum (line_total - line_tax)
    subtotal = quantize_money(sum_line_totals - sum_tax)
    header_discount = compute_discount_amount(
        sum_line_totals, header_discount_type, header_discount_value
    )
    total_discount = quantize_money(sum_line_discounts + header_discount)
    grand_total = quantize_money(sum_line_totals - header_discount)

    return HeaderTotalsBreakdown(
        subtotal=subtotal,
        tax_amount=sum_tax,
        discount_amount=total_discount,
        total_amount=grand_total,
    )


def calculate_sale_financials(
    *,
    line_totals: list[Decimal],
    line_taxes: list[Decimal],
    line_discounts: list[Decimal],
    header_discount_type: DiscountType = DiscountType.NONE,
    header_discount_value: Decimal = Decimal("0.0000"),
    total_cogs: Decimal = Decimal("0.0000"),
) -> SaleFinancialsBreakdown:
    """Compute revenue excluding GST, GST liability, discounts, COGS, and gross profit."""
    sum_line_totals = quantize_money(sum(line_totals, Decimal("0.0000")))
    sum_line_taxes = quantize_money(sum(line_taxes, Decimal("0.0000")))
    sum_line_discounts = quantize_money(sum(line_discounts, Decimal("0.0000")))

    subtotal = quantize_money(sum_line_totals - sum_line_taxes)
    header_discount = compute_discount_amount(
        sum_line_totals, header_discount_type, header_discount_value
    )
    total_discount = quantize_money(sum_line_discounts + header_discount)
    grand_total = quantize_money(sum_line_totals - header_discount)

    if header_discount == Decimal("0.0000") or sum_line_totals == Decimal("0.0000"):
        tax_amount = sum_line_taxes
        revenue_excl_tax = subtotal
    else:
        # Proportionally adjust GST and net revenue so revenue_excl_tax + tax_amount == grand_total
        tax_amount = quantize_money(sum_line_taxes * grand_total / sum_line_totals)
        revenue_excl_tax = quantize_money(grand_total - tax_amount)

    cogs_q = quantize_money(total_cogs)
    gross_profit = quantize_money(revenue_excl_tax - cogs_q)

    return SaleFinancialsBreakdown(
        subtotal=subtotal,
        revenue_excl_tax=revenue_excl_tax,
        tax_amount=tax_amount,
        discount_amount=total_discount,
        grand_total=grand_total,
        total_cogs=cogs_q,
        gross_profit=gross_profit,
    )
