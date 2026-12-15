"""Pharmacy operational settings ORM model."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class PharmacySettings(Base):
    """Single-location pharmacy operational policies and alert thresholds."""

    __tablename__ = "pharmacy_settings"
    __table_args__ = (
        CheckConstraint("expiry_warning_days > 0", name="warning_days_positive"),
        CheckConstraint("expiry_critical_days > 0", name="critical_days_positive"),
        CheckConstraint("expiry_urgent_days > 0", name="urgent_days_positive"),
        CheckConstraint(
            "expiry_urgent_days <= expiry_critical_days",
            name="urgent_lte_critical_days",
        ),
        CheckConstraint(
            "expiry_critical_days <= expiry_warning_days",
            name="critical_lte_warning_days",
        ),
        CheckConstraint(
            "default_gst_rate >= 0 AND default_gst_rate <= 100",
            name="default_gst_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    pharmacy_name: Mapped[str] = mapped_column(String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    expiry_warning_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    expiry_critical_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    expiry_urgent_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    default_gst_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    allow_fractional_quantities: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
