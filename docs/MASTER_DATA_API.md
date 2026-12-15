# Master Data API Specification (Medicines & Suppliers)

All endpoints are mounted under `/api/v1`, emit `X-Request-Id`, require a valid `Authorization: Bearer <access_token>`, and use the standard `ErrorResponse` envelope on errors.

---

## 1. Role Permissions

| Role | Medicines (`GET`) | Medicines (`POST`/`PATCH`) | Suppliers (`GET`) | Suppliers (`POST`/`PATCH`) |
|---|:---:|:---:|:---:|:---:|
| `ADMIN` | Yes | Yes | Yes | Yes |
| `MANAGER` | Yes | Yes | Yes | Yes |
| `STAFF` | Yes | **No (`403`)** | Yes | **No (`403`)** |
| `AUDITOR` | Yes | **No (`403`)** | Yes | **No (`403`)** |

> Historical records referenced by inventory or purchases cannot be deleted. Use `PATCH .../status` to deactivate records instead (`DELETE` endpoints are intentionally omitted).

---

## 2. Medicines (`/api/v1/medicines`)

### Endpoints
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/medicines` | List, search, filter, sort, and paginate medicines |
| `POST` | `/api/v1/medicines` | Create a new medicine (`201 Created`) |
| `GET` | `/api/v1/medicines/{medicine_id}` | Get medicine details (`200 OK`) |
| `PATCH` | `/api/v1/medicines/{medicine_id}` | Partially update medicine fields (`200 OK`) |
| `PATCH` | `/api/v1/medicines/{medicine_id}/status` | Activate or deactivate a medicine (`200 OK`) |

### Pagination, Search, Filtering & Sorting (`GET /api/v1/medicines`)
- `page` (int, default `1`, `>= 1`)
- `page_size` (int, default `25`, `1..100`)
- `search` (string, case-insensitive substring match against `name` and `generic_name`)
- `category` (string, exact case-insensitive match)
- `manufacturer` (string, exact case-insensitive match)
- `is_active` (boolean)
- `sort_by`: `name` (default), `medicine_code`, `generic_name`, `category`, `manufacturer`, `reorder_level`, `created_at`, `updated_at`
- `sort_dir`: `asc` (default) or `desc`

### Create Example (`POST /api/v1/medicines`)
**Request:**
```json
{
  "medicine_code": "MED-101",
  "name": "Dolo 650",
  "generic_name": "Paracetamol",
  "brand": "Dolo",
  "manufacturer": "Micro Labs",
  "category": "Analgesic",
  "dosage_form": "Tablet",
  "strength": "650mg",
  "unit_of_measurement": "strip",
  "barcode": "890100000101",
  "reorder_level": "15.000",
  "target_stock": "60.000",
  "is_active": true
}
```

**Response (`201 Created`):**
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "medicine_code": "MED-101",
  "name": "Dolo 650",
  "generic_name": "Paracetamol",
  "brand": "Dolo",
  "manufacturer": "Micro Labs",
  "category": "Analgesic",
  "dosage_form": "Tablet",
  "strength": "650mg",
  "unit_of_measurement": "strip",
  "barcode": "890100000101",
  "reorder_level": "15.000",
  "target_stock": "60.000",
  "is_active": true,
  "created_at": "2026-12-13T09:30:00Z",
  "updated_at": "2026-12-13T09:30:00Z"
}
```

### Status Toggle (`PATCH /api/v1/medicines/{medicine_id}/status`)
```json
{
  "is_active": false,
  "reason": "Discontinued pack size"
}
```

---

## 3. Suppliers (`/api/v1/suppliers`)

### Endpoints
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/suppliers` | List, search, filter, sort, and paginate suppliers |
| `POST` | `/api/v1/suppliers` | Create a supplier (`201 Created`) |
| `GET` | `/api/v1/suppliers/{supplier_id}` | Get supplier details (`200 OK`) |
| `PATCH` | `/api/v1/suppliers/{supplier_id}` | Partially update supplier fields (`200 OK`) |
| `PATCH` | `/api/v1/suppliers/{supplier_id}/status` | Activate or deactivate a supplier (`200 OK`) |

### Pagination, Search, Filtering & Sorting (`GET /api/v1/suppliers`)
- `page` (int, default `1`, `>= 1`)
- `page_size` (int, default `25`, `1..100`)
- `search` (string, case-insensitive substring match against `name`, `contact_person`, `phone`, `email`)
- `is_active` (boolean)
- `sort_by`: `name` (default), `created_at`, `updated_at`
- `sort_dir`: `asc` (default) or `desc`

### Create Example (`POST /api/v1/suppliers`)
**Request:**
```json
{
  "name": "Apex Pharma Distributors",
  "contact_person": "Suresh Menon",
  "phone": "+91-9811112222",
  "email": "orders@apexpharma.example",
  "address": "Andheri East, Mumbai",
  "gstin": "27AAACB1234C1Z5",
  "is_active": true
}
```

**Paginated List Response (`200 OK`):**
```json
{
  "items": [
    {
      "id": "7b9c3e12-1f45-4c88-b8e2-999999999999",
      "name": "Apex Pharma Distributors",
      "contact_person": "Suresh Menon",
      "phone": "+91-9811112222",
      "email": "orders@apexpharma.example",
      "address": "Andheri East, Mumbai",
      "gstin": "27AAACB1234C1Z5",
      "is_active": true,
      "created_at": "2026-12-13T09:32:00Z",
      "updated_at": "2026-12-13T09:32:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 25,
  "total_pages": 1
}
```

---

## 4. Error Responses

- **`401 UNAUTHENTICATED`:** Missing, expired, or invalid Bearer token.
- **`403 PERMISSION_DENIED`:** Role lacks required permission (e.g., `STAFF` or `AUDITOR` calling `POST`/`PATCH`).
- **`404 RESOURCE_NOT_FOUND`:** `medicine_id` or `supplier_id` does not exist.
- **`409 DUPLICATE_MEDICINE_CODE`:** `medicine_code` already exists (case-insensitive check).
```json
{
  "code": "DUPLICATE_MEDICINE_CODE",
  "message": "Medicine code 'MED-101' already exists.",
  "field_errors": [],
  "request_id": "req_01JEX9K2M8P4Q7"
}
```
- **`422 VALIDATION_ERROR`:** Invalid GSTIN format, negative `reorder_level`, binary float passed for Decimal, or blank required fields.
