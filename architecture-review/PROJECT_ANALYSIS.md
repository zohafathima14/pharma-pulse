# Project Analysis & Documentation Audit

## 1. Project Understanding

### 1.1 Product Purpose & Scope
The **Pharmacy Stock & Expiry Monitor** is a production-oriented pharmacy inventory and operations system designed to eliminate blind spots in batch-level stock control, prevent dispensing of expired or quarantined medicines, minimize stockouts, and maintain an auditable record of all inventory movements.

**Core MVP Scope (Single Pharmacy Location):**
- **Master Data Management:** Medicine catalogue (SKU, name, strength, dosage form, pack/unit, barcode, category, reorder level, target stock) and supplier directory.
- **Purchase & Batch Intake:** Recording supplier invoices with batch number, expiry date, received quantity, and unit cost; creating/updating batch balances and immutable ledger receipts.
- **FEFO Sales & Stock Control:** Selling medicines with automatic First-Expiry-First-Out (FEFO) batch allocation, strict exclusion of expired, blocked, and quarantined stock, and atomic insufficient-stock protection.
- **Returns & Quarantine Workflow:** Capturing customer returns into an isolated quarantine state until an authorized manager inspects and approves either restocking or disposal.
- **Adjustments, Reversals & Write-Offs:** Correcting posted transactions via reversals and recording damaged, missing, or expired write-offs with mandatory reason codes and audit trails.
- **Expiry & Low-Stock Intelligence:** Dynamic classification (`EXPIRED`, `CRITICAL`, `WARNING`, `OK`) against configurable thresholds and pharmacy business date, plus low-stock detection with informational reorder suggestions.
- **Reporting & Data Exchange:** Filterable stock-on-hand, expiry, purchase, sales, and movement reports with CSV/XLSX export and row-validated bulk import.
- **Security & Auditability:** Role-based access control (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`) and append-only audit logging for sensitive actions.
- **Optional AI Assistance (Phase 6):** Read-only, non-authoritative assistant for natural-language inventory queries, expiry summaries, reorder drafts, and report explanations.

**Explicit Non-Goals (MVP):**
- Clinical decision support, prescription authoring, drug interaction checking, or dosage/substitution advice.
- Automated procurement/supplier payment execution or external accounting/ERP sync.
- Multi-branch stock transfers (deferred to Phase 8).
- Autonomous AI stock mutations or automated purchase order placement.

### 1.2 Core Business Workflows
1. **First-Time Setup:** Admin configures pharmacy profile, timezone, business-date policy, expiry alert thresholds, user accounts/roles, medicine/supplier masters, and opening stock import with reconciliation summary.
2. **Purchase Receiving:** Staff/Manager selects supplier, enters invoice metadata and line items (medicine, batch number, expiry date, quantity, unit cost), validates dates/duplicates, and atomically posts purchase + batch + `RECEIPT` ledger entry.
3. **Sale (FEFO):** Operator searches/scans medicine, views sellable batch stock, previews FEFO allocation across eligible batches (`expiry_date >= business_date`, `ACTIVE`, unblocked, non-quarantined), and atomically posts sale + sale lines + `SALE` ledger deductions. Optional batch override requires elevated permission and recorded reason.
4. **Return & Quarantine Inspection:** Staff records return (referencing original sale when available); units enter quarantine (`RETURN_TO_QUARANTINE`) without increasing sellable stock. Authorized Manager inspects and approves restock (`RETURN_RESTOCK`) or disposal (`WRITE_OFF`/`DAMAGE`), logged to audit history.
5. **Expiry Follow-Up:** Manager reviews expired/critical/warning batches filtered by window, supplier, or medicine, and executes block/quarantine or write-off actions with mandatory confirmation and reason.
6. **Low-Stock Follow-Up:** Manager reviews medicines at or below `reorder_level`, inspects suggested reorder quantity (`max(0, target_stock - available_sellable)`), and manually initiates a purchase record.
7. **Stock Reconciliation:** Periodic or on-demand check verifying that every batch's snapshot quantity equals the sum of its `stock_ledger` entries, alerting administrators on any discrepancy without rewriting history.

### 1.3 Non-Negotiable Business Rules
1. Inventory is tracked by **medicine and batch**, never solely by medicine aggregate.
2. Every stock change creates an **immutable `stock_ledger` transaction**; balances are never silently overwritten.
3. Sales allocate via **FEFO by default** (earliest expiry date, then received date, then batch ID).
4. **Expired batches must never be sold** (`expiry_date < pharmacy_business_date`).
5. **Blocked and quarantined stock must never be treated as sellable.**
6. **Stock must never become negative** under any single or concurrent request.
7. **Returns must enter quarantine** and remain non-sellable until authorized approval.
8. **Stock adjustments require a mandatory reason and authorized user.**
9. **Financial values must use decimal-safe calculations** (`Decimal` / SQL `NUMERIC`), never IEEE-754 float.
10. **All sensitive operations must be auditable** in an append-only `audit_events` store.
11. **AI agents must never mutate inventory or commit purchases**; deterministic backend logic is authoritative.

---

## 2. Documentation Audit: Inconsistencies, Gaps & Risks

A recursive audit of all 18 files in `pharmacy_stock_expiry_monitor_docs/` uncovered the following issues that must be resolved prior to implementation.

### 2.1 Contradictions Between Documents

| ID | Issue | Source Documents | Impact | Proposed Resolution |
|---|---|---|---|---|
| **C-01** | **Streamlit Monolith vs. Decoupled API Architecture** | `README.md`, `TRD.md` (§2, §5), `API_SPEC.md`, `DEPLOYMENT_OPERATIONS.md` vs. Google Stitch frontend plan | `TRD.md` specifies Streamlit UI calling Python modules directly (`app/ui/`) and Streamlit session auth, conflicting with a separate Stitch frontend requiring stateless REST APIs from Day 1. | Adopt **FastAPI** as the mandatory backend interface from Phase 1 (`ADR-001`). Remove `app/ui/` from backend scope and expose `/api/v1/*` JSON endpoints with OpenAPI docs. |
| **C-02** | **Partial Quarantine vs. Single Batch Status & Quantity** | `PRD.md` (§7 FR-06, §8) vs. `DATABASE_SCHEMA.md` (§2 `batches`) | `PRD.md` states *"Sellable quantity = physical minus blocked/quarantined"* and returns enter quarantine. `DATABASE_SCHEMA.md` only has `current_quantity` and one row-level `status` (`ACTIVE/BLOCKED/QUARANTINED/...`). Returning 2 units of a batch with 50 sellable units would either block all 50 units or leak returned units into sellable stock. | Track `sellable_quantity`, `quarantined_quantity`, and `blocked_quantity` explicitly on `batches` (or separate `stock_bucket` in `stock_ledger`), plus a dedicated `sale_returns` workflow (`ADR-004`). |
| **C-03** | **Batch Uniqueness vs. Duplicate Warning & Multi-Purchase Costs** | `PRD.md` (FR-03 vs. §8) vs. `DATABASE_SCHEMA.md` (§2 `batches`) | `FR-03` asks to *warn* on duplicate `(medicine_id, batch_number)` while `PRD §8` and `DATABASE_SCHEMA.md` mandate a *unique constraint* on `(medicine_id, batch_number)`. Receiving a second shipment of the same batch at a different unit cost would fail or overwrite historical `purchase_cost`. | Enforce `UNIQUE(medicine_id, batch_number)` as the canonical batch record, store per-receipt unit cost on `purchase_lines` (and weighted average or latest cost on `batches`), and require explicit "add to existing batch" confirmation if batch already exists with matching expiry date (reject if expiry date differs!). |
| **C-04** | **Persisted `EXPIRED` Status vs. Dynamic Business-Date Rule** | `DATABASE_SCHEMA.md` (`batches.status`) vs. `TRD.md` (§6.1), `MEMORY_ARCHITECTURE.md` (§7) | If `EXPIRED` is only flipped by a background scheduler, a sale occurring after midnight before the job runs could sell expired medicine. | Never rely on persisted `status` to detect expiry. Compute `is_expired = expiry_date < current_business_date` dynamically in all sellable/FEFO queries. Keep `batches.status` for manual operational states (`ACTIVE`, `BLOCKED`, `CLOSED`). |
| **C-05** | **Supplier Snapshot Preservation vs. Schema Normalization** | `PRD.md` (FR-02) vs. `DATABASE_SCHEMA.md` (§1, §2) | `FR-02` requires preserving supplier details on historical purchases if the supplier master is edited. `DATABASE_SCHEMA.md` has no `purchases` header table and no snapshot columns, and puts `supplier_id` only on `purchase_lines`. | Introduce a `purchases` header table with `supplier_id` FK and `supplier_snapshot_json` (name, business ID, contact at time of purchase), and add `supplier_id` on `batches` for expiry reporting (`FR-07`). |
| **C-06** | **FEFO Override Capability vs. API/TRD Specs** | `PRD.md` (FR-05) vs. `TRD.md` (§6.2), `API_SPEC.md`, `USER_FLOWS.md` (§3) | `FR-05` explicitly allows permitted users to select another eligible batch with a reason, but `API_SPEC.md` sale payload has no `batch_id` or `override_reason`, and `TRD` only describes strict FEFO. | Support optional `batch_override: {batch_id, reason}` on sale line items, restricted to `MANAGER`/`ADMIN` (`sales:override_fefo`), validated for eligibility, and recorded in `sale_lines` + `audit_events`. |
| **C-07** | **Single-Location MVP vs. Nullable `location_id` Unique Index** | `PRD.md` (§4, §11) vs. `TRD.md` (§6.2), `DATABASE_SCHEMA.md` (§2) | `DATABASE_SCHEMA.md` includes `location_id` in `reorder_settings` and `batches` uniqueness. In both SQLite and PostgreSQL, `UNIQUE(medicine_id, batch_number, NULL)` treats `NULL != NULL`, allowing duplicate batches! | Omit `location_id` from MVP schema; enforce `UNIQUE(medicine_id, batch_number)`. Add non-null `location_id` via Alembic migration only when multi-branch is implemented in Phase 8. |
| **C-08** | **Runtime Settings in `.env` vs. Admin UI Configuration** | `TRD.md` (§8) vs. `USER_FLOWS.md` (§1), `SCREEN_SPECIFICATIONS.md` (§10) | Thresholds (`EXPIRY_WARNING_DAYS`, `PHARMACY_TIMEZONE`) are shown as `.env` vars in `TRD.md`, yet Admins must configure them via UI/API (`User Flow §1`). | Store mutable pharmacy settings in a `pharmacy_settings` DB table, seeded from `.env` defaults on first startup, and editable via `PATCH /api/v1/settings` with audit logging. |

### 2.2 Incomplete Database Relationships & Missing Entities

| ID | Gap | Impact | Proposed Resolution |
|---|---|---|---|
| **D-01** | **Missing `purchases` and `sales` header tables** | `DATABASE_SCHEMA.md` shows `purchases` in the ER diagram but omits it from table definitions; `transactions` lacks `supplier_id`, invoice metadata, and monetary totals (`subtotal`, `tax_total`, `discount_total`, `grand_total`). | Add `purchases` and `sales` header tables (1-to-1 with `transactions` or extending `transactions`) to cleanly store supplier invoice number/date, supplier snapshot, and invoice totals. |
| **D-02** | **Missing `sale_returns` & `sale_return_lines` tables** | `API_SPEC.md` defines `POST /api/v1/returns/{id}/decision`, but no return entity exists in `DATABASE_SCHEMA.md`. Cannot enforce `return_qty <= sold_qty` or prevent double-approval of the same return. | Add `sale_returns` and `sale_return_lines` tables tracking `sale_line_id`, `batch_id`, `quantity`, `inspection_status` (`PENDING`, `RESTOCKED`, `DISPOSED`), `inspected_by`, and `decision_reason`. |
| **D-03** | **Misplaced `idempotency_key` on `stock_ledger`** | `DATABASE_SCHEMA.md` puts unique `idempotency_key` on `stock_ledger`. A multi-line sale or FEFO split creates *multiple* ledger rows per request, causing a false unique violation on row #2. | Create a dedicated `idempotency_records` table keyed by `(actor_user_id, endpoint, idempotency_key)` storing `request_hash`, `http_status`, and `response_body`. |
| **D-04** | **Missing `pharmacy_settings` & `role_permissions` structure** | No persistence for pharmacy timezone, alert thresholds, or explicit permission definitions. | Add `pharmacy_settings` table; define deterministic RBAC permission mapping in code (or DB-backed roles if custom roles are required later). |
| **D-05** | **Ambiguous PK Types and Quantity Types** | `DATABASE_SCHEMA.md` writes `UUID / integer` and `decimal/integer` interchangeably. | Standardize on `UUID` (or `BIGINT` — see `DATABASE_DESIGN_REVIEW.md`) and `NUMERIC(12, 3)` for quantities (or `INTEGER` if strictly discrete packs — flagged for approval) and `NUMERIC(12, 4)` for currency. |

### 2.3 Missing API Contracts

The following capabilities required by `PRD.md`, `USER_FLOWS.md`, and `SCREEN_SPECIFICATIONS.md` have **no endpoints** in `API_SPEC.md`:
- **Authentication & Session:** Login, token refresh, logout, current user (`/auth/me`), change password.
- **Users & Settings:** User CRUD/deactivation (`FR-11`), pharmacy settings read/update (`User Flow §1`).
- **Master Data Gaps:** `GET/PATCH /suppliers/{id}`, medicine/supplier deactivation.
- **Batch Operations:** `GET /batches/{id}` (with ledger history), `POST /batches/{id}/block`, `POST /batches/{id}/unblock`.
- **Transaction Read & Reversal Flows:** `GET /purchases`, `GET /purchases/{id}`, `GET /sales`, `GET /sales/{id}`, `POST /sales/preview` (FEFO preview for UI), `POST /sales/{id}/reverse`, `GET /returns`, `GET /returns/{id}`.
- **Dashboard & Operations:** `GET /dashboard/summary`, `GET /health`, `POST /reconciliation/run`.
- **Import / Export:** Template download, upload validation preview, transactional commit, and CSV/XLSX report export streaming.
- **AI Assistant:** Feature-flagged `POST /assistant/query` endpoint.

### 2.4 Concurrency & Data Consistency Risks

| ID | Risk | Scenario | Resolution |
|---|---|---|---|
| **R-01** | **FEFO Concurrent Oversell (Race Condition)** | Two sales run simultaneously for the last 5 units of Batch A; both read `5` and both deduct `5`, resulting in `-5`. | PostgreSQL: `SELECT ... FOR UPDATE` on candidate batches, locking in deterministic `(medicine_id, batch_id)` order to prevent multi-item deadlocks. SQLite: `BEGIN IMMEDIATE` + `busy_timeout`. Enforce DB `CHECK (sellable_quantity >= 0)`. |
| **R-02** | **Idempotency Concurrent Race** | Two identical retried requests pass an initial `SELECT` check before either commits. | Claim the idempotency row inside the DB transaction via `INSERT ... ON CONFLICT` / `IntegrityError` handling before executing business mutations. |
| **R-03** | **SQLite Foreign Keys Disabled by Default** | SQLite ignores `FOREIGN KEY` constraints unless `PRAGMA foreign_keys = ON` is set per connection. | Register a SQLAlchemy `connect` event listener executing `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and `PRAGMA busy_timeout=5000` on SQLite connections. |
| **R-04** | **Snapshot vs. Ledger Drift** | A developer updates `batches.sellable_quantity` directly without a `stock_ledger` row. | Restrict all balance mutations to a single `LedgerService` internal method; verify via unit tests, reconciliation job, and PostgreSQL triggers where applicable. |
| **R-05** | **Server Timezone vs. Pharmacy Business Date** | Server runs in UTC (`date.today()` in UTC differs from `Asia/Kolkata` for 5.5 hours daily), misclassifying expiry dates near midnight. | Always compute `business_date` from `datetime.now(ZoneInfo(pharmacy_settings.timezone)).date()`. |

### 2.5 Security Weaknesses

- **No RBAC Permission Matrix or Cost Redaction:** Counter `STAFF` should not view supplier `purchase_cost` or wholesale margins, yet `API_SPEC.md` and `DATABASE_SCHEMA.md` have no field-level projection or explicit role-to-endpoint matrix.
- **CSV Formula Injection & XLSX DoS:** `FR-09`/`FR-12` CSV/XLSX exports and imports lack formula-prefix sanitization (`=`, `+`, `-`, `@`) and upload size/row-count/MIME protections.
- **Append-Only Enforcement Gap:** `audit_events` and `stock_ledger` immutability is only stated in prose, with no ORM/DB-level protections against accidental `UPDATE`/`DELETE`.
- **Auth Lifecycle Gaps:** Missing rate-limiting specs, account lockout, refresh token revocation, and safe initial admin bootstrap.

### 2.6 Unnecessary Architectural Complexity

- **Redis & Celery (`MEMORY_ARCHITECTURE.md`, `SYSTEM_ARCHITECTURE.md`):** Premature for a single-pharmacy inventory backend. Adds 2–3 extra stateful services and creates stale-stock cache hazards. Remove for MVP/Release 1; use indexed SQL queries + optional short in-process TTL cache for read-only dashboard cards + lightweight CLI/APScheduler job for alert snapshots/reconciliation.
- **6 Separate AI Agents (`AGENT_ARCHITECTURE.md`):** Maintaining 6 specialized LLM prompts and multi-agent routing adds latency and hallucination surface. Consolidate into a single feature-flagged Coordinator/Assistant using narrow deterministic read-only service tools.
- **NumPy (`TRD.md`):** Unnecessary dependency for MVP inventory arithmetic; SQL + Python `Decimal` handles all aggregations without float64 precision loss.

---

## 3. Uncertainties Requiring Policy Confirmation

Before development begins, the following pharmacy-domain policies are ambiguous in the documentation and require explicit sign-off (never guess in regulated inventory):

1. **Expiry-Day Dispensing Policy (`PRD §8`, `DATA_DICTIONARY.md`):** Can a medicine whose `expiry_date == business_date` still be sold on that day (expired only when `expiry_date < business_date`), or is it blocked starting on the expiry date (`expiry_date <= business_date`)? *(Docs suggest `< business_date`, marked for confirmation.)*
2. **Month/Year (`MM/YYYY`) Expiry Input Convention:** Many medicine packs only print `MM/YYYY`. Should intake UI/API require full `YYYY-MM-DD` (converting `MM/YYYY` to the last calendar day of that month, or 1st of month)?
3. **Quantity Unit Policy (`DATA_DICTIONARY.md`):** Are quantities strictly discrete integers (tablets/strips/bottles) or fractional decimals (e.g., `0.5` strip / liquid mL)?
4. **Tax, Discount & Invoice Numbering (`PRD §11`):** Are discounts flat amounts or percentages? Is GST/VAT line-level or header-level required in MVP? Are sale invoice numbers auto-generated sequentially?
5. **Same-Batch Re-Receipt Cost Policy:** If the same `(medicine_id, batch_number)` is received across two invoices with different unit costs, should the system reject it, update via weighted average cost, or block differing unit costs?
6. **Customer / Patient Data (`PRD §11`, `SECURITY_PRIVACY.md`):** Confirm that MVP sales remain anonymous (no patient name/phone stored) to avoid healthcare privacy compliance overhead in Release 1.
