# FEFO Across Batches & FIFO Within Batch Allocation

## 1. Two-Level Deterministic Allocation (`app/domain/fefo.py`)

### Level 1 — FEFO Across Batches
1. **Eligibility Filter:** Include a batch only when:
   - `batch.status == ACTIVE` (`BLOCKED` and `CLOSED` are excluded).
   - `batch.expiry_date >= business_date` (expired batches excluded dynamically via `pharmacy_settings.timezone`).
   - `batch.sellable_quantity > 0` (`quarantined_quantity` and `blocked_quantity` are never touched).
2. **Deterministic Sort:** Sort eligible batches by:
   `(expiry_date ASC, received_date ASC, batch_id ASC)`.
3. **Authorized Override:** Permitted users (`ADMIN`, `MANAGER` holding `sales:override_fefo`) may select an explicit eligible `override_batch_id` with a mandatory `override_reason`; `STAFF` receives `403 PermissionDeniedError`.

### Level 2 — FIFO Within Each Batch (Receipt-Lot Consumption)
Because a single `(medicine_id, batch_number)` batch may arrive across multiple `PurchaseLine` receipts at different `unit_cost` values:
- Each `PurchaseLine` tracks its own `remaining_quantity` (`0 <= remaining_quantity <= received_quantity`).
- When a batch supplies `Q` units to a sale, candidate receipt lots (`Purchase.status == RECEIVED` and `PurchaseLine.remaining_quantity > 0`) are sorted strictly FIFO by:
  `(Purchase.received_at ASC, PurchaseLine.created_at ASC, PurchaseLine.id ASC)`.
- Each consumed slice creates a `SaleAllocation` row linking `(sale_line_id, batch_id, purchase_line_id)` with the exact `unit_cost_reference` and `line_cogs`.
- Unique constraint `uq_sale_allocations_line_batch_lot` on `(sale_line_id, batch_id, purchase_line_id)` allows one `SaleLine` to span multiple batches *and* multiple receipt lots within the same batch.
- If `PurchaseLine` receipt lots cannot cover `Q`, posting fails (`409 RECEIPT_LOT_MISMATCH`) rather than guessing an arbitrary batch cost.

### Worked Example (FIFO Within One Batch)
Suppose Batch `B-101` received:
- **Receipt 1:** `50` units at `₹10` each (`remaining_quantity = 50`)
- **Receipt 2:** `30` units at `₹12` each (`remaining_quantity = 30`)
- Total batch `sellable_quantity = 80` units.

When a sale consumes `60` units of `B-101`:
1. Consume `50` units from **Receipt 1** (`50 × ₹10 = ₹500`, leaving `0` on Receipt 1).
2. Consume `10` units from **Receipt 2** (`10 × ₹12 = ₹120`, leaving `20` on Receipt 2).
3. Batch `sellable_quantity` becomes `20` (`= 0 + 20`), and `COGS = ₹500 + ₹120 = ₹620`.

---

## 2. Concurrency & Known SQLite Limitations

- **SQLite (Primary College MVP DB):** `transaction_scope` starts `BEGIN IMMEDIATE`, serializing concurrent writers cleanly on a single machine with `busy_timeout=5000`. Under heavy parallel traffic, SQLite locks at database level rather than row level.
- **PostgreSQL (Future Production Direction):** `SalesService.post_sale` locks `Medicine` rows in ascending `str(medicine_id)` order, then locks candidate `Batch` rows (`FOR UPDATE`) and `PurchaseLine` rows (`FOR UPDATE OF purchase_lines`). PostgreSQL-specific `FOR UPDATE` behavior is **not** verified in this SQLite-only local environment.
