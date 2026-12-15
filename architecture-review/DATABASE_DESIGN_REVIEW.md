# Database Design Review & Revised Schema Architecture

## 1. Review of Original `DATABASE_SCHEMA.md`

While the original schema establishes the right core concepts (batches, immutable `stock_ledger`, `audit_events`), it contains structural gaps that would cause data integrity failures during implementation:

1. **Missing `purchases` and `sales` Header Entities:** The ER diagram depicts `suppliers ──< purchases`, yet `purchases` is omitted from table definitions; `supplier_id` sits on `purchase_lines`, and there is nowhere to store supplier invoice numbers, supplier master snapshots (`PRD FR-02`), or invoice totals.
2. **No `quarantined_quantity` / `blocked_quantity` Separation:** `batches` only tracks one `current_quantity` and one row-level `status`. Returning 2 units of an active 50-unit batch into quarantine (`PRD FR-06`) is impossible without either blocking all 50 active units or leaking quarantined units into sellable stock.
3. **Missing `sale_returns` & `sale_return_lines` Tables:** `API_SPEC.md` exposes `POST /returns` and `POST /returns/{id}/decision`, but no table tracks pending return inspections, links to original `sale_lines`, or prevents double-restocking a return.
4. **Misplaced `idempotency_key` on `stock_ledger`:** A multi-item purchase or multi-batch FEFO sale inserts multiple `stock_ledger` rows per HTTP request; a unique constraint on `stock_ledger.idempotency_key` would fail on the second line item.
5. **Nullable `location_id` Uniqueness Bug:** Including nullable `location_id` in `UNIQUE(medicine_id, batch_number, location_id)` lets duplicate batches slip in because SQL treats `NULL != NULL`.
6. **Persisted `EXPIRED` Status Hazard:** Relying on a persisted `status = 'EXPIRED'` risks selling expired stock before a nightly job runs. Expiry must be evaluated dynamically against `expiry_date < business_date`.
7. **Missing `pharmacy_settings` Table:** Timezone, expiry warning/critical windows, and allocation policy are UI-configurable (`USER_FLOWS.md` §1) but have no persistence table.
8. **Type Ambiguities & SQLite Gaps:** `UUID / integer` and `decimal/integer` are unspecified, `CHECK` constraints are listed informally, and SQLite's default `PRAGMA foreign_keys = OFF` is unaddressed.

---

## 2. Revised Entity-Relationship Architecture

```mermaid
erDiagram
    users ||--o{ transactions : creates
    users ||--o{ audit_events : performs
    users ||--o{ refresh_tokens : owns
    users ||--o{ idempotency_records : scopes

    medicines ||--o{ batches : stocks
    suppliers ||--o{ batches : supplies
    suppliers ||--o{ purchases : fulfills

    transactions ||--o| purchases : extends
    transactions ||--o| sales : extends
    transactions ||--o| sale_returns : extends
    transactions ||--o{ stock_ledger : records

    purchases ||--o{ purchase_lines : contains
    batches ||--o{ purchase_lines : receives

    sales ||--o{ sale_lines : contains
    batches ||--o{ sale_lines : fulfills

    sale_returns ||--o{ sale_return_lines : contains
    sale_lines ||--o{ sale_return_lines : returns
    batches ||--o{ sale_return_lines : quarantines

    batches ||--o{ stock_ledger : tracks
```

---

## 3. Standardized Conventions & Types

- **Primary Keys:** `UUID` (UUIDv4 or UUIDv7 generated in application/DB) for all entities. Prevents ID enumeration on public API paths (`/api/v1/sales/{id}`) and works seamlessly across SQLite (`CHAR(32)`/`UUID` SQLAlchemy type) and PostgreSQL (`UUID`).
- **Financial Amounts:** `NUMERIC(12, 4)` (Python `Decimal`) for unit costs, prices, discounts, taxes, and totals.
- **Quantities:** `NUMERIC(12, 3)` (or `INTEGER` if pharmacy confirms whole-unit-only policy; see `PROJECT_ANALYSIS.md §3`). Using `NUMERIC(12, 3)` cleanly supports both integer units (`5.000`) and fractional packs if needed without schema rewrites.
- **Timestamps:** `TIMESTAMP WITH TIME ZONE` stored in **UTC** (`created_at`, `updated_at`, `posted_at`).
- **Expiry & Business Dates:** `DATE` (timezone-free calendar date `YYYY-MM-DD`), evaluated against `business_date` derived from `pharmacy_settings.timezone`.

---

## 4. Detailed Table Specifications

### 4.1 `pharmacy_settings` (Singleton Config)
- `id` (UUID PK), `pharmacy_name` (VARCHAR 200), `timezone` (VARCHAR 64, default `'Asia/Kolkata'`), `expiry_warning_days` (INT, `> 0`, default `90`), `expiry_critical_days` (INT, `> 0`, default `30`), `expiry_inclusive_of_day` (BOOLEAN, default `true` — configurable policy), `default_allocation_policy` (VARCHAR 20, `'FEFO'`), `updated_by` (FK `users`), `updated_at`.
- Constraint: `CHECK (expiry_critical_days <= expiry_warning_days)`.

### 4.2 `users` & `refresh_tokens`
- `users`: `id` (UUID PK), `username` (UNIQUE VARCHAR 64, lowercase normalized), `full_name` (VARCHAR 120), `password_hash` (VARCHAR 255, Argon2id), `role` (ENUM: `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`), `is_active` (BOOLEAN, default `true`), `failed_login_attempts` (INT, default `0`), `locked_until` (TIMESTAMPTZ nullable), `created_at`, `updated_at`.
- `refresh_tokens`: `id` (UUID PK), `user_id` (FK `users`), `token_hash` (UNIQUE VARCHAR 64), `expires_at` (TIMESTAMPTZ), `revoked_at` (TIMESTAMPTZ nullable), `created_at`.

### 4.3 `medicines`
- `id` (UUID PK), `sku` (UNIQUE VARCHAR 64), `name` (VARCHAR 200), `strength` (VARCHAR 64 nullable), `dosage_form` (VARCHAR 64 nullable), `pack_unit` (VARCHAR 32, e.g., `'strip'`, `'bottle'`, `'tablet'`), `barcode` (VARCHAR 64 nullable), `category` (VARCHAR 100 nullable), `reorder_level` (NUMERIC(12,3), `>= 0`), `target_stock` (NUMERIC(12,3) nullable, `>= 0`), `is_active` (BOOLEAN, default `true`), `created_at`, `updated_at`.
- Indexes: `UNIQUE(sku)`, `INDEX(name)`, `INDEX(barcode)` (partial/non-null where supported).

### 4.4 `suppliers`
- `id` (UUID PK), `name` (VARCHAR 200), `contact_person` (VARCHAR 120 nullable), `phone` (VARCHAR 32 nullable), `email` (VARCHAR 255 nullable), `address` (TEXT nullable), `business_identifier` (VARCHAR 64 nullable, e.g., GSTIN/license), `is_active` (BOOLEAN, default `true`), `created_at`, `updated_at`.
- Index: `INDEX(name)`.

### 4.5 `batches` (Bucketed Inventory Snapshot)
Tracks quantity across three explicit mutually-exclusive physical buckets so partial quarantine/blocking never leaks into sellable stock:
- `id` (UUID PK)
- `medicine_id` (FK `medicines`, NOT NULL)
- `supplier_id` (FK `suppliers`, nullable for opening stock)
- `batch_number` (VARCHAR 64, NOT NULL)
- `expiry_date` (DATE, NOT NULL)
- `received_date` (DATE, NOT NULL)
- `purchase_cost` (NUMERIC(12,4), `>= 0`)
- `selling_price` (NUMERIC(12,4) nullable, `>= 0`)
- `sellable_quantity` (NUMERIC(12,3), NOT NULL, default `0`, `CHECK >= 0`)
- `quarantined_quantity` (NUMERIC(12,3), NOT NULL, default `0`, `CHECK >= 0`)
- `blocked_quantity` (NUMERIC(12,3), NOT NULL, default `0`, `CHECK >= 0`)
- `status` (ENUM: `ACTIVE`, `BLOCKED`, `CLOSED`) — *Note: `EXPIRED` is computed dynamically via `expiry_date < business_date`; `BLOCKED` prevents any FEFO selection of the batch; `CLOSED` marks zeroed-out historical batches.*
- `block_reason` (TEXT nullable)
- `created_at`, `updated_at`
- Constraints & Indexes:
  - `UNIQUE(medicine_id, batch_number)` (single-location MVP; no nullable `location_id`).
  - `INDEX ix_batches_fefo (medicine_id, status, expiry_date, received_date)` — directly accelerates FEFO queries and expiry alerts.
  - `INDEX ix_batches_expiry (expiry_date, status)` — accelerates global expiry dashboard/reports.

### 4.6 `transactions` (Unified Event Header)
- `id` (UUID PK)
- `transaction_type` (ENUM: `PURCHASE`, `SALE`, `SALE_RETURN`, `ADJUSTMENT`, `WRITE_OFF`, `SALE_REVERSAL`)
- `reference_number` (VARCHAR 64, NOT NULL)
- `business_date` (DATE, NOT NULL)
- `status` (ENUM: `DRAFT`, `POSTED`, `REVERSED`)
- `reversed_transaction_id` (FK `transactions` nullable)
- `notes` (TEXT nullable)
- `created_by` (FK `users`, NOT NULL)
- `created_at` (TIMESTAMPTZ, NOT NULL)
- `posted_at` (TIMESTAMPTZ nullable)
- Constraints & Indexes:
  - `UNIQUE(transaction_type, reference_number)` (or scoped by supplier for purchases; see `purchases`).
  - `INDEX ix_tx_date_type (business_date, transaction_type, status)`.

### 4.7 `purchases` & `purchase_lines`
- `purchases`: `transaction_id` (PK & FK `transactions.id`), `supplier_id` (FK `suppliers`, NOT NULL), `supplier_invoice_number` (VARCHAR 64, NOT NULL), `supplier_invoice_date` (DATE, NOT NULL), `supplier_snapshot_json` (JSON/JSONB, preserves supplier name/phone/tax ID at intake time per `PRD FR-02`), `subtotal` (NUMERIC(12,4)), `tax_total` (NUMERIC(12,4)), `discount_total` (NUMERIC(12,4)), `grand_total` (NUMERIC(12,4)).
  - Constraint: `UNIQUE(supplier_id, supplier_invoice_number)` (prevents duplicate entry of the same supplier invoice).
- `purchase_lines`: `id` (UUID PK), `purchase_id` (FK `purchases.transaction_id`), `medicine_id` (FK `medicines`), `batch_id` (FK `batches`), `quantity` (NUMERIC(12,3), `CHECK > 0`), `unit_cost` (NUMERIC(12,4), `CHECK >= 0`), `tax_amount` (NUMERIC(12,4), `CHECK >= 0`), `discount_amount` (NUMERIC(12,4), `CHECK >= 0`), `line_total` (NUMERIC(12,4), `CHECK >= 0`).

### 4.8 `sales` & `sale_lines`
- `sales`: `transaction_id` (PK & FK `transactions.id`), `subtotal` (NUMERIC(12,4)), `discount_total` (NUMERIC(12,4)), `tax_total` (NUMERIC(12,4)), `grand_total` (NUMERIC(12,4)).
- `sale_lines`: `id` (UUID PK), `sale_id` (FK `sales.transaction_id`), `medicine_id` (FK `medicines`), `batch_id` (FK `batches`), `quantity` (NUMERIC(12,3), `CHECK > 0`), `unit_price` (NUMERIC(12,4), `CHECK >= 0`), `unit_cost_snapshot` (NUMERIC(12,4), `CHECK >= 0`), `discount_amount` (NUMERIC(12,4), `CHECK >= 0`), `line_total` (NUMERIC(12,4), `CHECK >= 0`), `fefo_overridden` (BOOLEAN, default `false`), `override_reason` (TEXT nullable).

### 4.9 `sale_returns` & `sale_return_lines`
- `sale_returns`: `transaction_id` (PK & FK `transactions.id`), `original_sale_id` (FK `sales.transaction_id` nullable), `reason` (TEXT, NOT NULL).
- `sale_return_lines`: `id` (UUID PK), `return_id` (FK `sale_returns.transaction_id`), `original_sale_line_id` (FK `sale_lines.id` nullable), `medicine_id` (FK `medicines`), `batch_id` (FK `batches`), `quantity` (NUMERIC(12,3), `CHECK > 0`), `inspection_status` (ENUM: `PENDING_INSPECTION`, `APPROVED_RESTOCK`, `APPROVED_DISPOSAL`), `inspected_by` (FK `users` nullable), `inspected_at` (TIMESTAMPTZ nullable), `decision_reason` (TEXT nullable).
- Business rule enforced in service: Sum of returned quantity per `original_sale_line_id` cannot exceed `sale_lines.quantity`. Decision transition allowed **only** from `PENDING_INSPECTION`.

### 4.10 `stock_ledger` (Immutable Append-Only)
- `id` (UUID PK)
- `batch_id` (FK `batches`, NOT NULL)
- `transaction_id` (FK `transactions`, NOT NULL)
- `stock_bucket` (ENUM: `SELLABLE`, `QUARANTINE`, `BLOCKED`, NOT NULL)
- `movement_type` (ENUM: `RECEIPT`, `SALE`, `SALE_REVERSAL`, `RETURN_TO_QUARANTINE`, `RETURN_RESTOCK_OUT_QUARANTINE`, `RETURN_RESTOCK_IN_SELLABLE`, `RETURN_DISPOSAL`, `BLOCK_MOVE_OUT`, `BLOCK_MOVE_IN`, `DAMAGE`, `WRITE_OFF`, `CORRECTION`)
- `quantity_delta` (NUMERIC(12,3), NOT NULL, `CHECK (quantity_delta != 0)`)
- `bucket_balance_after` (NUMERIC(12,3), NOT NULL, `CHECK >= 0`)
- `reason` (TEXT nullable — mandatory for adjustments/write-offs/reversals)
- `created_by` (FK `users`, NOT NULL)
- `created_at` (TIMESTAMPTZ, NOT NULL)
- Index: `INDEX ix_ledger_batch_created (batch_id, created_at, id)`, `INDEX ix_ledger_tx (transaction_id)`.
- **Immutability:** Application layer never issues `UPDATE` or `DELETE` on `stock_ledger`. In PostgreSQL migrations, attach a `BEFORE UPDATE OR DELETE` trigger raising an exception.

### 4.11 `audit_events` (Immutable Append-Only)
- `id` (UUID PK), `actor_user_id` (FK `users` nullable for failed login), `action` (VARCHAR 64, e.g., `'STOCK_ADJUSTMENT'`, `'BATCH_BLOCK'`, `'RETURN_APPROVED'`, `'ROLE_CHANGE'`, `'LOGIN_FAILED'`), `entity_type` (VARCHAR 64), `entity_id` (VARCHAR 64 nullable), `before_json` (JSON/JSONB nullable, redacted), `after_json` (JSON/JSONB nullable, redacted), `reason` (TEXT nullable), `request_id` (VARCHAR 64, NOT NULL), `ip_address` (VARCHAR 45 nullable), `created_at` (TIMESTAMPTZ, NOT NULL).
- Indexes: `INDEX ix_audit_created (created_at DESC)`, `INDEX ix_audit_entity (entity_type, entity_id)`, `INDEX ix_audit_actor (actor_user_id, created_at DESC)`.

### 4.12 `idempotency_records`
- `id` (UUID PK), `actor_user_id` (FK `users`, NOT NULL), `endpoint` (VARCHAR 128, NOT NULL), `idempotency_key` (VARCHAR 128, NOT NULL), `request_hash` (VARCHAR 64, NOT NULL), `response_status` (INT, NOT NULL), `response_body` (JSON/JSONB, NOT NULL), `created_at` (TIMESTAMPTZ, NOT NULL), `expires_at` (TIMESTAMPTZ, NOT NULL).
- Constraint: `UNIQUE(actor_user_id, endpoint, idempotency_key)`.

---

## 5. Reconciliation Invariant & Concurrency Requirements

### 5.1 Ledger Reconciliation Formula
For every `(batch_id, stock_bucket)`:
```sql
SELECT batch_id, stock_bucket, SUM(quantity_delta) AS ledger_balance
FROM stock_ledger
GROUP BY batch_id, stock_bucket;
```
Must equal `batches.sellable_quantity` (for `SELLABLE`), `batches.quarantined_quantity` (for `QUARANTINE`), and `batches.blocked_quantity` (for `BLOCKED`). Any discrepancy triggers a critical reconciliation alert (`ReconciliationService`) without auto-mutating history.

### 5.2 SQLite vs. PostgreSQL Parity Rules
- **SQLite Engine Hook:** On every connection, execute `PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;`.
- **Write Transaction Isolation:**
  - PostgreSQL: `SELECT ... FROM batches WHERE ... FOR UPDATE` ordered by `(medicine_id, id)` before allocating/deducting.
  - SQLite: Execute `BEGIN IMMEDIATE` at start of write `UnitOfWork` so concurrent writers serialize cleanly at DB lock level instead of failing mid-transaction.
- **Alembic Batch Mode:** Enable `render_as_batch=True` in `migrations/env.py` so migrations changing columns/constraints run cleanly on both SQLite and PostgreSQL.
