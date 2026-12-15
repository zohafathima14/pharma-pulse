# PharmaPulse — Railway Deployment Guide

Deploy **PharmaPulse** in a single Railway project from `https://github.com/zohafathima14/pharma-pulse` (`main` branch) with three services:

1. **PostgreSQL** — Railway-managed PostgreSQL
2. **Backend** — Python FastAPI API (`app.main:app`)
3. **Frontend** — React + TypeScript + Vite Static Website (`frontend/`)

---

## 1. Railway Plan & Architecture Notes

- **Plan compatibility:** Railway's **Free** plan (`$0/month`, `$5/month` included usage, no credit card) supports static websites (served from Railway's CDN with zero container runtime) and Python/PostgreSQL services (note: dynamic services on the Free plan sleep after idle periods; **Hobby** `$5/month` avoids free-tier sleep limits).
- **Cross-origin architecture:** Railway Static Websites serve static assets from Railway's CDN and do not reverse-proxy `/api/*` to another service. Therefore:
  - Frontend (`https://<frontend-domain>.up.railway.app`) calls Backend (`https://<backend-domain>.up.railway.app/api/v1/...`) via `VITE_API_BASE_URL`.
  - Backend enables explicit `CORS_ALLOWED_ORIGINS` (`allow_credentials=True`, no `*` wildcard).
  - Because `*.up.railway.app` domains are cross-site (`publicsuffix.org`), Backend sets `REFRESH_COOKIE_SAMESITE=none` paired with `Secure` cookies (`ENVIRONMENT=production`).

---

## 2. Create the Railway Project & Services

### Service 1: PostgreSQL (`Postgres`)

1. Open Railway → **New Project** → **Database** → **Add PostgreSQL**.
2. Leave public networking disabled by default (Backend connects over Railway's private network via `${{Postgres.DATABASE_URL}}`).
   *(Enable temporary **Public Networking** under **Postgres → Settings → Networking** only if running `alembic upgrade head` / `create-admin` from your local machine, or run them via `railway run` / one-off shell inside the project.)*

### Service 2: Backend (`backend`)

Add a **GitHub Repo** service from `zohafathima14/pharma-pulse`:

- **Root Directory:** `/` (empty / repository root; uses root `railway.json`)
- **Builder:** `RAILPACK` (installs dependencies from `requirements.txt` / `pyproject.toml`)
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Healthcheck Path:** `/api/v1/health`
- **Public Networking:** Generate a Railway domain (e.g. `https://pharma-pulse-backend.up.railway.app`)

**Backend Environment Variables:**

| Variable | Value / Reference | Notes |
|---|---|---|
| `ENVIRONMENT` | `production` | Rejects SQLite, enforces strong `JWT_SECRET` & `Secure` cookies |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | Private Railway Postgres reference (auto-normalized to `postgresql+psycopg://`) |
| `JWT_SECRET` | Random `>= 32` byte string | Generate with `openssl rand -hex 32`; no dev/example markers |
| `CORS_ALLOWED_ORIGINS` | `https://<frontend-domain>.up.railway.app` | Exact Frontend URL; never `*` |
| `REFRESH_COOKIE_SAMESITE` | `none` | Required for cross-origin `HttpOnly` refresh & CSRF cookies (`Secure=True`) |
| `LOG_LEVEL` | `INFO` | Optional |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Optional |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Optional |
| `AI_ENABLED` | `false` | Optional |

### Service 3: Frontend (`frontend`)

Add a second **GitHub Repo** service (or **Website** service) from `zohafathima14/pharma-pulse`:

- **Root Directory:** `/frontend`
- **Config-as-code / Railway Config File:** `/frontend/railway.json` (set explicitly in **Service Settings → Config-as-code** so Frontend does not inherit root `/railway.json`)
- **Builder:** `RAILPACK`
- **Build Command:** `npm ci && npm run build`
- **Website Output Directory:** `dist` (set in **Service Settings → Output directory**)
- **SPA Fallback File:** `index.html` (set in **Service Settings → Fallback file** for React Router client routes)
- **Public Networking:** Generate a Railway domain (e.g. `https://pharma-pulse-web.up.railway.app`)

**Frontend Environment Variables (available at build time):**

| Variable | Value | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | `https://<backend-domain>.up.railway.app` | Backend public URL (client appends `/api/v1`) |

> After generating the Frontend public domain, update `CORS_ALLOWED_ORIGINS` on the **Backend** service to that exact HTTPS origin and redeploy Backend if needed.

---

## 3. Database Initialization & First Admin

Do **not** copy `pharmacy_dev.db` or seed `pharmacy_demo.db` into production.

1. Run Alembic migrations against Railway PostgreSQL (either via `railway run` linked to `backend`, or using `DATABASE_URL` with Railway's temporary Postgres TCP Proxy URL):
   ```bash
   ENVIRONMENT=production \
   DATABASE_URL="<RAILWAY_POSTGRES_URL>" \
   JWT_SECRET="<PRODUCTION_JWT_SECRET>" \
   alembic upgrade head
   ```

2. Create the initial `ADMIN` user securely (interactive `getpass` prompt; never pass passwords on the CLI):
   ```bash
   ENVIRONMENT=production \
   DATABASE_URL="<RAILWAY_POSTGRES_URL>" \
   JWT_SECRET="<PRODUCTION_JWT_SECRET>" \
   python -m app.cli create-admin --username pharmacist.admin
   ```

3. Verify backend & database health:
   ```bash
   curl -s https://<backend-domain>.up.railway.app/api/v1/health
   curl -s https://<backend-domain>.up.railway.app/api/v1/ready
   ```
   `/api/v1/ready` must return `{"status":"ready","database":"ok",...}`.

4. Verify end-to-end auth in the browser at `https://<frontend-domain>.up.railway.app/login`:
   - Sign in as `pharmacist.admin`.
   - Perform a hard browser refresh (`F5`) to confirm `/api/v1/auth/refresh` succeeds with cross-origin `SameSite=None; Secure` cookies and `X-CSRF-Token`.
   - Sign out to confirm `/api/v1/auth/logout` revokes the refresh token cleanly.
