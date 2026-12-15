# Architecture Decision Records (ADRs)

---

## ADR-001: Dedicated FastAPI Backend Instead of Streamlit MVP
- **Status:** Proposed (Requires Approval)
- **Context:** Original docs (`README.md`, `TRD.md`, `API_SPEC.md`) propose a Streamlit UI for MVP calling Python services directly, with FastAPI deferred until a separate API is needed. Our current product plan designs the frontend separately using **Google Stitch** after building the backend.
- **Decision:** Build a dedicated **FastAPI** REST API (`/api/v1/*`) from Phase 1 and omit any Streamlit or server-rendered UI code from the backend repository.
- **Alternatives Considered:**
  1. *Build Streamlit MVP first, add FastAPI later:* Wastes effort on throwaway Streamlit UI/session code (`TRD.md §2`) that cannot serve a Stitch SPA.
  2. *Build Python service library without HTTP layer:* Delays API contract validation, auth/RBAC testing, idempotency, and OpenAPI schema generation needed for Stitch.
- **Consequences:**
  - *Positive:* Clean frontend/backend boundary; auto-generated OpenAPI 3.1 contract accelerates Stitch UI development; testable end-to-end HTTP contracts from Phase 1.
  - *Negative:* Requires explicit JWT/refresh-cookie auth and CORS setup in Phase 1 instead of relying on Streamlit session state.

---

## ADR-002: Layered Modular Monolith Architecture
- **Status:** Proposed
- **Context:** Pharmacy operations (masters, purchases, FEFO sales, returns, alerts, reports) are tightly coupled around shared `batches` and `stock_ledger` ACID transactions.
- **Decision:** Structure the backend as a **modular monolith** with strict inward dependencies: `API Routers -> Application Services (UnitOfWork) -> Pure Domain Logic & Repositories -> Database`.
- **Alternatives Considered:** Microservices (separate inventory, sales, reporting services). Rejected due to distributed transaction complexity (2PC/Sagas) violating simple atomic FEFO guarantees and excessive ops overhead for a pharmacy workload.
- **Consequences:** Single deployable container, simple local development, atomic cross-module transactions, and clean domain unit testing without DB/HTTP mocks.

---

## ADR-003: Dual-Target Database Strategy (SQLite Dev + PostgreSQL Prod) via Sync SQLAlchemy 2.0
- **Status:** Proposed
- **Context:** Developers need zero-friction local dev/testing (SQLite), while multi-user production requires row-level locking, exact decimal arithmetic, and concurrent safety (PostgreSQL).
- **Decision:** Use **Sync SQLAlchemy 2.0** + **Alembic** (`render_as_batch=True`), targeting **SQLite** (with `PRAGMA foreign_keys=ON`, `WAL`, `busy_timeout=5000`, `BEGIN IMMEDIATE` for writes) locally and **PostgreSQL 16** (with `SELECT ... FOR UPDATE`) in staging/production. Concurrency tests run against PostgreSQL in CI.
- **Alternatives Considered:**
  1. *Async SQLAlchemy (`asyncpg` + `aiosqlite`):* Increases complexity (`MissingGreenlet` lazy-load bugs, `aiosqlite` locking quirks) with negligible throughput benefit for pharmacy terminal concurrency.
  2. *SQLite in production:* Unsafe for concurrent multi-counter writes and lacks row-level locking, `NUMERIC` enforcement, and trigger-based protections.
- **Consequences:** Predictable transaction semantics, clean Pytest integration, and safe multi-user concurrency in production; requires keeping CI connected to a PostgreSQL service to verify `FOR UPDATE` locking.

---

## ADR-004: Immutable Stock Ledger + Bucketed Batch Snapshots
- **Status:** Proposed
- **Context:** Original `DATABASE_SCHEMA.md` uses a single `current_quantity` + row-level `status`, which breaks partial returns into quarantine (`PRD FR-06`) and risks leaking quarantined stock into sellable stock.
- **Decision:** Keep `stock_ledger` strictly append-only (tagged with `stock_bucket`: `SELLABLE | QUARANTINE | BLOCKED`), and store corresponding non-negative snapshot columns (`sellable_quantity`, `quarantined_quantity`, `blocked_quantity`) on `batches` updated solely by `StockLedgerService` inside the same transaction.
- **Alternatives Considered:**
  1. *Compute stock dynamically via `SUM(stock_ledger)` on every query without snapshots:* Guaranteed consistency but slows FEFO locking and dashboard queries; cannot lock a non-existent aggregate row with `FOR UPDATE`.
  2. *Separate `quarantine_batches` table:* Duplicates batch metadata and complicates expiry reporting across all physical stock.
- **Consequences:** Fast FEFO `FOR UPDATE` locking, complete isolation of returned/blocked stock from sales, and deterministic reconciliation (`SUM(ledger) == snapshot`).

---

## ADR-005: Reject Redis, Celery, and NoSQL for MVP / Release 1
- **Status:** Proposed
- **Context:** `MEMORY_ARCHITECTURE.md` and `SYSTEM_ARCHITECTURE.md` mention Redis caching and separate background workers as options.
- **Decision:** Do **not** deploy Redis, Celery (or RabbitMQ), or any NoSQL database in MVP/Release 1. Use indexed PostgreSQL queries, an optional in-process TTL cache for read-only dashboard summaries (bypassed for all stock/sale operations), and CLI/cron jobs (`python -m app.jobs.cli`) for scheduled alert snapshots and reconciliation.
- **Alternatives Considered:** Adding Redis + Celery from Day 1. Rejected as premature infrastructure that adds 2–3 stateful failure points and stale-stock cache hazards for a ~1k–50k row dataset.
- **Consequences:** Minimal operational footprint (1 API container + 1 Postgres DB). Revisit Redis/Celery only in Phase 8 (multi-branch scale or heavy async PDF/notification queues).

---

## ADR-006: Decimal-Safe Arithmetic & Server-Authoritative Business Date
- **Status:** Proposed
- **Context:** Binary floats (`float64`/Pandas defaults) introduce currency rounding errors; server UTC `date.today()` mismatches pharmacy local business date near midnight.
- **Decision:** Represent all money (`NUMERIC(12,4)`) and quantities (`NUMERIC(12,3)` or confirmed integer) using Python `Decimal` end-to-end (serialized as decimal strings in JSON). Store timestamps in UTC, expiry dates as timezone-free `DATE`, and compute `business_date` server-side from `pharmacy_settings.timezone`. Drop `NumPy` and restrict `Pandas` to CSV/XLSX I/O with explicit `str`/`Decimal` parsing.
- **Alternatives Considered:** Integer minor-units (paise/cents) everywhere. `NUMERIC(12,4)` + `Decimal` is more transparent across tax/discount calculations and matches `TRD.md`/`API_SPEC.md`.
- **Consequences:** Eliminates currency drift and timezone off-by-one expiry bugs.

---

## ADR-007: JWT Access + HttpOnly Refresh Cookie Auth & Service-Layer RBAC
- **Status:** Proposed
- **Context:** Decoupled Stitch SPA requires stateless/REST authentication while enforcing strict role permissions (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`).
- **Decision:** Use Argon2id password hashing, 15-minute JWT bearer access tokens, and 7-day rotating opaque refresh tokens stored hashed in PostgreSQL (`HttpOnly`, `SameSite=Lax` cookie). Enforce permissions inside Application Services via `ActorContext`, including field-level `purchase_cost` redaction for `STAFF`.
- **Alternatives Considered:** Server-side session store in DB/Redis on every request. JWT access + revocable DB refresh tokens minimizes DB auth overhead on reads while preserving immediate logout/revocation and brute-force protection.
- **Consequences:** Secure SPA integration without storing long-lived tokens in browser `localStorage`.

---

## ADR-008: Optional Single-Coordinator Read-Only AI Assistant (Phase 6)
- **Status:** Proposed
- **Context:** `AGENT_ARCHITECTURE.md` outlines 6 specialized agents.
- **Decision:** Keep AI strictly optional (`AI_ENABLED=false` by default, Phase 6), consolidating into **one Coordinator Assistant** backed by 5 narrow, permission-scoped read-only service tools. No write/mutation tools are permitted.
- **Alternatives Considered:** Multi-agent orchestration (6 LLM calls/prompts). Rejected due to high latency, cost, and prompt-surface risk for deterministic inventory lookups.
- **Consequences:** Core pharmacy operations remain 100% deterministic and functional even when AI is disabled or offline.

---

## ADR-009: Containerized Deployment & Off-Host Encrypted Backups
- **Status:** Proposed
- **Context:** Production deployment requires reliability, migration safety, and disaster recovery (`DEPLOYMENT_OPERATIONS.md`).
- **Decision:** Package FastAPI + Alembic in a hardened non-root Docker image (`python:3.12-slim`) fronted by a TLS reverse proxy (Nginx/Caddy/managed LB) and backed by managed PostgreSQL 16 (or dedicated Postgres container with persistent volume + automated encrypted off-host `pg_dump` backups and periodic restore drills).
- **Alternatives Considered:** Bare-metal `venv` deployment or serverless functions (cold starts + connection pooling issues with `FOR UPDATE`).
- **Consequences:** Reproducible staging-to-production parity, clean CI/CD migration hooks, and tested recovery guarantees.
