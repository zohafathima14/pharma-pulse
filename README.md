# PharmaPulse — Pharmacy Stock & Expiry Monitor

Full-stack pharmacy inventory, batch expiry monitoring, FEFO sales allocation, returns/quarantine inspection, and ledger-backed stock reconciliation system built with **FastAPI**, **SQLAlchemy 2.0**, **SQLite / PostgreSQL**, and a **React + TypeScript + Vite + Tailwind CSS** web frontend (`frontend/`).

> **Local Development:** Docker is **not required** for local development or testing—use the local Python virtual environment (`SQLite`) and Node/Vite dev server workflow below.

---

## Project Implementation Summary

| Scope | Capabilities | Status |
|---|---|---|
| Backend Foundation & Domain Schema | FastAPI, Config, SQLite/PostgreSQL, Health, ORM Models & Alembic Migrations | Completed |
| Auth, RBAC & Audit | JWT + Rotating HttpOnly Refresh Cookies, CSRF Protection, RBAC (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`), Immutable Audit Log | Completed |
| Master Data & Procurement | Medicines, Suppliers, Admin CLI (`create-admin`, `dev-reset-admin`), Purchase Drafts & Atomic Stock Intake | Completed |
| Sales, Returns & Reconciliation | FEFO Batch Allocation, FIFO Receipt Costing & COGS, Customer Quarantine & Inspection, Supplier Returns, Adjustments, Reconciliation | Completed |
| Monitoring & Reporting | Expiry Windows, Low-Stock Watchlist, Dashboard Summary, Receipt Provenance Valuation, Stock Movements | Completed |
| Web Frontend (`frontend/`) | 13 Operational & Admin Screens (React, TypeScript, Tailwind CSS, Vite `/api` Proxy, Vitest) | Completed |

---

## Technology Stack

- **Language:** Python 3.12+
- **API Framework:** FastAPI + Uvicorn
- **Validation & Settings:** Pydantic v2 + `pydantic-settings`
- **Database & Migrations:** SQLAlchemy 2.0 (synchronous) + Alembic (`psycopg` v3 driver)
- **Databases:** SQLite (local development/tests with `WAL` & `PRAGMA foreign_keys=ON`), PostgreSQL 16 (Docker/production)
- **Security Primitives:** `argon2-cffi` (Argon2id password hashing), `PyJWT` (access tokens)
- **Testing & Linting:** Pytest, HTTPX, Ruff
- **Containers:** Docker & Docker Compose

---

## Prerequisites (macOS)

- **Python 3.12+** (e.g., Python 3.12 or 3.13)
- **Git**
- **Docker Desktop** *(optional / postponed — not needed for local SQLite development or testing; used later for PostgreSQL integration and production containers)*

---

## Installation & Virtual Environment Setup (macOS, No Docker)

```bash
# 1. Create and activate a Python 3.12+ virtual environment (skip if .venv already exists)
python3 -m venv .venv
source .venv/bin/activate

# 2. Upgrade pip and install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## Environment Configuration

Copy `.env.example` to `.env` for local configuration:

```bash
cp .env.example .env
```

Key environment variables:
- `ENVIRONMENT`: `development`, `testing`, or `production`
- `DATABASE_URL`: Defaults to `sqlite:///./pharmacy_dev.db` for local development. Production requires `postgresql+psycopg://...`.
- `JWT_SECRET`: Minimum 32 bytes. Production mode rejects placeholder/default secrets.
- `CORS_ALLOWED_ORIGINS`: Comma-separated origins (or JSON list) allowed to access the API.
- `AI_ENABLED`: `false` by default.

> Never commit `.env` or real production secrets.

---

## Local Development Without Docker (SQLite)

This is the default development workflow. With `.venv` activated and `.env` configured with `DATABASE_URL=sqlite:///./pharmacy_dev.db`:

```bash
# 1. Apply Alembic migrations
alembic upgrade head

# 2. Bootstrap the initial ADMIN operator (prompts securely via getpass)
python -m app.cli create-admin --username pharmacist.admin

#    (Development only) Unlock or reset an existing ADMIN password:
python -m app.cli dev-reset-admin --username pharmacist.admin

# 3. Start the FastAPI backend server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend Development Server (`frontend/`)

The Vite dev server proxies `/api/*` directly to `http://127.0.0.1:8000` so authentication cookies and CSRF protection operate on a single origin (`http://localhost:5173`):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

Verify the running server in another terminal:

```bash
curl -s http://127.0.0.1:8000/api/v1/health
curl -s http://127.0.0.1:8000/api/v1/ready
```

---

## Optional: PostgreSQL Docker Setup (Postponed for Later Integration / Production)

`Dockerfile.backend` (renamed from `Dockerfile` so Railway does not auto-detect it; use `docker build -f Dockerfile.backend .`) and `docker-compose.yml` are retained in the repository for future PostgreSQL integration testing and production deployment. When you are ready to use Docker, ensure `.env` contains strong values for `POSTGRES_PASSWORD` and `JWT_SECRET`, then run:

```bash
# Start PostgreSQL 16 and the FastAPI container
docker compose up -d --build

# View service status and logs
docker compose ps
docker compose logs -f api

# Stop services (preserve database volume)
docker compose down
```

> Note on local Docker files: `Dockerfile.backend` and `docker-compose.yml` remain available for optional container workflows; see [docs/RAILWAY_DEPLOYMENT.md](docs/RAILWAY_DEPLOYMENT.md) for **Railway** multi-service deployment (`Frontend`, `Backend`, and `PostgreSQL`).

---

## Database Migration Commands (Alembic)

```bash
# Check current migration revision
alembic current

# Apply all pending migrations
alembic upgrade head

# Roll back one revision
alembic downgrade -1

# Generate a new migration after adding/modifying ORM models (Phase 2+)
alembic revision --autogenerate -m "describe_change"
```

---

## Running Tests & Linting

```bash
# Backend lint, formatting check, and Pytest suite
ruff check app tests
ruff format --check app tests
pytest

# Frontend unit/integration tests, TypeScript check, and production build
cd frontend
npm test
npm run typecheck
npm run build
```

---

## API Documentation & Health Endpoints

Once the server is running on `http://127.0.0.1:8000`:

- **Liveness Check:** `GET http://127.0.0.1:8000/api/v1/health`
- **Readiness Check (DB verified):** `GET http://127.0.0.1:8000/api/v1/ready`
- **Swagger UI:** `http://127.0.0.1:8000/api/v1/docs`
- **ReDoc:** `http://127.0.0.1:8000/api/v1/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/api/v1/openapi.json`

Implemented API groups under `/api/v1`:
- `/auth/*`, `/users/*`, `/audit-events` (see [SECURITY_REVIEW.md](architecture-review/SECURITY_REVIEW.md))
- `/medicines/*`, `/suppliers/*` (see [docs/MASTER_DATA_API.md](docs/MASTER_DATA_API.md))
- `/purchases/*`, `/batches/*` (see [docs/PURCHASE_WORKFLOW.md](docs/PURCHASE_WORKFLOW.md))
- `/sales/*` (see [docs/SALES_WORKFLOW.md](docs/SALES_WORKFLOW.md))
- `/sales/{id}/returns`, `/returns/*`, `/purchases/{id}/returns` (see [docs/RETURNS_WORKFLOW.md](docs/RETURNS_WORKFLOW.md))
- `/inventory/adjustments/*`, `/inventory/reconciliation/*` (see [docs/STOCK_ADJUSTMENTS.md](docs/STOCK_ADJUSTMENTS.md), [docs/INVENTORY_RECONCILIATION.md](docs/INVENTORY_RECONCILIATION.md))
- `/reports/dashboard`, `/reports/expiry`, `/reports/low-stock`, `/reports/inventory-valuation`, `/reports/stock-movements` (see [docs/EXPIRY_MONITORING.md](docs/EXPIRY_MONITORING.md), [docs/LOW_STOCK_MONITORING.md](docs/LOW_STOCK_MONITORING.md), [docs/INVENTORY_REPORTS.md](docs/INVENTORY_REPORTS.md))
