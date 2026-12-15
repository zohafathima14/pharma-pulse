"""Pharmacy business-date and dynamic expiry classification rules."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.models.enums import ExpiryCategory
from app.models.settings import PharmacySettings


@dataclass(frozen=True, slots=True)
class ExpiryThresholds:
    """Single source of truth for expiry alert day boundaries.

    Mapping against ``PharmacySettings`` columns:
        - ``urgent_days``   <- ``expiry_urgent_days``   (default 7:   URGENT   when 0 <= days <= 7)
        - ``warning_days``  <- ``expiry_critical_days`` (default 30:  WARNING  when 7 < days <= 30)
        - ``upcoming_days`` <- ``expiry_warning_days``  (default 90:  UPCOMING when 30 < days <= 90)
        - ``SAFE``          <- ``days > upcoming_days``
        - ``CRITICAL``      <- ``days < 0`` (already expired: ``expiry_date < business_date``)
    """

    urgent_days: int = 7
    warning_days: int = 30
    upcoming_days: int = 90


def resolve_expiry_thresholds(
    pharmacy_settings: PharmacySettings | None,
    app_settings: Settings,
) -> tuple[date, ExpiryThresholds]:
    """Return active (business_date, ExpiryThresholds) from DB settings or config defaults."""
    if pharmacy_settings is not None:
        tz = pharmacy_settings.timezone
        thresholds = ExpiryThresholds(
            urgent_days=pharmacy_settings.expiry_urgent_days,
            warning_days=pharmacy_settings.expiry_critical_days,
            upcoming_days=pharmacy_settings.expiry_warning_days,
        )
    else:
        tz = app_settings.default_pharmacy_timezone
        thresholds = ExpiryThresholds(
            urgent_days=app_settings.default_expiry_urgent_days,
            warning_days=app_settings.default_expiry_warning_days,
            upcoming_days=app_settings.default_expiry_upcoming_days,
        )
    return get_business_date(tz), thresholds


def get_business_date(timezone_name: str, now_utc: datetime | None = None) -> date:
    """Compute the pharmacy's current calendar business date in its configured timezone."""
    current = now_utc or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    return current.astimezone(ZoneInfo(timezone_name)).date()


def is_batch_expired(expiry_date: date, business_date: date) -> bool:
    """Return True when expiry_date is strictly earlier than business_date."""
    return expiry_date < business_date


def classify_batch_expiry(
    expiry_date: date,
    business_date: date,
    thresholds: ExpiryThresholds,
) -> tuple[int, ExpiryCategory]:
    """Return (days_remaining, ExpiryCategory) evaluated dynamically against business_date."""
    days_remaining = (expiry_date - business_date).days
    if is_batch_expired(expiry_date, business_date):
        return days_remaining, ExpiryCategory.CRITICAL
    if days_remaining <= thresholds.urgent_days:
        return days_remaining, ExpiryCategory.URGENT
    if days_remaining <= thresholds.warning_days:
        return days_remaining, ExpiryCategory.WARNING
    if days_remaining <= thresholds.upcoming_days:
        return days_remaining, ExpiryCategory.UPCOMING
    return days_remaining, ExpiryCategory.SAFE
