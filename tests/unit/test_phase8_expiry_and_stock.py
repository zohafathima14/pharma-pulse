"""Unit tests for Phase 8 centralized expiry thresholds and low-stock classification."""

from datetime import date
from decimal import Decimal

import pytest
from app.core.config import Settings
from app.domain.expiry import (
    ExpiryThresholds,
    classify_batch_expiry,
    resolve_expiry_thresholds,
)
from app.domain.stock import classify_stock_health
from app.models.enums import ExpiryCategory, StockHealthStatus
from app.models.settings import PharmacySettings
from app.schemas.settings import PharmacySettingsCreate
from pydantic import SecretStr, ValidationError


def test_classify_batch_expiry_boundaries() -> None:
    """Verify CRITICAL, URGENT, WARNING, UPCOMING, SAFE and exact business_date rules."""
    biz_date = date(2026, 12, 14)
    thresholds = ExpiryThresholds(urgent_days=7, warning_days=30, upcoming_days=90)

    # Yesterday -> CRITICAL (expired)
    assert classify_batch_expiry(date(2026, 12, 13), biz_date, thresholds) == (
        -1,
        ExpiryCategory.CRITICAL,
    )
    # Exact business date -> URGENT with days_remaining=0 (NOT expired)
    assert classify_batch_expiry(date(2026, 12, 14), biz_date, thresholds) == (
        0,
        ExpiryCategory.URGENT,
    )
    # 7 days -> URGENT; 8 days -> WARNING
    assert classify_batch_expiry(date(2026, 12, 21), biz_date, thresholds) == (
        7,
        ExpiryCategory.URGENT,
    )
    assert classify_batch_expiry(date(2026, 12, 22), biz_date, thresholds) == (
        8,
        ExpiryCategory.WARNING,
    )
    # 30 days -> WARNING; 31 days -> UPCOMING
    assert classify_batch_expiry(date(2027, 1, 13), biz_date, thresholds) == (
        30,
        ExpiryCategory.WARNING,
    )
    assert classify_batch_expiry(date(2027, 1, 14), biz_date, thresholds) == (
        31,
        ExpiryCategory.UPCOMING,
    )
    # 90 days -> UPCOMING; 91 days -> SAFE
    assert classify_batch_expiry(date(2027, 3, 14), biz_date, thresholds) == (
        90,
        ExpiryCategory.UPCOMING,
    )
    assert classify_batch_expiry(date(2027, 3, 15), biz_date, thresholds) == (
        91,
        ExpiryCategory.SAFE,
    )


def test_classify_stock_health_semantics() -> None:
    """Verify OUT_OF_STOCK, LOW_STOCK, and ADEQUATE boundaries."""
    assert (
        classify_stock_health(
            available_sellable_quantity=Decimal("0.000"),
            reorder_level=Decimal("10.000"),
        )
        == StockHealthStatus.OUT_OF_STOCK
    )
    assert (
        classify_stock_health(
            available_sellable_quantity=Decimal("10.000"),
            reorder_level=Decimal("10.000"),
        )
        == StockHealthStatus.LOW_STOCK
    )
    assert (
        classify_stock_health(
            available_sellable_quantity=Decimal("11.000"),
            reorder_level=Decimal("10.000"),
        )
        == StockHealthStatus.ADEQUATE
    )
    # Reorder level = 0 with positive stock is ADEQUATE
    assert (
        classify_stock_health(
            available_sellable_quantity=Decimal("1.000"),
            reorder_level=Decimal("0.000"),
        )
        == StockHealthStatus.ADEQUATE
    )


def test_pharmacy_settings_threshold_validation_and_resolution() -> None:
    """Threshold ordering urgent <= critical <= warning enforced in schema & resolver."""
    with pytest.raises(ValidationError, match="expiry_urgent_days"):
        PharmacySettingsCreate(
            pharmacy_name="Test Pharmacy",
            expiry_urgent_days=15,
            expiry_critical_days=10,
            expiry_warning_days=60,
        )

    app_cfg = Settings(
        _env_file=None,
        environment="testing",
        jwt_secret=SecretStr("unit-test-secret-minimum-32-bytes-ok-123"),
        default_expiry_urgent_days=5,
        default_expiry_warning_days=20,
        default_expiry_upcoming_days=60,
    )
    _, fallback_t = resolve_expiry_thresholds(None, app_cfg)
    assert fallback_t == ExpiryThresholds(urgent_days=5, warning_days=20, upcoming_days=60)

    db_cfg = PharmacySettings(
        pharmacy_name="Main",
        timezone="Asia/Kolkata",
        expiry_urgent_days=10,
        expiry_critical_days=45,
        expiry_warning_days=120,
    )
    _, active_t = resolve_expiry_thresholds(db_cfg, app_cfg)
    assert active_t == ExpiryThresholds(urgent_days=10, warning_days=45, upcoming_days=120)
