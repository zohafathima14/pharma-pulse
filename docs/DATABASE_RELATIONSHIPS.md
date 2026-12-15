# Database Relationships & Schema Integrity

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ refresh_tokens : owns
    users ||--o{ purchases : creates
    users ||--o{ sales : creates
    users ||--o{ sale_returns : processes
    users ||--o{ stock_ledger : performs
    users ||--o{ audit_events : triggers
    users ||--o{ idempotency_records : scopes
    users ||--o{ pharmacy_settings : updates

    medicines ||--o{ batches : stocks
    medicines ||--o{ purchase_lines : purchased_in
    medicines ||--o{ sale_lines : sold_in
    medicines ||--o{ stock_ledger : tracked_in

    suppliers ||--o{ batches : supplies
    suppliers ||--o{ purchases : fulfills

    purchases ||--o{ purchase_lines : contains
    batches ||--o{ purchase_lines : receives

    sales ||--o{ sale_lines : contains
    sale_lines ||--o{ sale_allocations : splits_across
    batches ||--o{ sale_allocations : fulfills
    purchase_lines ||--o{ sale_allocations : cost_lot_ref

    sales ||--o{ sale_returns : referenced_by
    sale_returns ||--o{ sale_return_lines : contains
    sale_lines ||--o{ sale_return_lines : returns
    sale_return_lines ||--o{ sale_return_allocations : reverses_lot
    sale_allocations ||--o{ sale_return_allocations : attributed_to
    sale_returns ||--o{ return_inspections : logs
    sale_return_lines ||--o{ return_inspections : inspects
    batches ||--o{ sale_return_lines : quarantines

    purchases ||--o{ supplier_returns : returns_to_supplier
    supplier_returns ||--o{ supplier_return_lines : contains
    purchase_lines ||--o{ supplier_return_lines : deducts_lot
    batches ||--o{ supplier_return_lines : deducts_stock

    medicines ||--o{ stock_adjustments : adjusted_in
    batches ||--o{ stock_adjustments : adjusts
    purchase_lines ||--o{ stock_adjustments : optional_lot_ref

    batches ||--o{ stock_ledger : records
```

---

## 2. Key Constraints & Integrity Rules

### 2.1 Uniqueness Constraints
- `medicines.medicine_code` — `UNIQUE`
- `suppliers` + `purchases`: `UNIQUE(supplier_id, invoice_reference)` and `purchases.purchase_reference` `UNIQUE`
- `batches`: `UNIQUE(medicine_id, batch_number)` (single-location MVP; extensible for future `locations` via Alembic migration)
- `sales.sale_reference` — `UNIQUE`
- `sale_allocations`: `UNIQUE(sale_line_id, batch_id, purchase_line_id)`
- `sale_returns.return_reference` — `UNIQUE`
- `supplier_returns.return_reference` — `UNIQUE`
- `stock_adjustments.adjustment_reference` — `UNIQUE`
- `users.username` — `UNIQUE`
- `refresh_tokens.token_hash` — `UNIQUE`
- `idempotency_records`: `UNIQUE(actor_user_id, endpoint, idempotency_key)`

### 2.2 Check Constraints
- **Quantities (`NUMERIC(12, 3)`):**
  - `batches`: `sellable_quantity >= 0`, `quarantined_quantity >= 0`, `blocked_quantity >= 0`
  - `medicines`: `reorder_level >= 0`, `target_stock IS NULL OR target_stock >= 0`
  - `purchase_lines`: `received_quantity > 0`
  - `sale_lines`: `requested_quantity > 0`
  - `sale_allocations`: `allocated_quantity > 0`
  - `sale_return_lines`: `returned_quantity > 0`, `quarantined_quantity >= 0`, `approved_quantity >= 0`, `damaged_quantity >= 0`, `disposed_quantity >= 0`, `quarantined_quantity + approved_quantity + damaged_quantity + disposed_quantity <= returned_quantity`, money fields `>= 0`
  - `sale_return_allocations`: `quantity > 0`, `restocked_quantity + damaged_quantity + disposed_quantity <= quantity`, `unit_cost >= 0`, `cogs_reversed >= 0`
  - `return_inspections`: `quantity >= 0`
  - `supplier_return_lines`: `returned_quantity > 0`, money fields `>= 0`
  - `stock_adjustments`: `quantity_change != 0`, `quantity > 0`, `previous_quantity >= 0`, `new_quantity >= 0`
  - `stock_ledger`: `quantity_change != 0`, `bucket_balance_after IS NULL OR bucket_balance_after >= 0`
- **Dates:**
  - `batches`: `manufacturing_date IS NULL OR manufacturing_date <= expiry_date`
- **Money & Tax (`NUMERIC(12, 4)` / `NUMERIC(5, 2)`):**
  - All cost, price, tax, discount, and total columns require `>= 0`; `gst_rate` requires `0 <= gst_rate <= 100`.
- **Settings:**
  - `pharmacy_settings`: `expiry_warning_days > 0`, `expiry_critical_days > 0`, `expiry_critical_days <= expiry_warning_days`.

### 2.3 Foreign Key Delete Policies
- **All domain relationships use `ON DELETE RESTRICT`** so historical medicines, suppliers, batches, purchases, sales, and users cannot be deleted if referenced. Deactivation (`is_active = false`) is used instead.
- Only `refresh_tokens.user_id` uses `ON DELETE CASCADE` (ephemeral session credentials).
- SQLite connections execute `PRAGMA foreign_keys = ON` on every connection via SQLAlchemy `connect` event hooks (`app/db/session.py`).

### 2.4 Immutability Enforcement (`stock_ledger` & `audit_events`)
1. **ORM Layer:** SQLAlchemy `before_flush` listeners (`app/models/stock_ledger.py`, `app/models/audit.py`) raise `ImmutableRecordError` on any attempt to update or delete `StockLedger` or `AuditEvent` instances.
2. **Database Layer:** Migration `13bf5d485aea` installs `BEFORE UPDATE` and `BEFORE DELETE` triggers on both `stock_ledger` and `audit_events` for both **SQLite** (`RAISE(ABORT, ...)`) and **PostgreSQL** (`RAISE EXCEPTION ...`).

---

## 3. Cross-Database Compatibility (SQLite & PostgreSQL 16)

- **UUIDs:** Stored via `sqlalchemy.Uuid(as_uuid=True)` (native `UUID` on PostgreSQL, `CHAR(32)` on SQLite).
- **Decimals:** `Numeric(12, 3, asdecimal=True)` and `Numeric(12, 4, asdecimal=True)` preserve exact Python `Decimal` objects in both dialects.
- **Enums:** Non-native VARCHAR enums (`native_enum=False`) allow seamless Alembic migrations on SQLite and PostgreSQL without `ALTER TYPE` lock issues.
- **Batch Migrations:** Alembic `env.py` enables `render_as_batch=True` when targeting SQLite.
