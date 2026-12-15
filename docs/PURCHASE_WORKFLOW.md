# Purchase Workflow & API Guide

## 1. Purchase Status Lifecycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT : POST /api/v1/purchases
    DRAFT --> DRAFT : PATCH /purchases/{id} or /lines
    DRAFT --> RECEIVED : POST /purchases/{id}/receive (atomic stock intake)
    DRAFT --> CANCELLED : POST /purchases/{id}/cancel (reason required)
    RECEIVED --> [*] : Immutable (no edits or re-posting)
    CANCELLED --> [*] : Terminal (zero stock impact)
```

### Lifecycle Guarantees
- **Draft Isolation:** Creating, editing, or cancelling a `DRAFT` purchase **never** creates batches or mutates inventory.
- **Single Atomic Transition:** Only `POST /api/v1/purchases/{purchase_id}/receive` transitions `DRAFT -> RECEIVED` and commits batches + `stock_ledger` entries in one transaction.
- **No Repeated Posting:** Calling `/receive` again without a matching `Idempotency-Key` returns `409 INVALID_PURCHASE_STATUS`.

---

## 2. Atomic Stock Intake Sequence

```mermaid
sequenceDiagram
    actor Operator as ADMIN / MANAGER
    participant API as FastAPI Router
    participant Service as PurchaseService
    participant Ledger as StockLedgerService
    participant DB as SQLite / PostgreSQL

    Operator->>API: POST /purchases/{id}/receive (Idempotency-Key)
    API->>Service: execute_idempotent(...)
    Service->>DB: Check IdempotencyRecord (actor, endpoint, key)
    alt Cached key + same hash
        DB-->>API: Replay cached 200 response
    else New execution
        Service->>DB: BEGIN (FOR UPDATE / BEGIN IMMEDIATE)
        Service->>DB: Lock purchase (must be DRAFT), supplier, medicines
        loop Sorted lines (medicine_id, batch_number)
            Service->>Service: Validate active medicine, unit rules, expiry >= business_date
            Service->>DB: Find or create Batch (verify expiry & mfg compatibility)
            Service->>Ledger: Increment sellable_quantity + append PURCHASE_RECEIPT
        end
        Service->>DB: Mark purchase RECEIVED + AuditEvents + IdempotencyRecord
        Service->>DB: COMMIT (or full ROLLBACK on any error)
        DB-->>API: Return PurchaseRead (or PurchaseReadPublic for STAFF)
    end
```

---

## 3. Implemented Endpoints (`/api/v1`)

| Method | Path | Roles Allowed | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/purchases` | `ADMIN`, `MANAGER` | Create `DRAFT` purchase (supports `Idempotency-Key`) |
| `GET` | `/api/v1/purchases` | All roles (`STAFF` cost-redacted) | Filter, search, sort, paginate purchases |
| `GET` | `/api/v1/purchases/{id}` | All roles (`STAFF` cost-redacted) | Retrieve purchase + lines + supplier snapshot |
| `PATCH` | `/api/v1/purchases/{id}` | `ADMIN`, `MANAGER` | Update `DRAFT` header metadata |
| `GET` | `/api/v1/purchases/{id}/lines` | All roles (`STAFF` cost-redacted) | List lines of a purchase |
| `POST` | `/api/v1/purchases/{id}/lines` | `ADMIN`, `MANAGER` | Add line to a `DRAFT` purchase |
| `PATCH` | `/api/v1/purchases/{id}/lines/{line_id}` | `ADMIN`, `MANAGER` | Update line on a `DRAFT` purchase |
| `POST` | `/api/v1/purchases/{id}/receive` | `ADMIN`, `MANAGER` | Atomically receive stock (`Idempotency-Key`) |
| `POST` | `/api/v1/purchases/{id}/cancel` | `ADMIN`, `MANAGER` | Cancel `DRAFT` purchase (`Idempotency-Key`) |
| `GET` | `/api/v1/batches` | All roles (`STAFF` cost-redacted) | Read-only batch inventory filter/list |
| `GET` | `/api/v1/batches/{id}` | All roles (`STAFF` cost-redacted) | Read-only batch detail |
| `GET` | `/api/v1/medicines/{id}/batches` | All roles (`STAFF` cost-redacted) | Read-only batches for a medicine |

> **Cost Redaction (`STAFF`):** `STAFF` receives `PurchaseReadPublic`, `PurchaseLineReadPublic`, and `BatchReadPublic`, omitting `unit_cost`, `gst_rate`, `tax_amount`, `discount_*`, `subtotal`, `total_amount`, `line_total`, and `purchase_cost_reference`.
