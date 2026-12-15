"""Medicine catalogue master ORM model."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Medicine(Base):
    """Catalogue-level medicine product definition."""

    __tablename__ = "medicines"
    __table_args__ = (
        CheckConstraint("reorder_level >= 0", name="reorder_level_non_negative"),
        CheckConstraint(
            "target_stock IS NULL OR target_stock >= 0",
            name="target_stock_non_negative",
        ),
        Index("ix_medicines_name", "name"),
        Index("ix_medicines_generic_name", "generic_name"),
        Index("ix_medicines_barcode", "barcode"),
        Index("ix_medicines_active_category", "is_active", "category"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    medicine_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    generic_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(120), nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(150), nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    dosage_form: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strength: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit_of_measurement: Mapped[str] = mapped_column(String(32), nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reorder_level: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True),
        nullable=False,
        default=Decimal("0.000"),
    )
    target_stock: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3, asdecimal=True),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    batches: Mapped[list["Batch"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="medicine"
    )
