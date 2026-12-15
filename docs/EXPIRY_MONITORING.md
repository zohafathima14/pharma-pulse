# Expiry Monitoring Specification

## 1. Centralized Expiry Rules

All expiry logic lives exclusively in [app/domain/expiry.py](file:///Users/mdabdulrehman/Downloads/pharmaweb/app/domain/expiry.py) (`resolve_expiry_thresholds` & `classify_batch_expiry`) using the pharmacy's live timezone (`pharmacy_settings.timezone` or `default_pharmacy_timezone`).

| Category | Condition (`days_remaining = (expiry_date - business_date).days`) | Default Range | Available for FEFO? |
|---|---|---|---|
| `CRITICAL` | `expiry_date < business_date` (`days_remaining < 0`) | `< 0` | **Never** |
| `URGENT` | `0 <= days_remaining <= expiry_urgent_days` | `0..7` | Yes *(while active; including exact `expiry_date == business_date`)* |
| `WARNING` | `expiry_urgent_days < days_remaining <= expiry_critical_days` | `8..30` | Yes *(while active)* |
| `UPCOMING` | `expiry_critical_days < days_remaining <= expiry_warning_days` | `31..90` | Yes *(while active)* |
| `SAFE` | `days_remaining > expiry_warning_days` | `> 90` | Yes *(while active)* |

### Configuration
- Stored in `pharmacy_settings` (`expiry_urgent_days`, `expiry_critical_days`, `expiry_warning_days`) with DB check constraints `0 < expiry_urgent_days <= expiry_critical_days <= expiry_warning_days`.
- Fallback defaults configured in `Settings` (`default_expiry_urgent_days=7`, `default_expiry_critical_days=30`, `default_expiry_warning_days=90`).

---

## 2. Endpoint & Rules (`GET /api/v1/reports/expiry`)

- **Permission:** `alerts:read` (`ADMIN`, `MANAGER`, `STAFF`, `AUDITOR`).
- **Strictly Read-Only:** Never mutates batches or automatically disposes of expired stock.
- **Expired Separation:** Already-expired stock (`CRITICAL`) is returned in the separate `expired_stock` section (with `available_sellable_quantity = 0.000`).
- **Zero-Stock Exclusion:** By default (`include_zero_stock=false`), zero-stock batches are excluded from actionable alerts and `expired_stock`, while `counts.zero_stock_expired_count` reports excluded depleted expired batches. Pass `include_zero_stock=true` to view them.
- **Independent Buckets:** Reports `sellable_quantity`, `quarantined_quantity`, `blocked_quantity`, and `available_sellable_quantity` separately so quarantined or blocked stock is never counted as sellable stock.
