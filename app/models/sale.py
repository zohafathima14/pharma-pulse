"""Sale, sale line, and multi-batch FEFO + intra-batch FIFO allocation ORM models."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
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
from app.domain.pricing import TaxCalculationMode
from app.models.enums import DiscountType, SaleStatus


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Sale(Base):
    """Customer sale header with revenue, tax, discount, COGS, and gross profit."""

    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("subtotal >= 0", name="sale_subtotal_non_negative"),
        CheckConstraint("revenue_excl_tax >= 0", name="sale_revenue_excl_tax_non_negative"),
        CheckConstraint("tax_amount >= 0", name="sale_tax_non_negative"),
        CheckConstraint("discount_value >= 0", name="sale_discount_val_non_negative"),
        CheckConstraint("discount_amount >= 0", name="sale_discount_amt_non_negative"),
        CheckConstraint("grand_total >= 0", name="sale_grand_total_non_negative"),
        CheckConstraint("total_cogs >= 0", name="sale_total_cogs_non_negative"),
        Index("ix_sales_date_status", "sale_date", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[SaleStatus] = mapped_column(
        SAEnum(SaleStatus, name="sale_status_enum", native_enum=False),
        nullable=False,
        default=SaleStatus.DRAFT,
    )

    # Optional walk-in customer metadata (no separate CRM table)
    customer_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    customer_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    customer_reference: Mapped[str | None] = mapped_column(String(64), nullable=True)

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    revenue_excl_tax: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_type: Mapped[DiscountType] = mapped_column(
        SAEnum(DiscountType, name="sale_discount_type_enum", native_enum=False),
        nullable=False,
        default=DiscountType.NONE,
    )
    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    grand_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    total_cogs: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    gross_profit: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    posted_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancelled_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reversed_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lines: Mapped[list["SaleLine"]] = relationship(
        back_populates="sale",
        cascade="all, delete-orphan",
    )

    @property
    def gross_sales(self) -> Decimal:
        """Gross sales amount (sum of requested_quantity * unit_price) before discounts."""
        total = sum(
            (line.requested_quantity * line.unit_price for line in self.lines),
            Decimal("0.0000"),
        )
        return total.quantize(Decimal("0.0001"))


class SaleLine(Base):
    """Medicine-level requested line item on a sale."""

    __tablename__ = "sale_lines"
    __table_args__ = (
        CheckConstraint("requested_quantity > 0", name="sale_line_qty_positive"),
        CheckConstraint("unit_price >= 0", name="sale_line_unit_price_non_negative"),
        CheckConstraint("gst_rate >= 0 AND gst_rate <= 100", name="sale_line_gst_range"),
        CheckConstraint("tax_amount >= 0", name="sale_line_tax_non_negative"),
        CheckConstraint("discount_value >= 0", name="sale_line_discount_val_non_negative"),
        CheckConstraint("discount_amount >= 0", name="sale_line_discount_amt_non_negative"),
        CheckConstraint("line_total >= 0", name="sale_line_total_non_negative"),
        Index("ix_sale_lines_sale_id", "sale_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=False,
    )
    medicine_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4, asdecimal=True), nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2, asdecimal=True), nullable=False, default=Decimal("0.00")
    )
    tax_mode: Mapped[TaxCalculationMode] = mapped_column(
        SAEnum(TaxCalculationMode, name="sale_line_tax_mode_enum", native_enum=False),
        nullable=False,
        default=TaxCalculationMode.EXCLUSIVE,
    )
    is_tax_explicit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_type: Mapped[DiscountType] = mapped_column(
        SAEnum(DiscountType, name="sale_line_discount_type_enum", native_enum=False),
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

    # Optional authorized FEFO override stored on draft line prior to posting
    override_batch_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=True,
    )
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    sale: Mapped[Sale] = relationship(back_populates="lines")
    medicine: Mapped["Medicine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    allocations: Mapped[list["SaleAllocation"]] = relationship(
        back_populates="sale_line",
        cascade="all, delete-orphan",
    )


class SaleAllocation(Base):
    """Batch + originating receipt-lot allocation fulfilling a sale line."""

    __tablename__ = "sale_allocations"
    __table_args__ = (
        UniqueConstraint(
            "sale_line_id",
            "batch_id",
            "purchase_line_id",
            name="uq_sale_allocations_line_batch_lot",
        ),
        CheckConstraint("allocated_quantity > 0", name="sale_alloc_qty_positive"),
        CheckConstraint(
            "unit_cost_reference IS NULL OR unit_cost_reference >= 0",
            name="sale_alloc_cost_ref_non_negative",
        ),
        CheckConstraint("line_cogs >= 0", name="sale_alloc_line_cogs_non_negative"),
        Index("ix_sale_allocations_batch_id", "batch_id"),
        Index("ix_sale_allocations_purchase_line_id", "purchase_line_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_line_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_lines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    purchase_line_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_lines.id", ondelete="RESTRICT"),
        nullable=True,
    )
    allocated_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    unit_cost_reference: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=True
    )
    line_cogs: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    fefo_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    sale_line: Mapped[SaleLine] = relationship(back_populates="allocations")
    batch: Mapped["Batch"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    purchase_line: Mapped["PurchaseLine | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821
