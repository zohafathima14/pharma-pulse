# Customer Sales Returns, Quarantine Inspection & Supplier Returns

## 1. Overview

Phase 7 introduces controlled reverse-logistics workflows for both **customer sales returns** and **supplier purchase returns**, ensuring returned inventory never leaks into sellable FEFO stock without authorized inspection and receipt-level accounting remains intact.

---

## 2. Customer Sales Return & Quarantine Workflow

```mermaid
sequenceDiagram
    participant Staff as STAFF / MANAGER / ADMIN
    participant API as FastAPI /returns
    participant Svc as ReturnsService
    participant Ledger as StockLedgerService
    participant DB as SQLite / Postgres

    Staff->>API: POST /api/v1/sales/{sale_id}/returns (Idempotency-Key)
    API->>Svc: create_sale_return()
    Svc->>DB: Validate Sale is POSTED & check over-return limits
    Svc->>DB: Attribute slices to SaleAllocation lots (reverse FIFO)
    Svc->>Ledger: record_return_to_quarantine(batch, qty)
    Ledger->>DB: batch.quarantined_quantity += qty & append RETURN_TO_QUARANTINE
    Svc->>DB: Record SaleReturn, SaleReturnLines, SaleReturnAllocations, AuditEvent
    API-->>Staff: 201 Created (PENDING_INSPECTION; STAFF omits COGS)

    Note over Staff,DB: Quarantined stock is excluded from FEFO sales

    Staff->>API: POST /api/v1/returns/{id}/inspect (ADMIN / MANAGER only)
    API->>Svc: inspect_sale_return()
    Svc->>DB: Check expiry_date >= business_date before APPROVED_FOR_RESALE
    alt APPROVED_FOR_RESALE (non-expired, ACTIVE)
        Svc->>Ledger: record_return_restock (-QUARANTINED, +SELLABLE)
        Svc->>DB: Restore PurchaseLine.remaining_quantity
    else DAMAGED
        Svc->>Ledger: record_return_damaged (-QUARANTINED, +BLOCKED)
    else DISPOSED
        Svc->>Ledger: record_return_disposal (-QUARANTINED)
    end
    Svc->>DB: Insert ReturnInspection record & AuditEvent
    API-->>Staff: 200 OK (Inspection summary)
```

### Key Business Rules
1. **POSTED Sales Only:** Customer returns must reference an existing `Sale` with `status == POSTED`. `DRAFT`, `CANCELLED`, and `REVERSED` sales are rejected (`409 Conflict`). Furthermore, a sale that already has customer returns cannot subsequently run full `POST /sales/{id}/reverse` (`409 SALE_HAS_RETURNS`).
2. **Over-Return Prevention:** Total returned quantity across all returns for a `(sale_line_id, batch_id)` cannot exceed the originally allocated quantity on that sale line (`RETURN_QUANTITY_EXCEEDED`).
3. **Return Conditions:** Supports `SEALED_GOOD`, `OPENED`, `DAMAGED`, and `UNKNOWN` (alongside legacy Phase 2 values `UNOPENED_INTACT`, `EXPIRED`, `OTHER`).
4. **Mandatory Quarantine Intake:** Every customer return initially increases `batch.quarantined_quantity` via `RETURN_TO_QUARANTINE`. Returned stock is **never** added directly to `sellable_quantity`.
5. **Quarantine Inspection Outcomes (`ReturnInspectionClassification`):**
   - `QUARANTINED`: Records an inspection hold observation without releasing stock.
   - `APPROVED_FOR_RESALE`: Moves units from `QUARANTINED` to `SELLABLE` (`RETURN_RESTOCK`), restores `PurchaseLine.remaining_quantity` on originating lots, and **strictly rejects expired batches** (`expiry_date < business_date` -> `422 EXPIRED_STOCK_CANNOT_BE_RELEASED`) or non-`ACTIVE` batches even for `ADMIN`.
   - `DAMAGED`: Moves units from `QUARANTINED` into `BLOCKED` (`DAMAGE` ledger entries) so damaged stock stays physically accounted for and excluded from FEFO.
   - `DISPOSED`: Permanently removes units from `QUARANTINED` (`RETURN_DISPOSAL` ledger entry).
6. **Double-Release Protection:** Attempting to release/inspect a `SaleReturnLine` with `quarantined_quantity == 0` fails with `409 QUARANTINE_ALREADY_RELEASED`.

---

## 3. Financial Refund & COGS Reversal Rules

- **Refund Calculation:** Pro-rata from original `SaleLine` pricing, line discount, GST tax, and any header-level discount factor (`header_total_factor`), absorbing 4-decimal rounding remainder cleanly on the final returned unit so 100% partial returns equal exact `effective_line_total`.
- **COGS Reversal:** Each `SaleReturnLine` links via `sale_return_allocations` to originating `SaleAllocation` rows (and `PurchaseLine.unit_cost`), preserving historical cost:
  $$\text{cogs\_reversed} = \sum \left(\text{slice\_quantity} \times \text{originating\_unit\_cost}\right)$$
- Historical purchase prices are never recalculated using current supplier rates.
- `STAFF` responses omit `cogs_reversed` and `total_cogs_reversed` (`*Public` schemas).

---

## 4. Supplier Purchase Returns

Supplier returns reference a `Purchase` with `status == RECEIVED` and one or more `PurchaseLine`s:
1. Validates `returned_quantity <= purchase_line.remaining_quantity` (`INSUFFICIENT_RECEIPT_QUANTITY`) so previously sold or consumed stock **cannot** be returned to the supplier.
2. Deducts `PurchaseLine.remaining_quantity` and `batch.sellable_quantity` atomically via `StockLedgerService.record_supplier_return` (`SUPPLIER_RETURN`).
3. Preserves original `purchase_line.unit_cost`, pro-rata `tax_amount`, `discount_amount`, and `line_total`.
4. Redacts unit cost and monetary totals from `STAFF` responses (`SupplierReturnReadPublic`).

---

## 5. Return & Inspection API Endpoints

| Method & Path | Permission | Role Access |
|---|---|---|
| `POST /api/v1/sales/{sale_id}/returns` | `returns:create` | `ADMIN`, `MANAGER`, `STAFF` *(redacted)* |
| `GET /api/v1/sales/{sale_id}/returns` | `returns:read` | `ADMIN`, `MANAGER`, `AUDITOR`, `STAFF` *(redacted)* |
| `GET /api/v1/returns/{return_id}` | `returns:read` | `ADMIN`, `MANAGER`, `AUDITOR`, `STAFF` *(redacted)* |
| `POST /api/v1/returns/{return_id}/inspect` | `returns:approve` | `ADMIN`, `MANAGER` only |
| `GET /api/v1/returns/{return_id}/inspection` | `returns:read` | `ADMIN`, `MANAGER`, `AUDITOR`, `STAFF` *(redacted)* |
| `POST /api/v1/purchases/{purchase_id}/returns` | `purchases:write` | `ADMIN`, `MANAGER` only |
| `GET /api/v1/purchases/{purchase_id}/returns` | `purchases:read` | `ADMIN`, `MANAGER`, `AUDITOR`, `STAFF` *(redacted)* |
