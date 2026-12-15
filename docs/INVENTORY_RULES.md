# Inventory Rules, Costing & Unresolved Decisions

## 1. Three-Bucket Physical Inventory Model

Every batch tracks stock across three mutually exclusive `NUMERIC(12, 3)` buckets:

$$\text{Total Physical Stock} = \text{sellable\_quantity} + \text{quarantined\_quantity} + \text{blocked\_quantity}$$

| Bucket | Meaning | Eligible for FEFO Sale? |
|---|---|---|
| **`SELLABLE`** | Active, inspected stock available for dispensing | **Yes** (if `status == ACTIVE` and `expiry_date >= business_date`) |
| **`QUARANTINED`** | Returned items awaiting manager inspection (`PENDING_INSPECTION`) | **Never** |
| **`BLOCKED`** | Recalled, damaged, or admin-held stock (`BATCH_BLOCK`) | **Never** |

**Non-Negotiable Invariants:**
1. No bucket may ever become negative (`CHECK >= 0`).
2. Every bucket change must append a `StockLedger` entry (`quantity_change != 0`) inside the same database transaction.
3. For every `(batch_id, inventory_bucket)`, $\sum \text{stock\_ledger.quantity\_change}$ must equal the corresponding batch bucket snapshot.

---

## 2. Dynamic Expiry Rules

- **Exact Dates Only:** `expiry_date` is stored as a calendar `DATE`. Input schemas strictly require `YYYY-MM-DD` and **reject `MM/YYYY`** or ambiguous date strings.
- **Timezone-Aware Business Date:** Computed dynamically on the server from UTC `now` using `pharmacy_settings.timezone` (e.g., `Asia/Kolkata`).
- **Settings:** `pharmacy_settings` configures `expiry_urgent_days` (default `7`), `expiry_critical_days` (default `30`, warning cutoff), and `expiry_warning_days` (default `90`, upcoming cutoff), enforced centrally in `app/domain/expiry.py`.
- **Expired Definition:** A batch is expired **if and only if**:
  $$\text{expiry\_date} < \text{business\_date}$$
  - On `expiry_date == business_date`, the batch is **not yet expired** (can still be sold on that day under the approved policy).
  - Starting at `00:00:00` on `expiry_date + 1 day` in the pharmacy's timezone, the batch is expired immediately without waiting for any background job.

---

## 3. Same-Batch Multi-Receipt Purchase Costs

The same `(medicine_id, batch_number)` may be received across multiple supplier purchases (e.g., two deliveries of Batch `AMX-01` at `50.0000` and `55.0000`):
- **Single Canonical Batch Row:** `batches` enforces `UNIQUE(medicine_id, batch_number)` so FEFO and physical bucket balances stay unified per batch.
- **Historical Receipt Preservation:** Each receipt creates its own immutable `purchase_lines` row storing that delivery's exact `unit_cost`, `gst_rate`, and `discount` details. **Historical `purchase_lines.unit_cost` values are never overwritten.**
- **Reference Cost Only:** `batches.purchase_cost_reference` is strictly an informational reference (e.g., latest receipt cost) and is not authoritative for historical COGS or tax accounting.
- **No Silent Weighted Average Costing:** Weighted average costing is **not** implemented automatically.

### Proposed Inventory Valuation Strategy (Pending Final Sign-Off Before Phase 4/5 Reporting)
Before implementing stock valuation and gross-margin reports, select one deterministic valuation method:
1. **Option A — Specific Receipt Lot Consumption (FIFO within Batch):** Consume `purchase_lines` in chronological `purchase_date`/`created_at` order for a batch and link `sale_allocations.purchase_line_id` to the exact receipt lot.
2. **Option B — Latest Receipt Reference Cost:** Value remaining on-hand stock at `batches.purchase_cost_reference`, while purchase reports use exact `purchase_lines.unit_cost`.
3. **Option C — Explicit Weighted Average Cost (WAC):** Compute moving average unit cost on receipt into a dedicated valuation ledger column.

---

## 4. Tax (GST) & Discount Rules

- Configured on both header and line levels (`purchases`, `purchase_lines`, `sales`, `sale_lines`):
  - `gst_rate`: `NUMERIC(5, 2)` in `[0.00, 100.00]`, plus `pharmacy_settings.default_gst_rate`.
  - `discount_type`: `NONE`, `FLAT`, or `PERCENTAGE` (`discount_value` validated `<= 100` for `PERCENTAGE`, `== 0` for `NONE`).
- All calculations must use `Python Decimal` and `NUMERIC(12, 4)` without binary floats.

---

## 5. Unresolved Pharmacy-Owner Decisions

The following operational rules must be confirmed with the pharmacy owner before implementing Phase 3+ service logic:

1. **Inventory Valuation & COGS Method (Implemented in Phase 6/7):** Option A — Specific Receipt Lot Consumption (FIFO within Batch via `PurchaseLine.remaining_quantity` and `SaleAllocation.purchase_line_id`) is implemented for COGS, customer return COGS reversal (`SaleReturnAllocation`), and supplier returns. Confirm whether any end-of-year reporting requires secondary LIFO/WAC disclosures.
2. **Unit-Specific Fractional Quantity Validation:** Discrete units (`tablet`, `strip`, `bottle`, etc.) enforce integer quantities when `pharmacy_settings.allow_fractional_quantities = false`. Confirm exception handling for partial-strip returns.
3. **Same-Batch Mismatched Expiry Guard:** Mismatched `expiry_date` values on existing `(medicine_id, batch_number)` remain strictly rejected (`409 Conflict`).
4. **GST Calculation Basis & Refund Credit Notes:** Both `EXCLUSIVE` and `INCLUSIVE` GST modes are supported. Confirm GST credit-note filing rules and statutory cut-off windows for customer sales returns and supplier returns (`POST /purchases/{id}/returns`).
5. **Damaged Return Disposition (`DAMAGED` vs `DISPOSED`):** Phase 7 moves `DAMAGED` inspection stock into `BLOCKED` (retained physically off-sale) and removes `DISPOSED` from `QUARANTINED`. Confirm physical destruction approval sign-off procedures and write-off accounting treatment.
6. **Positive Inventory Surplus Tax/Cost Accounting:** Confirm accounting valuation treatment for `PHYSICAL_COUNT_DISCREPANCY` positive surplus exceeding original purchase `received_quantity` (`unlinked_lot_quantity_delta`).
7. **MANAGER Audit & Reconciliation Scope:** `ADMIN` and `AUDITOR` have full audit and financial reconciliation valuation visibility; `MANAGER` receives operational audit and operational reconciliation views.
