# Implementation Roadmap (Backend-First + Stitch Handoff)

This roadmap translates `06-delivery/IMPLEMENTATION_PHASES.md` into small, independently testable backend tasks. Every task is complete only when its unit, integration, API, and security tests pass.

---

## Milestone Overview & Stitch Frontend Integration Point

| Milestone | Scope | Stitch Frontend Readiness |
|---|---|---|
| **M0 — Policy & Repo Setup** | Policy sign-off, project skeleton, DB/Alembic harness | — |
| **M1 — Auth, RBAC & Masters** | AuthN/AuthZ, users, settings, medicines, suppliers | OpenAPI auth + master schemas ready |
| **M2 — Purchases, Batches & Ledger** | Purchase intake, batch buckets, immutable ledger, reconciliation | OpenAPI purchase/batch schemas ready |
| **M3 — Sales (FEFO), Returns & Adjustments** | Locking FEFO sales, reversals, quarantine returns, adjustments | **Core API Contract Freeze** — Stitch UI build can begin against live OpenAPI |
| **M4 — Alerts & Dashboard** | Expiry classification, low-stock alerts, dashboard KPIs | Full operational UI integration ready |
| **M5 — Reports & Import/Export** | 5 reports, sanitized CSV/XLSX export, validated bulk imports | Complete MVP API surface |
| **M6 — Optional AI Assistant** | Feature-flagged read-only assistant + injection tests | Optional AI chat widget integration |
| **M7 — Production Hardening & Pilot** | Docker, Postgres CI, TLS, backups, restore drill | Production deployment |

---

## Phase 0 — Discovery & Project Skeleton

- **T0.1 Policy Sign-Off (Blocker):** Confirm open business rules (`PROJECT_ANALYSIS.md §3`: expiry-day inclusive/exclusive rule, `MM/YYYY` normalization, integer vs decimal quantities, tax/discount/invoice numbering, same-batch re-receipt cost rule).
  - *Acceptance:* Signed decisions recorded before writing domain rules.
- **T0.2 Backend Repository & Tooling Setup:** Initialize `pyproject.toml` (FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, Pytest, `ruff`, `mypy`), directory layout (`BACKEND_ARCHITECTURE.md §2`), `.env.example`, `/healthz`, `/readyz`, structured JSON logging with `X-Request-Id`.
  - *Test:* `GET /healthz` returns `200`; `ruff` & `pytest` run in CI.
- **T0.3 Database Engine, SQLite Parity & Alembic Setup:** Configure `core/database.py` with SQLite `PRAGMA foreign_keys=ON`, `WAL`, `busy_timeout=5000`, `UnitOfWork`, and Alembic `render_as_batch=True`.
  - *Test:* Integration test confirms FK violation raises `IntegrityError` on SQLite.

---

## Phase 1 — Foundation, Auth, RBAC & Master Data

- **T1.1 Core Foundation Migrations (`users`, `refresh_tokens`, `pharmacy_settings`, `audit_events`, `idempotency_records`):** Author Alembic migration 001 with `CHECK` constraints and indexes.
  - *Test:* `alembic upgrade head` & `downgrade -1` pass on both SQLite and PostgreSQL.
- **T1.2 Security Primitives & Bootstrap CLI:** Implement Argon2id password hashing, `PyJWT` access tokens, hashed refresh token rotation, and `python -m app.cli create-admin`.
  - *Test:* Unit tests for token expiry/tamper rejection; CLI creates active `ADMIN`.
- **T1.3 Auth Endpoints & Brute-Force Protection:** Implement `POST /auth/login`, `/refresh`, `/logout`, `GET /auth/me`, `/change-password`, rate limiting, account lockout, and `audit_events` emission.
  - *Test:* API tests verify generic `401` (no enumeration), lockout after 5 failures, refresh reuse revokes session.
- **T1.4 RBAC Matrix & User Management:** Implement `ActorContext` + `Permission` dependency guard and `/api/v1/users` endpoints (`ADMIN` only).
  - *Test:* Matrix tests verify `STAFF`/`MANAGER`/`AUDITOR` receive `403` on user management.
- **T1.5 Pharmacy Settings API:** Implement `GET/PATCH /api/v1/settings` (`timezone`, `expiry_warning_days`, `expiry_critical_days`, `expiry_inclusive_of_day`), business-date helper (`ZoneInfo`), and audit emission.
  - *Test:* Validation rejects `critical_days > warning_days`; audit row created on update.
- **T1.6 Medicine Catalogue Master (`/api/v1/medicines`):** Migration + model + service + endpoints (create, search by name/SKU/barcode, update, soft-deactivate, near-duplicate warning).
  - *Test:* Duplicate SKU returns `409`; `STAFF` receives `403` on `POST`/`PATCH`.
- **T1.7 Supplier Master (`/api/v1/suppliers`):** Migration + model + service + endpoints (create, search, detail, update, deactivate).
  - *Test:* API CRUD + RBAC tests pass.

---

## Phase 2 — Purchase Intake, Batches & Immutable Stock Ledger

- **T2.1 Batch, Transaction, Purchase & Ledger Schema:** Alembic migration for `medicines`/`suppliers` links -> `batches` (with `sellable_quantity`, `quarantined_quantity`, `blocked_quantity`, `CHECK >= 0`), `transactions`, `purchases`, `purchase_lines`, `stock_ledger` (plus Postgres append-only triggers).
  - *Test:* Negative quantity insert fails at DB `CHECK` constraint; Postgres trigger blocks `UPDATE`/`DELETE` on `stock_ledger`.
- **T2.2 StockLedgerService & Idempotency Handler:** Implement centralized `StockLedgerService` (sole mutator of batch buckets + ledger rows) and `IdempotencyService` (request hash check + conflict handling).
  - *Test:* Integration tests confirm mismatched `Idempotency-Key` payload returns `409`; matching key replays response without duplicate rows.
- **T2.3 Purchase Posting Service & API (`POST/GET /api/v1/purchases`):** Implement atomic purchase intake: supplier snapshot capture, invoice duplicate check, batch creation/addition (rejecting expired or mismatched-expiry duplicate batches), `RECEIPT` ledger entries, Decimal totals.
  - *Test:* `T-01` passes; simulated failure on line #2 rolls back entire purchase, batches, and ledger.
- **T2.4 Batch Inventory, Detail & Block/Unblock (`/api/v1/batches`):** Implement filtered listing (with cost redaction for `STAFF`), batch movement history, and `POST /batches/{id}/block` & `/unblock` (moving qty between `SELLABLE` and `BLOCKED` buckets or status + mandatory reason + audit).
  - *Test:* `STAFF` response omits `purchase_cost`; block without reason returns `422`.
- **T2.5 Reconciliation Service & CLI (`POST /api/v1/reconciliation/run`):** Implement ledger-sum vs batch-bucket comparison across `SELLABLE`, `QUARANTINE`, `BLOCKED`.
  - *Test:* `T-13` synthetic mismatch test accurately flags affected `batch_id` and delta.

---

## Phase 3 — FEFO Sales, Reversals, Returns & Stock Adjustments

- **T3.1 Pure Domain FEFO & Pricing Engine (`app/domain/fefo.py`, `pricing.py`):** Implement deterministic FEFO sorter (`expiry_date ASC`, `received_date ASC`, `id ASC`), eligibility filter (`status == ACTIVE`, `sellable > 0`, non-expired per `business_date`), optional batch override validation, and Decimal invoice math.
  - *Test:* Pure unit tests cover `T-04`, `T-05`, `T-06`, tie-breaking, and Decimal rounding.
- **T3.2 Sales Schema, FEFO Preview & Atomic Sale Posting (`/api/v1/sales/preview`, `/sales`):** Migration for `sales` and `sale_lines`. Implement deterministic `(medicine_id)` lock ordering (`FOR UPDATE` in Postgres / `BEGIN IMMEDIATE` in SQLite), `SALE` ledger deductions, `sales:override_fefo` permission gate, and `audit_events`.
  - *Test:* `T-02`, `T-03`, `T-04`, `T-05`, `T-06`; **multi-thread concurrency test on PostgreSQL proves zero overselling under parallel requests**.
- **T3.3 Sale Reversal Workflow (`POST /api/v1/sales/{id}/reverse`):** Implement atomic full sale reversal (`REVERSED` status on original transaction, linked `SALE_REVERSAL` transaction, positive ledger entries, mandatory reason, audit log).
  - *Test:* Reversing an already-reversed sale returns `409`; stock balances and ledger reconcile.
- **T3.4 Returns Quarantine & Inspection Workflow (`/api/v1/returns`, `/returns/{id}/decision`):** Migration for `sale_returns` and `sale_return_lines`. Implement `RETURN_TO_QUARANTINE` (`QUARANTINE` `+qty`) and Manager decision (`APPROVED_RESTOCK` -> moves `QUARANTINE` to `SELLABLE` only if non-expired & unblocked; `APPROVED_DISPOSAL` -> deducts `QUARANTINE`).
  - *Test:* `T-07`, `T-08`; cannot return more than sold; cannot approve same return twice (`409`).
- **T3.5 Stock Adjustments & Write-Offs (`POST /api/v1/stock-adjustments`):** Implement `DAMAGE`, `WRITE_OFF`, `CORRECTION` (requires `stock:adjust`, mandatory reason, prevents negative bucket balances, emits audit event).
  - *Test:* `T-10` (missing reason -> `422`); negative correction beyond balance rejected.

> **Milestone Gate (End of Phase 3):** Freeze `/openapi.json` core transaction contracts and begin **Google Stitch frontend design & integration**.

---

## Phase 4 — Expiry & Low-Stock Intelligence & Dashboard

- **T4.1 Pure Domain Expiry & Reorder Calculators (`app/domain/expiry.py`, `reorder.py`):** Implement `EXPIRED` / `CRITICAL` / `WARNING` / `OK` classification and `available_sellable <= reorder_level` + `suggested_reorder_qty`.
  - *Test:* `T-09` boundary tests (day `-1`, `0`, `critical`, `critical+1`, `warning`, `warning+1`).
- **T4.2 Alerts & Stock Summary Endpoints (`/api/v1/stock`, `/alerts/expiry`, `/alerts/low-stock`):** Implement SQL-backed queries computing live `business_date` classifications, filtering by window/supplier/medicine, and excluding expired/blocked/quarantined quantities from sellable totals.
  - *Test:* Integration tests confirm blocked/quarantined/expired stock is excluded from `sellable_quantity`.
- **T4.3 Dashboard Summary & Scheduled Alert CLI (`/api/v1/dashboard/summary`):** Implement aggregated KPI cards (`active_medicines`, `sellable_units`, `low_stock_count`, `near_expiry_count`, `expired_count`, recent transactions, `generated_at`) + optional short in-process TTL cache invalidated on transaction commit + CLI cron job.
  - *Test:* Dashboard counts match underlying detail endpoints after purchases, sales, and blocks.

---

## Phase 5 — Reporting & Controlled Import/Export

- **T5.1 Report Query Services (`/api/v1/reports/{report_type}`):** Implement `stock-on-hand`, `expiry`, `purchases`, `sales`, and `movements` reports with date/medicine/supplier filters, Decimal totals, and `STAFF` cost redaction.
  - *Test:* Report totals match ledger and transaction line sums.
- **T5.2 Sanitized CSV & XLSX Export Adapter (`/reports/{type}/export`):** Implement streaming CSV/XLSX generation with formula-injection prefixing (`=`, `+`, `-`, `@`) and permission enforcement.
  - *Test:* Security test confirms `=1+1` medicine name is neutralized (`'=1+1`) in exported CSV and XLSX.
- **T5.3 Validated Import Pipeline (`/api/v1/imports/{entity}/template|validate|commit`):** Implement template download and 2-step dry-run validation + transactional commit for `medicines`, `suppliers`, and `opening-stock` (with file size/row/magic-byte limits and row-level error payloads).
  - *Test:* `T-14` invalid row produces exact row error and commits zero partial rows; oversized/macro files rejected.

---

## Phase 6 — Optional AI Assistant (Feature-Flagged)

- **T6.1 Read-Only Tool Registry & Context Builder:** Wrap `InventoryService`, `AlertService`, and `ReportService` into strict read-only tools inheriting `ActorContext` (zero mutation tools).
  - *Test:* Tool registry inspection test asserts no write functions exist.
- **T6.2 Coordinator Assistant & Guardrails (`POST /api/v1/assistant/query`):** Implement feature-flagged (`AI_ENABLED`) endpoint with Pydantic output validation (`facts`, `as_of_timestamp`, `is_suggestion`), clinical-advice refusal, and prompt-injection tests.
  - *Test:* `T-15` asks assistant to adjust stock -> refused; poisoned medicine name injection test passes; disabled flag returns `503`/`404` cleanly without impacting core endpoints.

---

## Phase 7 — Deployment Hardening & Operational Readiness

- **T7.1 Production Dockerfile & Compose Stack:** Multi-stage non-root slim Python image, pinned lockfile (`requirements.lock` / `uv.lock`), Gunicorn+Uvicorn workers, PostgreSQL 16 + reverse-proxy TLS config.
- **T7.2 Automated Encrypted Backup & Restore Drill:** Implement `pg_dump` encrypted backup script + off-host storage runbook and execute verified restore drill into staging DB.
- **T7.3 Full CI/CD & Release Gate Sign-Off:** Run full Pytest suite against PostgreSQL, security audit, Alembic migration check, and complete `ACCEPTANCE_CHECKLIST.md`.

---

## Phase 8 — Post-MVP Backlog (Out of Scope Now)
- Barcode scanner workflow enhancements, multi-branch `locations` & inter-branch transfers, formal Purchase Order lifecycle, supplier lead-time analytics, consented email/SMS notifications, accounting exports, statistical demand forecasting.
