# Stock Intake, Same-Batch Costing & Pricing Rules

## 1. Atomic Stock Intake Invariants

When `POST /api/v1/purchases/{purchase_id}/receive` runs, all checks and writes execute inside one ACID database transaction:
1. **Purchase Status & Lines:** Purchase must be `DRAFT` and contain at least one line (`received_quantity > 0`).
2. **Active Masters:** Supplier and every line's Medicine must have `is_active = True`.
3. **Unit-Specific Quantity Validation (`app/domain/units.py`):**
   - Discrete units (`tablet`, `capsule`, `strip`, `bottle`, `vial`, `ampoule`, `box`, `pack`, `tube`, `sachet`, `piece`, `unit`) require integral `Decimal(12,3)` values unless `pharmacy_settings.allow_fractional_quantities = True`.
   - Continuous units (`ml`, `l`, `g`, `gm`, `kg`, `mg`, `mcg`) allow up to 3 decimal places.
4. **Expiry & Manufacturing Dates (`app/domain/expiry.py`):**
   - Exact `YYYY-MM-DD` date required (`MM/YYYY` rejected at schema validation).
   - `manufacturing_date <= expiry_date` enforced.
   - `expiry_date >= business_date` (evaluated dynamically in `pharmacy_settings.timezone`)—already-expired batches cannot be received into sellable stock.
5. **Sellable Bucket Only:** Purchase receipts increment **only** `batches.sellable_quantity` and append `StockLedger(transaction_type=PURCHASE_RECEIPT, inventory_bucket=SELLABLE)`. `quarantined_quantity` and `blocked_quantity` are untouched.
6. **Full Rollback on Any Error:** If line *N* fails validation or batch checks, all batches, stock updates, ledger entries, and audit events from lines `1..N-1` roll back completely.

---

## 2. Same-Batch Multi-Receipt Rules

The same `(medicine_id, batch_number)` may be received across multiple purchase invoices:
- **Canonical Batch:** `batches` maintains one row per `(medicine_id, batch_number)`. On PostgreSQL, `BatchRepository.lock_medicine()` locks parent medicine rows in sorted ID order to serialize new-batch creation without duplicate-key races.
- **Date Compatibility:**
  - If `batch.expiry_date != line.expiry_date` → rejected (`409 BATCH_EXPIRY_MISMATCH`).
  - If both `batch.manufacturing_date` and `line.manufacturing_date` are present and differ → rejected (`409 BATCH_MFG_DATE_MISMATCH`).
  - Blocked batches (`status == BLOCKED`) cannot accept sellable receipts (`409 BATCH_BLOCKED`).
- **Historical Cost Preservation:** Every receipt creates a separate immutable `purchase_lines` row storing its exact `unit_cost`. `batches.purchase_cost_reference` tracks only the latest receipt cost for reference; earlier `purchase_lines.unit_cost` records are never overwritten. Weighted average costing is intentionally **not** implemented.

---

## 3. Configurable Tax (GST) & Discount Assumptions (`app/domain/pricing.py`)

Because pharmacy-owner tax conventions remain pending final confirmation:
- **No Hardcoded GST Rates:** `gst_rate` defaults to `0.00` unless supplied per line.
- **Explicit Tax Preservation:** If the caller provides an explicit `tax_amount` from a supplier invoice, that exact `Decimal(12,4)` amount is preserved rather than recalculated.
- **Configurable Tax Mode:** When `tax_amount` is omitted, `tax_mode` (`EXCLUSIVE` or `INCLUSIVE`) governs calculation explicitly (defaulting to `EXCLUSIVE`: discount applied to `quantity * unit_cost` first, then GST computed on net taxable amount).
- **Discounts:** Supports `NONE`, `FLAT`, and `PERCENTAGE` (`0..100`) at both line and header levels using `ROUND_HALF_UP` `Decimal` math.

---

## 4. Unresolved Pharmacy-Owner Decisions

1. **Inventory Valuation / COGS Method:** Select between receipt-lot FIFO within a batch (`sale_allocations.purchase_line_id`), latest receipt reference cost, or explicit weighted average cost before Phase 6/8 reporting.
2. **Default Tax Mode (`EXCLUSIVE` vs. `INCLUSIVE`):** Confirm whether supplier purchase prices and retail selling prices default to tax-exclusive or tax-inclusive, and confirm discount-before-tax vs. discount-after-tax ordering.
3. **Opening/Expired Stock Intake Exception:** Confirm whether an authorized `ADMIN` workflow is needed later for recording pre-existing expired stock directly into `BLOCKED`/`WRITE_OFF` during initial migration (standard purchase intake blocks expired batches).
4. **Short/Over Delivery Policy:** Currently `PurchaseLine` supports separate `ordered_quantity` and `received_quantity` (defaulting `received_quantity = ordered_quantity`). Confirm whether receiving `received_quantity > ordered_quantity` should be allowed or require tolerance limits.
