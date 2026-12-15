# API Architecture & Contract Design (Stitch-Ready)

## 1. API Design Goals & Stitch Integration
Because the frontend will be generated/built later with **Google Stitch**, the backend acts as a **contract-first REST API** serving JSON over HTTPS:
- **Live OpenAPI 3.1 Schema:** FastAPI generates `/openapi.json`, `/docs`, and `/redoc` (disable Swagger UI in production if desired, or keep behind auth/internal network; export `openapi.json` as a build artifact for Stitch codegen/mocking).
- **Predictable Envelopes & Types:** Every collection uses uniform pagination; every error uses a single schema; enums and status strings are explicitly typed in Pydantic so Stitch UI components bind cleanly.
- **Zero UI Logic in API:** Responses return structured domain facts (`expiry_status: "CRITICAL"`, `days_remaining: 14`, `sellable_quantity: "25.000"`), leaving presentation styling to Stitch.

---

## 2. Versioning, Conventions & Serialization

### 2.1 Versioning Strategy
- **URI Path Versioning:** All endpoints live under `/api/v1/...` (plus unversioned `/healthz` and `/readyz` probes).
- **Backward-Compatible Evolution:** Adding optional fields or new endpoints stays within `v1`. Breaking changes (renaming fields, altering semantics) require `/api/v2/` with documented deprecation headers (`Deprecation`, `Sunset`) on `v1`.

### 2.2 Data Formatting & Validation (Pydantic v2)
- **Timestamps:** ISO-8601 UTC (`2026-12-13T09:05:30Z`).
- **Dates (Expiry / Business Date):** `YYYY-MM-DD` (`date` only, never datetime).
- **Monetary & Quantity Values:** Serialized as **decimal strings** (e.g., `"24.50"`, `"10.000"`) in JSON responses to prevent JavaScript IEEE-754 `Number` precision loss; inputs accept decimal strings or numbers validated strictly into Python `Decimal` with scale bounds (`<= 4` decimal places for money, `<= 3` for quantity).
- **Identifiers:** UUID v4/v7 strings.
- **Correlation Header:** Every request accepts optional `X-Request-Id` (generated if absent) and echoes `X-Request-Id` in response headers and error bodies.

### 2.3 Standard Response & Pagination Envelopes
- **Single Resource:** Returned directly as the resource JSON object (or `{ "data": ... }` — **Decision:** direct resource objects for single items + `{ "items": [...], "total": N, "page": 1, "page_size": 25, "total_pages": M }` for paginated lists, which integrates cleanly with FastAPI OpenAPI generators and REST clients).
- **Pagination Query Params:** `page` (default `1`, min `1`), `page_size` (default `25`, max `100`), `sort_by`, `sort_dir` (`asc` | `desc`).

### 2.4 Standard Error Envelope
All `4xx` / `5xx` errors return:
```json
{
  "code": "INSUFFICIENT_STOCK",
  "message": "Requested quantity (15) exceeds available sellable stock (10) for Paracetamol 500mg.",
  "field_errors": [
    {
      "field": "items[0].quantity",
      "code": "INSUFFICIENT_STOCK",
      "message": "Available sellable stock is 10.000."
    }
  ],
  "request_id": "req_01JEX9K2M8P4Q7"
}
```

**Canonical HTTP Status & Error Code Mapping:**
| HTTP Status | Error `code` Examples | Meaning |
|---|---|---|
| `400` | `INVALID_BUSINESS_DATE`, `RETURN_EXCEEDS_SOLD` | Semantic domain rule failure |
| `401` | `UNAUTHENTICATED`, `TOKEN_EXPIRED`, `INVALID_CREDENTIALS` | Missing/invalid auth |
| `403` | `PERMISSION_DENIED`, `ACCOUNT_LOCKED` | Authenticated but unauthorized |
| `404` | `RESOURCE_NOT_FOUND` | Missing medicine, batch, sale, etc. |
| `409` | `DUPLICATE_REFERENCE`, `DUPLICATE_SKU`, `IDEMPOTENCY_CONFLICT`, `CONCURRENT_MODIFICATION`, `ALREADY_DECIDED` | Uniqueness or state-transition conflict |
| `422` | `VALIDATION_ERROR`, `INSUFFICIENT_STOCK`, `NO_ELIGIBLE_BATCH`, `REASON_REQUIRED` | Input schema or inventory invariant violation |
| `429` | `RATE_LIMIT_EXCEEDED` | Login/assistant rate limit hit |
| `500` | `INTERNAL_ERROR` | Unhandled server error (no stack trace exposed) |

### 2.5 Idempotency Protocol
- Mutating transaction endpoints (`POST /purchases`, `POST /sales`, `POST /sales/{id}/reverse`, `POST /returns`, `POST /returns/{id}/decision`, `POST /stock-adjustments`, `POST /imports/{entity}/commit`) accept header `Idempotency-Key: <uuid>`.
- Same `(actor_user_id, endpoint, key)` + identical SHA-256 request body hash -> replays the original HTTP status and JSON body without re-executing mutations.
- Same key + **different** request payload -> `409 IDEMPOTENCY_CONFLICT`.

---

## 3. Complete Endpoint Catalog (`/api/v1`)

*Legend for minimum permissions: `AUTH` = any authenticated user; detailed RBAC matrix in `SECURITY_REVIEW.md`.*

### 3.1 Health & Auth & Users & Settings
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/healthz` | Public | Liveness probe (app process up) |
| `GET` | `/readyz` | Public (internal/protected details) | Readiness probe (DB connectivity check) |
| `POST` | `/api/v1/auth/login` | Public (rate-limited) | Authenticate, issue access token + refresh cookie |
| `POST` | `/api/v1/auth/refresh` | Valid refresh token | Rotate refresh token & issue new access token |
| `POST` | `/api/v1/auth/logout` | `AUTH` | Revoke refresh token |
| `GET` | `/api/v1/auth/me` | `AUTH` | Current user profile & effective permissions |
| `POST` | `/api/v1/auth/change-password` | `AUTH` | Change own password (revokes old sessions) |
| `GET` | `/api/v1/users` | `users:read` (`ADMIN`) | List users |
| `POST` | `/api/v1/users` | `users:manage` (`ADMIN`) | Create user with role |
| `PATCH` | `/api/v1/users/{id}` | `users:manage` (`ADMIN`) | Update role or `is_active` status |
| `GET` | `/api/v1/settings` | `AUTH` | Read pharmacy timezone, expiry thresholds, policy |
| `PATCH` | `/api/v1/settings` | `settings:manage` (`ADMIN`) | Update pharmacy config (audited) |

### 3.2 Master Data: Medicines & Suppliers
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/medicines` | `medicines:read` | Search/filter by name, SKU, barcode, category, active |
| `POST` | `/api/v1/medicines` | `medicines:write` | Create medicine (warns on near-duplicate name+strength) |
| `GET` | `/api/v1/medicines/{id}` | `medicines:read` | Medicine detail + aggregated sellable/quarantined stock |
| `PATCH` | `/api/v1/medicines/{id}` | `medicines:write` | Update medicine or deactivate (`is_active=false`) |
| `GET` | `/api/v1/suppliers` | `suppliers:read` | Search/list suppliers |
| `POST` | `/api/v1/suppliers` | `suppliers:write` | Create supplier |
| `GET` | `/api/v1/suppliers/{id}` | `suppliers:read` | Supplier detail + recent purchases summary |
| `PATCH` | `/api/v1/suppliers/{id}` | `suppliers:write` | Update or deactivate supplier |

### 3.3 Purchases, Batches & Stock
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/purchases` | `purchases:read` | List purchases (filter by date, supplier, invoice, status) |
| `POST` | `/api/v1/purchases` | `purchases:create` | Create and post purchase + batches + ledger receipts atomically |
| `GET` | `/api/v1/purchases/{id}` | `purchases:read` | Purchase detail with line items and supplier snapshot |
| `GET` | `/api/v1/batches` | `batches:read` | Filter batches by medicine, supplier, status, expiry window (`purchase_cost` redacted for `STAFF`) |
| `GET` | `/api/v1/batches/{id}` | `batches:read` | Batch detail + chronological `stock_ledger` movements |
| `POST` | `/api/v1/batches/{id}/block` | `batches:block` | Block batch (moves sellable -> blocked or sets status `BLOCKED`, requires reason) |
| `POST` | `/api/v1/batches/{id}/unblock` | `batches:block` | Unblock batch (requires reason, audited) |
| `GET` | `/api/v1/stock` | `stock:read` | Medicine-level stock summary (`sellable`, `quarantined`, `blocked`, `expired`, `low_stock_flag`) |

### 3.4 Sales, Returns & Adjustments
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/sales` | `sales:read` | List sales by date range, operator, reference |
| `GET` | `/api/v1/sales/{id}` | `sales:read` | Sale detail with batch allocations (`unit_cost_snapshot` redacted for `STAFF`) |
| `POST` | `/api/v1/sales/preview` | `sales:create` | Dry-run FEFO allocation preview (non-locking, non-mutating) |
| `POST` | `/api/v1/sales` | `sales:create` | Validate, lock batches, FEFO-allocate, and post sale atomically |
| `POST` | `/api/v1/sales/{id}/reverse` | `sales:reverse` | Void/reverse a posted sale (restores sellable or quarantine per policy, requires reason) |
| `GET` | `/api/v1/returns` | `returns:read` | List returns (filter by `inspection_status`: `PENDING_INSPECTION`, etc.) |
| `GET` | `/api/v1/returns/{id}` | `returns:read` | Return detail |
| `POST` | `/api/v1/returns` | `returns:create` | Record sale return into `QUARANTINE` bucket |
| `POST` | `/api/v1/returns/{id}/decision` | `returns:approve` | Manager decision: `RESTOCK` (if non-expired) or `DISPOSE` |
| `POST` | `/api/v1/stock-adjustments` | `stock:adjust` | Record `DAMAGE`, `WRITE_OFF`, or `CORRECTION` (mandatory reason) |

### 3.5 Alerts, Dashboard, Reports, Imports, Reconciliation, Audit, AI
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | `dashboard:read` | KPI counts, previews, `generated_at` timestamp |
| `GET` | `/api/v1/alerts/expiry` | `alerts:read` | Filterable expired / critical / warning batches |
| `GET` | `/api/v1/alerts/low-stock` | `alerts:read` | Medicines where `sellable <= reorder_level` + suggested reorder qty |
| `GET` | `/api/v1/reports/{report_type}` | `reports:read` | Query `stock-on-hand`, `expiry`, `purchases`, `sales`, `movements` (`purchase_cost` gated) |
| `GET` | `/api/v1/reports/{report_type}/export` | `reports:export` | Stream sanitized CSV or XLSX file |
| `GET` | `/api/v1/imports/template/{entity}` | `imports:execute` | Download CSV/XLSX import template (`medicines`, `suppliers`, `opening-stock`) |
| `POST` | `/api/v1/imports/{entity}/validate` | `imports:execute` | Upload & dry-run validate rows; returns `import_token` + row-level errors |
| `POST` | `/api/v1/imports/{entity}/commit` | `imports:execute` | Transactional commit of validated import |
| `POST` | `/api/v1/reconciliation/run` | `reconciliation:run` | Compare batch buckets vs `stock_ledger` sums |
| `GET` | `/api/v1/audit-events` | `audit:read` | Filterable read-only audit log |
| `POST` | `/api/v1/assistant/query` | `assistant:query` | Feature-flagged read-only AI assistant (Phase 6) |

---

## 4. Key Request / Response Contracts

### 4.1 Sale Post (`POST /api/v1/sales`)
**Request:**
```json
{
  "reference_number": "SALE-20261213-0042",
  "items": [
    {
      "medicine_id": "2c9f1a4b-6e8b-4a3a-9e0e-111111111111",
      "quantity": "5.000",
      "unit_price": "24.5000",
      "discount_amount": "0.0000"
    },
    {
      "medicine_id": "8a4d2c10-91b2-4e77-a211-222222222222",
      "quantity": "2.000",
      "unit_price": "120.0000",
      "discount_amount": "10.0000",
      "batch_override": {
        "batch_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
        "reason": "Customer requested intact outer carton batch"
      }
    }
  ],
  "notes": "Counter sale"
}
```
*(Note: `business_date` is computed authoritatively on the server from `pharmacy_settings.timezone` rather than trusting a client-supplied date.)*

**Response (`201 Created`):**
```json
{
  "transaction_id": "a9b1c2d3-4e5f-4a6b-8c9d-000000000099",
  "reference_number": "SALE-20261213-0042",
  "business_date": "2026-12-13",
  "status": "POSTED",
  "subtotal": "362.5000",
  "discount_total": "10.0000",
  "tax_total": "0.0000",
  "grand_total": "352.5000",
  "allocations": [
    {
      "medicine_id": "2c9f1a4b-6e8b-4a3a-9e0e-111111111111",
      "batch_id": "b1111111-1111-4111-8111-111111111111",
      "batch_number": "B-2026-01",
      "expiry_date": "2027-02-15",
      "quantity": "3.000",
      "fefo_overridden": false
    },
    {
      "medicine_id": "2c9f1a4b-6e8b-4a3a-9e0e-111111111111",
      "batch_id": "b2222222-2222-4222-8222-222222222222",
      "batch_number": "B-2026-04",
      "expiry_date": "2027-06-30",
      "quantity": "2.000",
      "fefo_overridden": false
    },
    {
      "medicine_id": "8a4d2c10-91b2-4e77-a211-222222222222",
      "batch_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
      "batch_number": "C-99",
      "expiry_date": "2027-09-01",
      "quantity": "2.000",
      "fefo_overridden": true
    }
  ],
  "posted_at": "2026-12-13T09:05:30Z"
}
```

### 4.2 Return Decision (`POST /api/v1/returns/{id}/decision`)
**Request:**
```json
{
  "decisions": [
    {
      "return_line_id": "77777777-7777-4777-8777-777777777777",
      "decision": "APPROVED_RESTOCK",
      "reason": "Blister pack unopened, seal intact, expiry > 6 months"
    }
  ]
}
```

### 4.3 Role-Based Response Projection
- `batches` and `reports` schemas use separate response models or dynamic serializer context: `ADMIN`, `MANAGER`, and `AUDITOR` receive `purchase_cost` and margin figures; `STAFF` receives `selling_price` and quantities with `purchase_cost: null` (omitted from payload).
