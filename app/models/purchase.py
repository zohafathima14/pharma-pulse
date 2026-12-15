"""Purchase header and purchase line ORM models preserving historical receipt costs."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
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
from app.models.enums import DiscountType, PurchaseStatus


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Purchase(Base):
    """Supplier purchase invoice header."""

    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("supplier_id", "invoice_reference", name="uq_purchases_supplier_invoice"),
        CheckConstraint("subtotal >= 0", name="purchase_subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="purchase_tax_non_negative"),
        CheckConstraint("discount_value >= 0", name="purchase_discount_val_non_negative"),
        CheckConstraint("discount_amount >= 0", name="purchase_discount_amt_non_negative"),
        CheckConstraint("total_amount >= 0", name="purchase_total_non_negative"),
        Index("ix_purchases_date_status", "purchase_date", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    purchase_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    supplier_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False)
    invoice_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[PurchaseStatus] = mapped_column(
        SAEnum(PurchaseStatus, name="purchase_status_enum", native_enum=False),
        nullable=False,
        default=PurchaseStatus.DRAFT,
    )
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_type: Mapped[DiscountType] = mapped_column(
        SAEnum(DiscountType, name="purchase_discount_type_enum", native_enum=False),
        nullable=False,
        default=DiscountType.NONE,
    )
    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    received_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancelled_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    supplier: Mapped["Supplier"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="purchases"
    )
    lines: Mapped[list["PurchaseLine"]] = relationship(
        back_populates="purchase",
        cascade="all, delete-orphan",
    )


class PurchaseLine(Base):
    """Individual medicine batch receipt line preserving exact historical unit cost."""

    __tablename__ = "purchase_lines"
    __table_args__ = (
        CheckConstraint("ordered_quantity > 0", name="purchase_line_ordered_qty_positive"),
        CheckConstraint("received_quantity >= 0", name="purchase_line_qty_non_negative"),
        CheckConstraint("remaining_quantity >= 0", name="purchase_line_remaining_non_negative"),
        CheckConstraint(
            "remaining_quantity <= received_quantity",
            name="purchase_line_remaining_lte_received",
        ),
        CheckConstraint("unit_cost >= 0", name="purchase_line_unit_cost_non_negative"),
        CheckConstraint("gst_rate >= 0 AND gst_rate <= 100", name="purchase_line_gst_range"),
        CheckConstraint("tax_amount >= 0", name="purchase_line_tax_non_negative"),
        CheckConstraint("discount_value >= 0", name="purchase_line_discount_val_non_negative"),
        CheckConstraint("discount_amount >= 0", name="purchase_line_discount_amt_non_negative"),
        CheckConstraint("line_total >= 0", name="purchase_line_total_non_negative"),
        CheckConstraint(
            "manufacturing_date IS NULL OR manufacturing_date <= expiry_date",
            name="purchase_line_mfg_before_expiry",
        ),
        Index("ix_purchase_lines_purchase_id", "purchase_id"),
        Index("ix_purchase_lines_batch_id", "batch_id"),
        Index("ix_purchase_lines_med_batch", "medicine_id", "batch_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    purchase_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    medicine_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    manufacturing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    ordered_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    received_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    # Unconsumed receipt-lot balance for intra-batch FIFO allocation and exact COGS.
    remaining_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    # Immutable historical receipt unit cost for this specific purchase delivery.
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 4, asdecimal=True), nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_type: Mapped[DiscountType] = mapped_column(
        SAEnum(DiscountType, name="purchase_line_discount_type_enum", native_enum=False),
        nullable=False,
        default=DiscountType.NONE,
    )
    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 4, asdecimal=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    purchase: Mapped[Purchase] = relationship(back_populates="lines")
    medicine: Mapped["Medicine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    batch: Mapped["Batch | None"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="purchase_lines"
    )
