# Domain Model Specification

This document defines the Phase 2 core domain entities, bounded responsibilities, and enumerations implemented under `app/models/` and validated by `app/schemas/`.

---

## 1. Core Domain Entities

| Entity | Table | Purpose |
|---|---|---|
| **Medicine** | `medicines` | Catalogue master (`medicine_code`, `name`, `generic_name`, `brand`, `manufacturer`, `category`, `dosage_form`, `strength`, `unit_of_measurement`, `barcode`, `reorder_level`, `target_stock`, `is_active`). |
| **Supplier** | `suppliers` | Vendor master (`name`, `contact_person`, `phone`, `email`, `address`, `gstin`, `is_active`). |
| **Batch** | `batches` | Unique `(medicine_id, batch_number)` lot with exact `expiry_date`, optional `manufacturing_date`, `received_date`, three independent quantity buckets (`sellable_quantity`, `quarantined_quantity`, `blocked_quantity`), `purchase_cost_reference`, `selling_price`, and operational `status`. |
| **StockLedger** | `stock_ledger` | Immutable append-only movement record per `(medicine_id, batch_id, inventory_bucket)` referencing the originating document (`reference_type`, `reference_id`), `performed_by`, and `reason`. |
| **Purchase / PurchaseLine** | `purchases`, `purchase_lines` | Supplier invoice header (`supplier_snapshot`, `invoice_reference`, GST/discount totals) and receipt lines preserving each delivery's exact historical `unit_cost`. |
| **Sale / SaleLine / SaleAllocation** | `sales`, `sale_lines`, `sale_allocations` | Customer sale header, medicine-level requested lines (`requested_quantity`, price, GST, discount), and batch-level FEFO (or authorized override) allocations splitting a sale line across 1..N batches. |
| **SaleReturn / SaleReturnLine** | `sale_returns`, `sale_return_lines` | Customer return header and batch-level lines tracking `returned_quantity`, `quarantined_quantity`, `approved_quantity`, `disposed_quantity`, `return_condition`, and manager `inspection_status`. |

---

## 2. Supporting Entities

All supporting entities are explicitly justified by `architecture-review/DATABASE_DESIGN_REVIEW.md` and `SECURITY_REVIEW.md`:
- **`User` (`users`):** Required by foreign keys (`created_by`, `performed_by`, `processed_by`, `approved_by`, `updated_by`, `actor_user_id`) and RBAC roles (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`).
- **`RefreshToken` (`refresh_tokens`):** Stores SHA-256 hashes of rotating refresh tokens bound to `users.id`.
- **`PharmacySettings` (`pharmacy_settings`):** Persists pharmacy timezone, expiry warning/critical day thresholds, default GST rate, and fractional-quantity policy.
- **`AuditEvent` (`audit_events`):** Immutable append-only audit log for security and sensitive inventory actions.
- **`IdempotencyRecord` (`idempotency_records`):** Stores scoped `(actor_user_id, endpoint, idempotency_key)` request hashes and cached responses for safe write retries.

---

## 3. Domain Enumerations (`app/models/enums.py`)

- `UserRole`: `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`
- `BatchStatus`: `ACTIVE`, `BLOCKED`, `CLOSED` *(Note: `EXPIRED` is evaluated dynamically, not stored as a source-of-truth status.)*
- `DiscountType`: `NONE`, `FLAT`, `PERCENTAGE`
- `PurchaseStatus` / `SaleStatus`: `DRAFT`, `POSTED`, `REVERSED`
- `InventoryBucket`: `SELLABLE`, `QUARANTINED`, `BLOCKED`
- `LedgerTransactionType`: `PURCHASE_RECEIPT`, `SALE`, `SALE_REVERSAL`, `RETURN_TO_QUARANTINE`, `RETURN_RESTOCK`, `RETURN_DISPOSAL`, `BATCH_BLOCK`, `BATCH_UNBLOCK`, `ADJUSTMENT`, `DAMAGE`, `WRITE_OFF`
- `LedgerReferenceType`: `PURCHASE`, `SALE`, `SALE_RETURN`, `ADJUSTMENT`, `BATCH_ACTION`
- `ReturnApprovalStatus`: `PENDING_INSPECTION`, `PARTIALLY_APPROVED`, `APPROVED_RESTOCK`, `APPROVED_DISPOSAL`, `REJECTED`
- `ReturnCondition`: `UNOPENED_INTACT`, `OPENED`, `DAMAGED`, `EXPIRED`, `OTHER`
- `ReturnLineStatus`: `PENDING_INSPECTION`, `APPROVED_RESTOCK`, `APPROVED_DISPOSAL`

---

## 4. Schema Deviations & Reconciliations Noted

1. **Direct Transaction Tables vs. Intermediate `transactions` Table:**
   `architecture-review/DATABASE_DESIGN_REVIEW.md` showed a generic `transactions` supertype table extended 1-to-1 by `purchases`, `sales`, and `sale_returns`. Based on the Phase 2 entity specification, `purchases`, `sales`, and `sale_returns` are modeled as first-class header tables with their own unique references (`purchase_reference`, `sale_reference`, `return_reference`), and `stock_ledger` links via `(reference_type, reference_id)`. This eliminates extra 1-to-1 joins while preserving full traceability.
2. **Sale Line -> Sale Allocation Split:**
   `DATABASE_DESIGN_REVIEW.md` initially placed `batch_id` directly on `sale_lines`. Phase 2 introduces `sale_allocations` (`SaleLine 1──* SaleAllocation *──1 Batch`) so a single medicine request in a sale cleanly splits across multiple FEFO batches.
3. **Extended Medicine & Batch Metadata:**
   Added `generic_name`, `brand`, `manufacturer`, `unit_of_measurement` (replacing `pack_unit`), and `batches.manufacturing_date` to align with pharmacy catalogue and batch intake needs.
