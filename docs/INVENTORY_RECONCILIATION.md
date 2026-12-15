# Inventory Reconciliation Specification

## 1. Purpose & Non-Mutation Guarantee

`ReconciliationService` verifies end-to-end consistency across:
1. Stored `Batch` buckets (`sellable_quantity`, `quarantined_quantity`, `blocked_quantity`)
2. Remaining `PurchaseLine.remaining_quantity` balances on `RECEIVED` purchases
3. Append-only `StockLedger` entries and chronological running sums
4. Originating business documents (`Purchase`, `Sale`, `SaleReturn`, `SupplierReturn`, `StockAdjustment`)

> **Important:** Reconciliation is strictly **read-only against inventory**. It never auto-repairs `batches`, `purchase_lines`, or `stock_ledger`. Any discrepancy must be resolved separately via authorized audit review and `POST /api/v1/inventory/adjustments`.

---

## 2. Discrepancy Checks Performed

| Discrepancy Code | Condition Detected |
|---|---|
| `NEGATIVE_BATCH_BALANCE` | Stored `sellable_quantity`, `quarantined_quantity`, or `blocked_quantity` `< 0` |
| `NEGATIVE_RECEIPT_BALANCE` | `PurchaseLine.remaining_quantity < 0` |
| `RECEIPT_EXCEEDS_RECEIVED` | `PurchaseLine.remaining_quantity > received_quantity` |
| `NON_RECEIVED_RECEIPT_HAS_BALANCE` | `Purchase` is not `RECEIVED` while `remaining_quantity != 0` |
| `LEDGER_SELLABLE_MISMATCH` | `batch.sellable_quantity != SUM(stock_ledger.quantity_change WHERE bucket='SELLABLE')` |
| `LEDGER_QUARANTINED_MISMATCH` | `batch.quarantined_quantity != SUM(stock_ledger.quantity_change WHERE bucket='QUARANTINED')` |
| `LEDGER_BLOCKED_MISMATCH` | `batch.blocked_quantity != SUM(stock_ledger.quantity_change WHERE bucket='BLOCKED')` |
| `RECEIPT_BATCH_MISMATCH` | `SUM(eligible PurchaseLine.remaining_quantity) != batch.sellable_quantity - SUM(unlinked_lot_quantity_delta)` |
| `INVALID_MOVEMENT_SEQUENCE` | Chronological running bucket sum drops `< 0` or `bucket_balance_after` disagrees with running sum |
| `MISSING_LEDGER_REFERENCE` | `StockLedger.reference_id` points to a non-existent source document |
| `DUPLICATE_OR_MISMATCHED_LEDGER_REFERENCE` | Aggregate ledger movement for `(reference_type, reference_id, transaction_type, bucket)` differs from document quantity |

---

## 3. Reconciliation APIs & RBAC Projection

| Endpoint | Roles & Output |
|---|---|
| `GET /api/v1/inventory/reconciliation` | Global report across all batches |
| `GET /api/v1/inventory/reconciliation/{batch_id}` | Single-batch report (`404` if unknown) |

- **`ADMIN` & `AUDITOR`:** Receive `InventoryReconciliationReportRead` / `BatchReconciliationRead`, including `receipt_value_remaining` and `total_receipt_value_remaining` financial valuation.
- **`MANAGER`:** Receives operational report (`InventoryReconciliationReportOperationalRead` / `BatchReconciliationOperationalRead`), omitting purchase cost valuation totals.
- **`STAFF`:** Denied with `403 PERMISSION_DENIED` (`reconciliation:run` required).

Each run appends an audit record (`RECONCILIATION_CHECKED` when consistent, `RECONCILIATION_MISMATCH` when `discrepancy_count > 0`).
