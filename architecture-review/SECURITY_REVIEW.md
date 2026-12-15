# Security & Privacy Architecture Review

## 1. Threat Model Summary
A pharmacy inventory backend protects three high-value assets:
1. **Inventory & Batch Integrity:** Preventing unauthorized dispensing of expired/quarantined stock, silent balance tampering, or unlogged stock write-offs.
2. **Commercial & Financial Data:** Protecting supplier pricing, purchase costs, margins, and invoice records from unauthorized roles or external leaks.
3. **Audit & Accountability Trails:** Ensuring no actor (including administrators via application APIs) can erase or rewrite historical movements and audit logs.

---

## 2. Authentication Architecture

### 2.1 Password Security
- **Algorithm:** **Argon2id** (via `argon2-cffi` / `pwdlib`) with OWASP-recommended parameters (e.g., memory >= 19 MiB, iterations >= 2, parallelism = 1), salted uniquely per user.
- **Policy:** Minimum 12-character password length (allow passphrases), reject common breached passwords, never enforce arbitrary character-set rules that encourage predictable patterns.
- **No Secret Leakage:** `password_hash` is excluded from all Pydantic schemas, logs, and `audit_events.before_json`/`after_json`.

### 2.2 Token & Session Lifecycle (Decoupled FastAPI + Stitch SPA)
- **Access Token:** Short-lived signed JWT (`HS256` with >=256-bit `JWT_SECRET` or `EdDSA`, **15-minute TTL**), containing `sub` (`user_id`), `role`, `jti`, `iat`, `exp`. Sent via `Authorization: Bearer <token>`.
- **Refresh Token:** **7-day (or configurable) opaque random token** stored **hashed (SHA-256)** in `refresh_tokens`, delivered in an `HttpOnly`, `Secure` (in prod), `SameSite=Lax` cookie scoped to `/api/v1/auth`.
- **Rotation & Revocation:** Every `/auth/refresh` call rotates the refresh token (invalidates old row, issues new row). Reuse of an already-revoked refresh token revokes all tokens for that user (replay detection). `/auth/logout` and password changes immediately revoke active refresh tokens.

### 2.3 Brute-Force & Account Controls
- **Generic Login Errors:** Invalid username or wrong password always return identical `401 INVALID_CREDENTIALS` (`"Invalid username or password."`) with constant-time dummy hash verification when username doesn't exist—preventing account enumeration (`SCREEN_SPECIFICATIONS.md` §1).
- **Rate Limiting & Lockout:**
  - IP + username rate limit on `POST /api/v1/auth/login` (e.g., 5 attempts/minute per IP+username).
  - Account lockout after `5` consecutive failed logins (`users.locked_until = now + 15 min`), logged to `audit_events` (`LOGIN_FAILED`, `ACCOUNT_LOCKED`).
- **Inactive Accounts:** Deactivated users (`is_active = false`) are rejected at both login and token refresh/access checks.
- **Initial Admin Bootstrap:** Never ship a hardcoded password (`admin/admin`). Bootstrap the first admin via an explicit CLI command (`python -m app.cli create-admin`) or one-time startup environment variable that forces password change or exits once admin exists.

---

## 3. Authorization (RBAC Permission Matrix)

Permissions are enforced **inside Application Services and FastAPI dependencies** (default-deny), never solely in the frontend.

| Capability / Permission | `ADMIN` | `MANAGER` (Pharmacist) | `STAFF` (Counter) | `AUDITOR` (Read-Only) |
|---|:---:|:---:|:---:|:---:|
| View Dashboard & Stock Summary | Yes | Yes | Yes | Yes |
| Read Medicines / Suppliers / Batches | Yes | Yes | Yes *(no cost)* | Yes |
| View `purchase_cost` & Financial Margins | Yes | Yes | **No** | Yes |
| Create / Edit Medicines & Suppliers | Yes | Yes | **No** | **No** |
| Create & Post Purchases (`purchases:create`) | Yes | Yes | **No** | **No** |
| Post Sales via FEFO (`sales:create`) | Yes | Yes | Yes | **No** |
| Override FEFO Batch (`sales:override_fefo`) | Yes | Yes | **No** | **No** |
| Reverse Posted Sale (`sales:reverse`) | Yes | Yes | **No** | **No** |
| Record Return to Quarantine (`returns:create`) | Yes | Yes | Yes | **No** |
| Approve Return Restock/Dispose (`returns:approve`) | Yes | Yes | **No** | **No** |
| Block / Unblock Batch (`batches:block`) | Yes | Yes | **No** | **No** |
| Stock Adjustment / Write-Off (`stock:adjust`) | Yes | Yes | **No** | **No** |
| View Expiry & Low-Stock Alerts | Yes | Yes | Yes | Yes |
| View & Export Reports (`reports:export`) | Yes | Yes | **No** *(or sales-only)* | Yes |
| Bulk Data Import (`imports:execute`) | Yes | Yes *(opening/catalog)* | **No** | **No** |
| Run Reconciliation (`reconciliation:run`) | Yes | Yes | **No** | Yes *(read)* |
| View Audit Log (`audit:read`) | Yes | **No** *(or own)* | **No** | Yes |
| Manage Users, Roles & Settings | Yes | **No** | **No** | **No** |
| Query AI Assistant (`assistant:query`, Phase 6) | Yes | Yes | Yes *(scoped)* | Yes |

*Note: Confirm during Phase 0 whether `MANAGER` may view `audit_events` or if audit logs are restricted to `ADMIN` + `AUDITOR` for separation of duties.*

---

## 4. Audit Logging Architecture

### 4.1 Mandatory Audited Events
Every sensitive write or security event inserts into `audit_events` **within the same database transaction** as the operation:
- Authentication: `LOGIN_SUCCESS`, `LOGIN_FAILED`, `ACCOUNT_LOCKED`, `LOGOUT`, `PASSWORD_CHANGED`
- Administration: `USER_CREATED`, `USER_UPDATED`, `ROLE_CHANGED`, `USER_DEACTIVATED`, `SETTINGS_UPDATED`
- Master Data: `MEDICINE_CREATED`, `MEDICINE_UPDATED`, `SUPPLIER_CREATED`, `SUPPLIER_UPDATED`
- Sensitive Inventory: `BATCH_BLOCKED`, `BATCH_UNBLOCKED`, `STOCK_ADJUSTMENT`, `WRITE_OFF`, `SALE_REVERSED`, `FEFO_OVERRIDDEN`, `RETURN_CREATED`, `RETURN_DECISION`, `IMPORT_COMMITTED`, `RECONCILIATION_MISMATCH`

### 4.2 Immutability & Redaction
- **No Mutating Endpoints:** Zero `PATCH`/`DELETE` routes exist for `audit_events` or `stock_ledger`.
- **Database Hardening:** In PostgreSQL, create a `BEFORE UPDATE OR DELETE` trigger on `audit_events` and `stock_ledger` raising an exception, and restrict the application DB user from `TRUNCATE`/`DROP`.
- **Log Redaction:** Central logging formatter and audit serializer scrub keys matching `password`, `token`, `secret`, `authorization`, `cookie` before persistence or stdout logging.

---

## 5. Secrets, Network & Application Hardening

### 5.1 Secrets & Configuration
- `JWT_SECRET`, `DATABASE_URL`, and optional `LLM_API_KEY` are injected exclusively via environment variables / secret manager—never committed to Git (`.env` in `.gitignore`, `.env.example` holds placeholders only).
- Fail fast on startup if `APP_ENV=production` and `JWT_SECRET` is missing, shorter than 32 bytes, or equals a placeholder value.

### 5.2 Transport, CORS & CSRF
- **TLS:** Terminate HTTPS at reverse proxy (Caddy/Nginx/Cloud LB) in production; set `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`.
- **CORS:** Explicit allowlist (`ALLOWED_ORIGINS=["https://app.pharmacy.example"]`). Never use `allow_origins=["*"]` with `allow_credentials=True`.
- **CSRF:** Because refresh tokens use `HttpOnly` cookies, enforce `SameSite=Lax` + Origin/Referer validation (or double-submit CSRF token) on `/api/v1/auth/refresh` and `/logout`. Access tokens in `Authorization: Bearer` headers are inherently immune to CSRF.

### 5.3 File Upload & Export Security
- **Import Uploads (`.csv` / `.xlsx`):**
  - Enforce max file size (e.g., `5 MB`) and max row limit (e.g., `10,000` rows).
  - Verify file extension AND magic bytes (`PK\x03\x04` for `.xlsx`, valid UTF-8 text for `.csv`), rejecting macros (`.xlsm`).
  - Parse `.xlsx` with `openpyxl(..., read_only=True, data_only=True)` inside strict try/except timeouts to mitigate zip-bomb/XML entity expansion.
- **CSV / Excel Formula Injection Protection:**
  - On every exported string cell, if value starts with `=`, `+`, `-`, `@`, `\t`, or `\r`, prefix with a single quote (`'`) so Excel/LibreOffice never executes formulas.

### 5.4 Privacy & Data Minimization
- MVP avoids storing patient/customer names, phone numbers, prescriptions, or PII (`PRD §4`, `SECURITY_PRIVACY.md §3`), minimizing regulatory privacy scope.
- Any production deployment in India or another jurisdiction requires local legal review covering pharmacy drug-control record retention (e.g., Schedule H/H1 rules if prescriptions are later added), GST invoicing, and DPDP Act compliance.

---

## 6. AI Agent Security Boundaries (Phase 6)
1. **Read-Only Tool Registry:** Zero mutation tools exist in the AI tool catalog.
2. **Permission & Projection Enforcement:** Tools run inside `Service` functions using the caller's `ActorContext` (e.g., `STAFF` queries never receive `purchase_cost`).
3. **Untrusted Data Fencing:** Database strings (medicine names, notes) are passed to the LLM strictly inside structured JSON/data delimiters with explicit instructions to ignore embedded commands.
4. **Data Governance Gate:** If using an external LLM API, `AI_ENABLED` remains `false` until vendor Data Processing Agreement (zero retention / no training) is approved; transmit only minimal SKU/batch metadata, never supplier contracts or user credentials.
