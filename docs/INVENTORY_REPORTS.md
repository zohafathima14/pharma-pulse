# Inventory Reporting Specification

## 1. Endpoints Overview (All Strictly Read-Only)

| Endpoint | Permission | Allowed Roles | Description |
|---|---|---|---|
| `GET /api/v1/reports/dashboard` | `dashboard:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` | Operational counts & unit totals |
| `GET /api/v1/reports/expiry` | `alerts:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` | Dynamic expiry categories & expired stock |
| `GET /api/v1/reports/low-stock` | `alerts:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` | Medicine availability vs `reorder_level` |
| `GET /api/v1/reports/inventory-valuation` | `costs:read` + `reports:read` | `ADMIN`, `MANAGER`, `AUDITOR` *(403 for `STAFF`)* | Receipt-cost valuation with explicit limitations |
| `GET /api/v1/reports/stock-movements` | `stock:read` | `ADMIN`, `MANAGER`, `STAFF`, `AUDITOR` | Paginated `StockLedger` movement report |

---

## 2. Dashboard Summary (`/api/v1/reports/dashboard`)

Separates **medicine counts**, **batch counts**, and **physical unit sums** cleanly:
- `total_active_medicines`: active medicine rows (`is_active == true`)
- `low_stock_medicine_count` / `out_of_stock_medicine_count`: active medicine health counts
- `total_active_batches`: `Batch.status == ACTIVE` with `total_physical_quantity > 0`
- `expired_batch_count` / `expiring_soon_batch_count`: physical-stock > 0 batches expired or within `upcoming_days`
- `total_sellable_units`: sum of `sellable_quantity` on non-expired `ACTIVE` batches
- `expired_sellable_units`, `total_quarantined_units`, `total_blocked_units`

---

## 3. Operational Inventory Valuation (`/api/v1/reports/inventory-valuation`)

- **Basis:** `FIFO_RECEIPT_LOT_COST_OPERATIONAL_ESTIMATE`
- **Disclaimer:** Operational receipt-cost estimate only — **not an audited financial/GAAP valuation**.
- **Bucket Provenance:**
  - `SELLABLE`: Valued strictly from `RECEIVED` `PurchaseLine.remaining_quantity * unit_cost` (reflecting purchases, sales, supplier returns, restocked customer returns, and lot adjustments). Unlinked adjustment surpluses (`unvalued_sellable_quantity`) carry no invented cost.
  - `QUARANTINED`: Valued from unsettled `SaleReturnAllocation` provenance (`unit_cost`). Any non-return quarantined stock appears in `unvalued_quarantined_quantity`.
  - `BLOCKED`: Units marked `DAMAGED` during return inspection retain `SaleReturnAllocation` cost provenance; manual `SELLABLE -> BLOCKED` transfers lacking per-lot provenance appear in `unvalued_blocked_quantity`.
- **RBAC:** Denied (`403 PERMISSION_DENIED`) for `STAFF`.

---

## 4. Stock Movement Report (`/api/v1/reports/stock-movements`)

Backed directly by immutable `StockLedger` rows using bulk reference-document loading (no N+1 queries).
- Supports filtering by `date_from`, `date_to` (evaluated in pharmacy business timezone), `medicine_id`, `batch_id`, `transaction_type`, `reference_type`, and `inventory_bucket`.
- Derives `source_bucket` and `destination_bucket`, resolves human-readable `reference_document` codes (`purchase_reference`, `sale_reference`, `return_reference`, `adjustment_reference`), includes `actor_username` and `balance_after`, and never exposes unit costs or COGS.
