# Pricing, GST, COGS & Gross Profit Rules

## 1. Decimal Precision & Rounding

- **Quantities:** `NUMERIC(12, 3)` (`Decimal` up to 3 decimal places, validated against discrete vs. continuous `unit_of_measurement`).
- **Currency & Costs:** `NUMERIC(12, 4)` (`Decimal` quantized to `0.0001` via `ROUND_HALF_UP`).
- **GST Rates:** `NUMERIC(5, 2)` in `[0.00, 100.00]`.
- Binary `float` inputs are rejected by Pydantic validators (`app/schemas/validators.py`).

---

## 2. Financial Definitions (`app/domain/pricing.py`)

The system explicitly distinguishes all six accounting dimensions on `Sale`:

| Metric | Field | Definition |
|---|---|---|
| **Gross Sales** | `gross_sales` | Sum of `requested_quantity * unit_price` across all lines before discounts |
| **Discounts** | `discount_amount` | Sum of line-level discounts (`NONE`, `FLAT`, `PERCENTAGE`) plus header-level discount |
| **Tax (GST Liability)** | `tax_amount` | Preserved `explicit_tax_amount` or GST computed per `tax_mode` (`EXCLUSIVE` / `INCLUSIVE`) |
| **Net Sales Revenue** | `revenue_excl_tax` | Net customer revenue excluding indirect GST liability (`grand_total - tax_amount`) |
| **COGS** | `total_cogs` | Sum of `SaleAllocation.allocated_quantity * PurchaseLine.unit_cost` across consumed FIFO lots |
| **Gross Profit** | `gross_profit` | `revenue_excl_tax - total_cogs` *(never labeled as net profit)* |

- **Header Discount Rule:** If a header-level discount is applied, `tax_amount` and `revenue_excl_tax` are scaled proportionally so `revenue_excl_tax + tax_amount == grand_total`.
- **Example:** 60 units sold at ₹15/unit (12% exclusive GST, ₹0 discount) with FIFO COGS of ₹620 (`50×₹10 + 10×₹12`):
  - `gross_sales = ₹900.0000`, `discount_amount = ₹0.0000`, `revenue_excl_tax = ₹900.0000`, `tax_amount = ₹108.0000`, `grand_total = ₹1008.0000`, `total_cogs = ₹620.0000`, `gross_profit = ₹280.0000`.

---

## 3. Unresolved Pharmacy-Owner Decisions

1. **Default Tax Mode (`EXCLUSIVE` vs. `INCLUSIVE` MRP):** Currently configurable per `SaleLine` (`tax_mode`, defaulting to `EXCLUSIVE`). Confirm whether Indian retail MRP billing should default to `INCLUSIVE` at pharmacy settings level.
2. **Header Discount Tax Treatment:** Currently a header-level discount scales `revenue_excl_tax` and `tax_amount` proportionally so `revenue_excl_tax + tax_amount == grand_total`. Confirm whether GST jurisdictions require credit-note / line-level tax adjustment instead of header proportional allocation.
3. **Purchase Line Cost Basis for COGS (Pre-Tax vs. Tax-Inclusive Cost):** Currently `PurchaseLine.unit_cost` is used directly for `COGS`. Confirm whether input GST credit applies (use pre-tax `unit_cost`) or non-GST-registered pharmacies capitalize GST into inventory cost.
4. **Return Restock Lot Attribution (Next Phase):** When Phase 7/Returns approves restocking returned units back into `SELLABLE`, define which `PurchaseLine.remaining_quantity` lot receives the returned units (original `SaleAllocation.purchase_line_id` FIFO restoration is recommended).
