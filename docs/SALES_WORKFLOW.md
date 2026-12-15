# Sales Workflow & API Guide

## 1. Sale Lifecycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT : POST /api/v1/sales
    DRAFT --> DRAFT : PATCH /sales/{id} or /lines
    DRAFT --> POSTED : POST /sales/{id}/post (atomic FEFO + FIFO)
    DRAFT --> CANCELLED : POST /sales/{id}/cancel
    POSTED --> REVERSED : POST /sales/{id}/reverse (ADMIN / MANAGER)
    CANCELLED --> [*]
    REVERSED --> [*]
```

---

## 2. Atomic Sale Posting Sequence

```mermaid
sequenceDiagram
    actor Operator as STAFF / MANAGER / ADMIN
    participant API as FastAPI Router
    participant Service as SalesService
    participant Alloc as FEFO + FIFO Domain
    participant Ledger as StockLedgerService
    participant DB as SQLite / PostgreSQL

    Operator->>API: POST /sales/{id}/post (Idempotency-Key)
    API->>Service: execute_idempotent(...)
    Service->>DB: Check IdempotencyRecord
    alt Cached key + same hash
        DB-->>API: Replay cached 200 SaleRead / SaleReadPublic
    else New posting
        Service->>DB: BEGIN (FOR UPDATE / BEGIN IMMEDIATE)
        Service->>DB: Lock Sale (must be DRAFT, non-empty lines)
        Service->>DB: Lock Medicine rows in sorted UUID order
        loop Sorted lines (medicine_id, line_id)
            Service->>DB: Lock Batches & positive PurchaseLine lots (FOR UPDATE)
            Service->>Alloc: allocate_fefo_with_fifo_lots(...)
            Alloc-->>Service: AllocatedLotSlice list (batch + purchase_line_id + unit_cost)
            Service->>DB: Deduct PurchaseLine.remaining_quantity & insert SaleAllocation
            Service->>Ledger: Deduct Batch.sellable_quantity & append SALE ledger row
        end
        Service->>DB: Compute revenue_excl_tax, tax_amount, total_cogs, gross_profit
        Service->>DB: Mark Sale POSTED + AuditEvents + IdempotencyRecord
        Service->>DB: COMMIT (or full ROLLBACK on any error)
        DB-->>API: Return SaleRead (or cost-redacted SaleReadPublic for STAFF)
    end
```

---

## 3. Implemented Endpoints (`/api/v1`)

| Method | Path | Roles Allowed | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/sales` | `ADMIN`, `MANAGER`, `STAFF` | Create `DRAFT` sale (optional walk-in customer fields; `Idempotency-Key`) |
| `GET` | `/api/v1/sales` | All roles (`STAFF` cost-redacted) | List/filter/search/paginate sales |
| `GET` | `/api/v1/sales/{id}` | All roles (`STAFF` cost-redacted) | Retrieve sale + lines + allocations |
| `PATCH` | `/api/v1/sales/{id}` | `ADMIN`, `MANAGER`, `STAFF` | Update `DRAFT` sale metadata |
| `POST` | `/api/v1/sales/{id}/lines` | `ADMIN`, `MANAGER`, `STAFF` | Add line to `DRAFT` sale |
| `PATCH` | `/api/v1/sales/{id}/lines/{line_id}` | `ADMIN`, `MANAGER`, `STAFF` | Update line on `DRAFT` sale |
| `POST` | `/api/v1/sales/{id}/preview` | All roles (`STAFF` cost-redacted) | Non-mutating FEFO + FIFO preview |
| `POST` | `/api/v1/sales/{id}/post` | `ADMIN`, `MANAGER`, `STAFF` | Atomically post sale (`Idempotency-Key`) |
| `POST` | `/api/v1/sales/{id}/cancel` | `ADMIN`, `MANAGER`, `STAFF` | Cancel `DRAFT` sale (`Idempotency-Key`) |
| `POST` | `/api/v1/sales/{id}/reverse` | `ADMIN`, `MANAGER` only | Reverse `POSTED` sale (`Idempotency-Key`) |
| `GET` | `/api/v1/sales/{id}/allocations` | All roles (`STAFF` cost-redacted) | List batch/lot allocations |
| `GET` | `/api/v1/sales/{id}/invoice` | All roles (`STAFF` cost-redacted) | Customer invoice view |

---

## 4. Database Changes & Known Limitations

- **Migration `6c143a8dd263_sales_fefo_fifo_lots_and_cogs.py`:**
  - Added `purchase_lines.remaining_quantity` (`NUMERIC(12,3)`, `0 <= remaining_quantity <= received_quantity`) for exact FIFO receipt-lot tracking.
  - Replaced `uq_sale_allocations_line_batch` with `uq_sale_allocations_line_batch_lot` (`sale_line_id`, `batch_id`, `purchase_line_id`) and added `sale_allocations.line_cogs`.
  - Added walk-in customer columns, `revenue_excl_tax`, `total_cogs`, `gross_profit`, `SaleStatus.CANCELLED`, and draft override/tax fields on `sales` / `sale_lines`.
- **Known Limitations:**
  - Local development and tests run on SQLite (`BEGIN IMMEDIATE` writer serialization); PostgreSQL `FOR UPDATE` row locking has not been executed against a live PostgreSQL instance yet.
  - Sale returns/quarantine inspection (`sale_returns`) remain deferred to a subsequent phase.
