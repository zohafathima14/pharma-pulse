"""Medicine batch ORM model with independent quantity buckets."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import BatchStatus


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Batch(Base):
    """Specific manufacturer/supplier batch of a medicine with bucketed stock balances."""

    __tablename__ = "batches"
    __table_args__ = (
        UniqueConstraint("medicine_id", "batch_number", name="uq_batches_medicine_batch_number"),
        CheckConstraint("sellable_quantity >= 0", name="sellable_qty_non_negative"),
        CheckConstraint("quarantined_quantity >= 0", name="quarantined_qty_non_negative"),
        CheckConstraint("blocked_quantity >= 0", name="blocked_qty_non_negative"),
        CheckConstraint(
            "purchase_cost_reference IS NULL OR purchase_cost_reference >= 0",
            name="purchase_cost_ref_non_negative",
        ),
        CheckConstraint(
            "selling_price IS NULL OR selling_price >= 0",
            name="selling_price_non_negative",
        ),
        CheckConstraint(
            "manufacturing_date IS NULL OR manufacturing_date <= expiry_date",
            name="mfg_before_or_on_expiry",
        ),
        Index("ix_batches_fefo", "medicine_id", "status", "expiry_date", "received_date"),
        Index("ix_batches_expiry_status", "expiry_date", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    medicine_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=True,
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    manufacturing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Three independent physical quantity buckets:
    # total physical stock = sellable_quantity + quarantined_quantity + blocked_quantity
    sellable_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True),
        nullable=False,
        default=Decimal("0.000"),
    )
    quarantined_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True),
        nullable=False,
        default=Decimal("0.000"),
    )
    blocked_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True),
        nullable=False,
        default=Decimal("0.000"),
    )

    # Informational cost reference only; per-receipt costs are preserved on purchase_lines.
    purchase_cost_reference: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4, asdecimal=True),
        nullable=True,
    )
    selling_price: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4, asdecimal=True),
        nullable=True,
    )
    status: Mapped[BatchStatus] = mapped_column(
        SAEnum(BatchStatus, name="batch_status_enum", native_enum=False),
        nullable=False,
        default=BatchStatus.ACTIVE,
    )
    block_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    medicine: Mapped["Medicine"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="batches"
    )
    supplier: Mapped["Supplier | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    purchase_lines: Mapped[list["PurchaseLine"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="batch"
    )
    ledger_entries: Mapped[list["StockLedger"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="batch"
    )

    @property
    def total_physical_quantity(self) -> Decimal:
        """Return total physical units across all three inventory buckets."""
        return self.sellable_quantity + self.quarantined_quantity + self.blocked_quantity

    def is_expired_on(self, business_date: date) -> bool:
        """Evaluate expiry dynamically against the pharmacy's current business date."""
        return self.expiry_date < business_date

    def is_eligible_for_sale(self, business_date: date) -> bool:
        """Return True only when the batch is active, non-expired, and holds sellable stock."""
        return (
            self.status == BatchStatus.ACTIVE
            and not self.is_expired_on(business_date)
            and self.sellable_quantity > Decimal("0")
        )
