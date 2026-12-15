# Final Proposed Technology Stack & Evaluation

## 1. Framework Evaluation: FastAPI vs. Documented Streamlit MVP

### What the Documentation Currently Says
- `README.md`, `TRD.md` (§2, §5), `API_SPEC.md`, and `DEPLOYMENT_OPERATIONS.md` suggest **Streamlit** as the MVP presentation layer calling Python service functions directly, noting *"FastAPI if a separate API is needed"* and *"React/Next.js or Streamlit if sufficient"* for production.

### Justification for Moving Directly to FastAPI
Given the architectural decision to **build the backend first and design the frontend later using Google Stitch**, starting with Streamlit is **not justified** and creates throwaway coupling:
1. **Decoupled Frontend Contract:** Google Stitch generates modern web UIs (HTML/React/Tailwind) that communicate with a backend via HTTP/JSON REST endpoints, not Streamlit's stateful Python rerun loop.
2. **Auth & Session Mismatch:** `TRD.md` lists *"Streamlit session"* for MVP auth. Streamlit's server-held UI state cannot authenticate an external Stitch SPA; a dedicated REST API with JWT/cookie auth is required from Day 1.
3. **Zero UI-State Contamination:** Building FastAPI first forces strict separation between Pydantic DTOs, HTTP status codes, service transactions, and domain rules (`PRD`/`TRD` goal) without Streamlit callbacks leaking into business logic.
4. **Contract-Driven Stitch Handoff:** FastAPI automatically generates a live **OpenAPI 3.1** specification (`/openapi.json` and Swagger UI), giving the future Stitch frontend exact schemas, enums, validation rules, and error structures.
5. **Preserving Documented Principles:** Adopting FastAPI does **not** alter the documented domain model, ledger rules, or layered architecture (`TRD.md` §3, `SYSTEM_ARCHITECTURE.md`); it simply promotes the documented "production-ready direction" (`TRD.md` §2) to Phase 1 so the backend is built once cleanly.

---

## 2. Technology Evaluation Matrix

### 2.1 Core Backend Stack (Recommended)

| Technology | Role | Advantages | Disadvantages | Operational Complexity | Verdict |
|---|---|---|---|---|---|
| **Python 3.12+** | Runtime language | Strong ecosystem for data/web/testing; native `Decimal` & `zoneinfo`; matches docs and team skill. | Slower raw CPU throughput than Go/Rust (irrelevant for I/O-bound pharmacy CRUD); GIL limits CPU-bound parallelism. | **Low** — standard runtime, `venv`/Docker support. | **KEEP (Required)** |
| **FastAPI** | Web / REST API framework | Auto OpenAPI 3.1 schema for Stitch; native Pydantic v2 validation; clean dependency injection for auth/DB sessions; async & sync route support. | Requires explicit CORS, auth middleware, and error-handler setup (unlike batteries-included Django). | **Low** — single ASGI process (`uvicorn` / `gunicorn` + uvicorn workers). | **ADOPT for MVP** (replaces Streamlit) |
| **SQLAlchemy 2.0 (Sync)** | ORM & transaction engine | Mature unit-of-work, explicit `with Session.begin():`, `SELECT ... FOR UPDATE`, parameterised queries, type-safe `Mapped` models. Sync mode works identically across SQLite & PostgreSQL without `aiosqlite`/greenlet pitfalls. | Requires discipline to avoid N+1 lazy loading (`selectinload` / explicit queries); async libraries cannot run inside sync DB blocks (not needed here). | **Low** — standard connection pooling (`QueuePool` for Postgres, `NullPool`/configured pool for SQLite). | **KEEP (Sync 2.0)** |
| **Pydantic v2 + `pydantic-settings`** | Schema validation & config | Strict input coercion, native `Decimal` & `date` validation, clear field-level error structures, zero-boilerplate OpenAPI generation. | V2 migration quirks if mixing V1-style libraries; complex nested custom validators need care. | **Zero** — library-only. | **KEEP (Required)** |
| **Alembic** | Database migrations | Versioned, reversible schema changes; supports batch mode (`render_as_batch=True`) needed for SQLite `ALTER TABLE` parity with PostgreSQL. | Autogenerate misses some `CHECK` constraints, triggers, and custom indexes—requires manual migration review. | **Low** — CLI migration step in CI/CD & startup checks. | **KEEP (Required)** |
| **SQLite (WAL + FK)** | Local dev & test DB | Zero-install local dev, fast single-file Pytest execution, portable. | No true row-level `FOR UPDATE` locks (uses database-level write locks via `BEGIN IMMEDIATE`); `ALTER TABLE` limits; decimal stored as affinity/text unless handled carefully. | **Minimal** — file-based; **never use in multi-user production**. | **KEEP (Dev/Test only)** |
| **PostgreSQL 16** | Production database | True ACID, `NUMERIC(p,s)` exact decimal storage, row-level `SELECT ... FOR UPDATE`, partial/composite indexes, append-only triggers, concurrent multi-user safety. | Requires managed service or container + volume + automated `pg_dump`/WAL backups. | **Medium** — standard relational ops; non-negotiable for production inventory integrity. | **KEEP (Production)** |
| **Pytest (+ `httpx`)** | Testing framework | Clean fixtures, parametrized expiry/FEFO boundary tests, `TestClient` for API integration, `threading` / multi-session concurrency tests. | SQLite test fixtures do not replicate PostgreSQL `FOR UPDATE` locking—critical concurrency tests must also run against PostgreSQL in CI. | **Low** — dev/CI dependency only. | **KEEP (Required)** |
| **Docker (+ Compose)** | Packaging & deployment | Reproducible builds, non-root container hardening, multi-stage slim images, local Postgres parity via `docker-compose`. | Slight learning curve for backup volume permissions and health checks. | **Low-Medium** — standard deployment baseline. | **KEEP (Required)** |

### 2.2 Auxiliary & Conditional Technologies

| Technology | Documented Role | Evaluation | Verdict |
|---|---|---|---|
| **Pandas + `openpyxl`** | Reporting & CSV/XLSX import/export | Useful **only** for parsing uploaded `.xlsx`/`.csv` spreadsheets and formatting multi-sheet `.xlsx` exports. **Danger:** Pandas defaults to `float64` for numbers (corrupting currency/decimals) and consumes high memory on large files. Must read columns as `str`/`Decimal` and use SQL/Python `Decimal` for all aggregations. | **KEEP (Scoped strictly to I/O import/export)** |
| **NumPy** | Data processing (`TRD.md`) | Adds ~30–50MB wheel bloat and promotes float64 vector math. MVP inventory calculations (FEFO, expiry days, `max(0, target - sellable)`, sums) are exact integer/Decimal operations better expressed in SQL and pure Python. | **DEFER / DROP for MVP** (revisit only if Phase 8 adds statistical forecasting). |
| **Argon2 (`pwdlib` / `argon2-cffi`)** | Password hashing (`SECURITY_PRIVACY.md`) | Memory-hard OWASP-recommended password hashing (superior to bcrypt's 72-byte limit and GPU resistance). | **ADD** (Security requirement). |
| **`PyJWT` / `python-jose`** | Stateless API auth | Required for FastAPI + Stitch frontend auth; `PyJWT` is lightweight, actively maintained, and avoids `python-jose` CVEs/stagnation. | **ADD (`PyJWT`)** |
| **APScheduler / CLI Worker** | Scheduled alerts & reconciliation | Lightweight cron/CLI command (`python -m app.cli ...`) or single-process scheduler without external broker infrastructure. | **ADD (Lightweight CLI/Cron)** |

---

## 3. Infrastructure Rejection Evaluation (Redis, Celery, NoSQL)

To avoid unnecessary operational complexity (`Prompt §4`), each optional infrastructure component mentioned or implied in the docs was evaluated:

### 3.1 Redis — **NOT Necessary for MVP / Release 1**
- **Where mentioned:** `MEMORY_ARCHITECTURE.md` (§1, §5: *"In-process cache/Redis later"*).
- **Why rejected now:**
  1. A single pharmacy holds ~500–10,000 medicines and ~2,000–50,000 batches. Indexed PostgreSQL queries for dashboard KPIs execute in <10–30 ms.
  2. Stock balances **must never** be served from cache for sales/validation (`MEMORY_ARCHITECTURE.md` §5).
  3. Adding Redis introduces another stateful container, network hop, connection failure mode, and cache-invalidation bugs (risking stale dashboard KPIs).
- **Alternative:** Direct indexed DB queries, plus an optional tiny in-process TTL cache (`cachetools.TTLCache`, 30s TTL, explicitly invalidated on commit) if single-instance dashboard read load warrants it.
- **When to revisit:** Multi-branch deployment (Phase 8) with >50 concurrent terminals or distributed API replicas needing shared rate-limit counters and pub/sub invalidation.

### 3.2 Celery (+ Message Broker) — **NOT Necessary for MVP / Release 1**
- **Where mentioned:** `SYSTEM_ARCHITECTURE.md` (§3: *"Background worker/scheduler is separate"*).
- **Why rejected now:**
  1. Running Celery requires RabbitMQ or Redis plus separate worker and Beat processes—doubling deployment complexity and monitoring overhead for a pharmacy app.
  2. Documented background work consists only of: (a) daily expiry/low-stock alert refresh, (b) ledger-to-batch reconciliation checks, and (c) optional future notifications. None require sub-second distributed task queues.
  3. All core operations (purchase, sale, return, adjustment) **must be synchronous and atomic** inside the HTTP request transaction so the operator gets immediate confirmation or rollback feedback.
- **Alternative:** Expose idempotent CLI commands (`python -m app.jobs.reconcile`, `python -m app.jobs.refresh_alerts`) executed via OS `cron`, systemd timer, or Render/Fly/Docker scheduled job; fall back to on-demand calculation in the API (`MEMORY_ARCHITECTURE.md` §7).
- **When to revisit:** Phase 8 if generating heavy multi-year PDF/XLSX exports asynchronously or sending bulk email/SMS notification batches.

### 3.3 NoSQL Database (MongoDB, DynamoDB, etc.) — **NOT Necessary (Harmful)**
- **Why rejected:**
  1. Inventory ledger integrity depends on **multi-row ACID transactions**, foreign-key constraints, `CHECK (sellable_quantity >= 0)`, and pessimistic row-level locking (`SELECT ... FOR UPDATE`).
  2. PostgreSQL handles flexible metadata cleanly via `JSONB` (e.g., `audit_events.before_json`/`after_json`, `purchases.supplier_snapshot_json`) without sacrificing relational ACID guarantees.
  3. Splitting operational data across SQL and NoSQL would violate single-source-of-truth invariants and complicate backups/restores.

---

## 4. Final Recommended Stack Summary

- **Language:** Python 3.12+
- **API Framework:** FastAPI + Uvicorn (with Gunicorn process manager in production)
- **Validation & Settings:** Pydantic v2 + `pydantic-settings`
- **ORM & Migrations:** SQLAlchemy 2.0 (Sync) + Alembic
- **Databases:** SQLite (local dev/unit tests, `WAL` + `FK` + `BEGIN IMMEDIATE`) → PostgreSQL 16 (staging & production)
- **Security:** `PyJWT` (access/refresh tokens), `argon2-cffi` / `pwdlib` (Argon2id), `slowapi` or ASGI rate limiter (in-memory for single instance)
- **Import/Export:** Python `csv` + `openpyxl` (and `pandas` strictly wrapped for tabular import normalization with `Decimal` parsing)
- **Testing:** `pytest`, `httpx` (FastAPI `TestClient`), `pytest-cov`, PostgreSQL CI test container
- **Packaging & Ops:** Docker + Docker Compose, structured JSON logging (`structlog` or standard JSON formatter)
- **Optional AI (Phase 6):** Feature-flagged (`AI_ENABLED=false` default) single-coordinator tool-calling adapter using strict Pydantic schemas
