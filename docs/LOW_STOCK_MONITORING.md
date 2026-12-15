# Low-Stock Monitoring Specification

## 1. Medicine Availability & Classification

Low-stock evaluation aggregates eligible sellable inventory per medicine via SQL `GROUP BY` (`ReportsService._query_medicine_stock_aggregates`) using pure domain helper `classify_stock_health` ([app/domain/stock.py](file:///Users/mdabdulrehman/Downloads/pharmaweb/app/domain/stock.py)).

$$\text{available\_sellable\_quantity} = \sum_{\substack{\text{status} = \text{ACTIVE} \\ \text{expiry\_date} \ge \text{business\_date}}} \text{batch.sellable\_quantity}$$

Explicitly **excluded** from `available_sellable_quantity` (while still reported transparently for auditability):
- `expired_sellable_quantity` (`expiry_date < business_date`)
- `quarantined_quantity`
- `blocked_quantity` (both `BLOCKED` batch stocks and `blocked_quantity` buckets)

| Classification (`StockHealthStatus`) | Rule | Meaning |
|---|---|---|
| `OUT_OF_STOCK` | `available_sellable_quantity <= 0` | No eligible non-expired sellable units remain |
| `LOW_STOCK` | `0 < available_sellable_quantity <= reorder_level` | Eligible sellable stock is at or below `Medicine.reorder_level` |
| `ADEQUATE` | `available_sellable_quantity > reorder_level` | Above configured reorder threshold |

When `Medicine.target_stock` is configured, `suggested_reorder_quantity = max(target_stock - available_sellable_quantity, 0)`. Because evaluation is dynamic and stateless, repeated API calls never generate duplicate alert rows.

---

## 2. Endpoint (`GET /api/v1/reports/low-stock`)

- **Permission:** `alerts:read` (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`).
- Supports filtering by `status` (`OUT_OF_STOCK`, `LOW_STOCK`, `ADEQUATE`), `category`, `search`, `include_inactive`, and deterministic pagination (`page`, `page_size`).
