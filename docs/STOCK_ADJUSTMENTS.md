# Manual Stock Adjustments & Write-Offs

## 1. Overview

Authorized inventory adjustments record physical count variances, shrinkage, damage, expiry disposal, and data-entry corrections through `StockAdjustment` + `StockLedgerService` inside a single atomic transaction. Direct edits to `batches` or `stock_ledger` are prohibited.

---

## 2. Supported Adjustment Types & Rules

| Adjustment Type (`AdjustmentType`) | Default Direction | Ledger `transaction_type` | Notes |
|---|---|---|---|
| `DAMAGED` | Negative only (or `SELLABLE`/`QUARANTINED -> BLOCKED` transfer) | `DAMAGE` | Rejects positive `quantity_change`. |
| `EXPIRED` | Negative only (or `-> BLOCKED` transfer) | `WRITE_OFF` | Rejects positive `quantity_change`. |
| `MISSING` | Negative only | `WRITE_OFF` | Rejects positive `quantity_change`. |
| `PHYSICAL_COUNT_DISCREPANCY` | Positive or Negative | `ADJUSTMENT` | Positive requires `source_classification`. |
| `INCORRECT_RECORD` | Positive or Negative | `ADJUSTMENT` | Positive requires `source_classification`. |
| `APPROVED_CORRECTION` | Positive or Negative | `ADJUSTMENT` | Positive requires `source_classification`. |

### Mandatory Validation Rules
1. **Non-Negative Guard:** No bucket (`SELLABLE`, `QUARANTINED`, `BLOCKED`) may ever drop below `0.000` (`422 INSUFFICIENT_STOCK`).
2. **Positive Adjustment Source Classification:** Any positive `quantity_change > 0` requires an explicit `source_classification` (`PHYSICAL_COUNT_SURPLUS`, `DATA_ENTRY_CORRECTION`, `UNBILLED_BONUS`, `RECONCILIATION_REPAIR`, `OTHER`) and rejects loss-only classifications.
3. **Bucket Transfers (`target_bucket`):** When transferring stock (e.g., `DAMAGED` from `SELLABLE` to `BLOCKED`), `quantity_change` must be negative on `inventory_bucket`, and `StockLedgerService` appends two paired immutable ledger rows (`-qty` on source bucket, `+qty` on target bucket).
4. **Receipt-Lot Synchronization (`unlinked_lot_quantity_delta`):**
   - Negative `SELLABLE` adjustments consume any prior positive unlinked surplus first, then deduct remaining units from eligible `PurchaseLine.remaining_quantity` lots in FIFO order (or from an explicit `purchase_line_id` if provided).
   - Positive `SELLABLE` adjustments restore available headroom (`received_quantity - remaining_quantity`) on `PurchaseLine` lots first; any overage above total received quantity is recorded in `stock_adjustments.unlinked_lot_quantity_delta` so reconciliation stays accurate without violating `remaining_quantity <= received_quantity`.

---

## 3. API Endpoints & RBAC

| Method & Path | Permission | Allowed Roles |
|---|---|---|
| `POST /api/v1/inventory/adjustments` | `stock:adjust` | `ADMIN`, `MANAGER` *(supports `Idempotency-Key`)* |
| `GET /api/v1/inventory/adjustments` | `stock:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` *(paginated, filtered)* |
| `GET /api/v1/inventory/adjustments/{adjustment_id}` | `stock:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` |

Every adjustment captures `previous_quantity`, `new_quantity`, `reason`, `performed_by`, `reference_note`, and an `AuditEvent` (`DAMAGE`, `WRITE_OFF`, or `STOCK_ADJUSTMENT`).
