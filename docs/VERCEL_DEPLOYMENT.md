# PharmaPulse — Single-Project Vercel Deployment Guide

This repository is configured for single-project deployment using **Vercel Services** (`vercel.json`).

## 1. Account & Repository Ownership

The Vercel project **must** be created and owned by Zoha Fathima's account:

- **Vercel account / GitHub owner:** `zohafathima14`
- **Target Vercel team / scope:** `zohafathima14's projects` (Hobby plan; Vercel Services is in Beta on all plans)
- **Intended Vercel project name:** `pharma-pulse`
- **GitHub repository:** `https://github.com/zohafathima14/pharma-pulse`
- **Production branch:** `main`

> **Important:** Sign in to Vercel directly as `zohafathima14`. Do not import under any other personal team (`buildwithrehman`, etc.) or share/store account credentials in the repository.

---

## 2. Single-Project Architecture (`vercel.json`)

The root `vercel.json` declares two services under one Vercel deployment:

- **`frontend`** (`root: "frontend"`, `framework: "vite"`, `buildCommand: "npm run build"`, `outputDirectory: "dist"`, SPA rewrite `/(.*) -> /index.html`)
- **`backend`** (`root: "."`, `framework: "fastapi"`, `entrypoint: "app.main:app"`)

Top-level rewrites route requests in order while preserving the original path and query parameters:

1. `/api` → `backend`
2. `/api/(.*)` → `backend`
3. `/(.*)` → `frontend`

Because both UI and API share one origin (`https://pharma-pulse.vercel.app`), `frontend` calls relative `/api/v1/...` routes cleanly with same-origin `HttpOnly`, `Secure`, `SameSite=Lax` refresh cookies (`Path=/api/v1/auth`) and double-submit `X-CSRF-Token` validation.

---

## 3. Managed PostgreSQL & Migrations

SQLite is rejected automatically when `ENVIRONMENT=production`. Provision a managed PostgreSQL 16+ database (e.g., Neon or Supabase) before the first production login.

1. Obtain the PostgreSQL connection URI (SSL enabled), e.g.:
   ```text
   postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
   ```
   *(Standard `postgresql://` or `postgres://` URIs are normalized automatically to `postgresql+psycopg://` by `app/core/config.py`.)*

2. Apply Alembic migrations from a shell pointing at your production database:
   ```bash
   ENVIRONMENT=production \
   DATABASE_URL="postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require" \
   JWT_SECRET="<same-production-secret>" \
   .venv/bin/alembic upgrade head
   ```

3. Bootstrap the initial `ADMIN` operator (interactive password prompt; never passed on the command line):
   ```bash
   ENVIRONMENT=production \
   DATABASE_URL="postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require" \
   JWT_SECRET="<same-production-secret>" \
   .venv/bin/python -m app.cli create-admin --username pharmacist.admin
   ```

---

## 4. Required Vercel Environment Variables

Set these under **Project Settings → Environment Variables** in Vercel (`zohafathima14's projects` → `pharma-pulse`) **before deploying**:

| Variable | Example / Requirement | Notes |
|---|---|---|
| `ENVIRONMENT` | `production` | Enables strict security guardrails and `Secure` cookies |
| `DATABASE_URL` | `postgresql+psycopg://...` (or `postgresql://...`) | Managed PostgreSQL URI; never SQLite |
| `JWT_SECRET` | Random `>= 32` byte string | Generate with `openssl rand -hex 32`; no dev/example markers |
| `CORS_ALLOWED_ORIGINS` | `https://pharma-pulse.vercel.app` | Exact deployment origin (comma-separated if custom domain added); never `*` |

Optional overrides (`app/core/config.py` defaults shown):
- `LOG_LEVEL=INFO`
- `ACCESS_TOKEN_EXPIRE_MINUTES=15`
- `REFRESH_TOKEN_EXPIRE_DAYS=7`
- `AI_ENABLED=false`

---

## 5. Import & Deploy Steps (in Zoha's Vercel Account)

1. Sign in at `https://vercel.com` using **`zohafathima14`** and switch to **`zohafathima14's projects`**.
2. Click **Add New → Project**.
3. If `zohafathima14/pharma-pulse` is not listed, click **Adjust GitHub App Permissions** / **Configure GitHub** and authorize the Vercel GitHub App for `zohafathima14/pharma-pulse`.
4. Import `zohafathima14/pharma-pulse` with project name **`pharma-pulse`**, Root Directory **`.`** (leave empty/repo root — `vercel.json` defines `frontend/` and `.` services), and production branch **`main`**.
5. Add the Production environment variables from Section 4, then click **Deploy**.
6. Verify after deploy:
   - `GET https://<deployment-domain>/api/v1/health` returns `200` (`environment: "production"`).
   - `GET https://<deployment-domain>/api/v1/ready` returns `200` (`database: "ok"`).
   - `https://<deployment-domain>/login` loads, login succeeds with the bootstrapped `ADMIN` account, browser refresh (`F5`) restores session via `/api/v1/auth/refresh`, and logout revokes the session cleanly.
