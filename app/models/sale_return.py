"""Sale return, lot-level COGS reversal, and quarantine inspection ORM models."""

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
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    ReturnApprovalStatus,
    ReturnCondition,
    ReturnInspectionClassification,
    ReturnLineStatus,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SaleReturn(Base):
    """Customer return header entering quarantine before inspection approval."""

    __tablename__ = "sale_returns"
    __table_args__ = (
        CheckConstraint("refund_subtotal >= 0", name="sale_return_refund_subtotal_non_neg"),
        CheckConstraint("refund_tax >= 0", name="sale_return_refund_tax_non_neg"),
        CheckConstraint("refund_total >= 0", name="sale_return_refund_total_non_neg"),
        CheckConstraint("total_cogs_reversed >= 0", name="sale_return_cogs_rev_non_neg"),
        Index("ix_sale_returns_status_date", "approval_status", "return_date"),
        Index("ix_sale_returns_original_sale", "original_sale_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    return_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    original_sale_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sales.id", ondelete="RESTRICT"),
        nullable=True,
    )
    return_reason: Mapped[str] = mapped_column(Text, nullable=False)
    approval_status: Mapped[ReturnApprovalStatus] = mapped_column(
        SAEnum(ReturnApprovalStatus, name="return_approval_status_enum", native_enum=False),
        nullable=False,
        default=ReturnApprovalStatus.PENDING_INSPECTION,
    )
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    refund_subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    refund_tax: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    refund_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    total_cogs_reversed: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    processed_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    original_sale: Mapped["Sale | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    lines: Mapped[list["SaleReturnLine"]] = relationship(
        back_populates="sale_return",
        cascade="all, delete-orphan",
    )
    inspections: Mapped[list["ReturnInspection"]] = relationship(
        back_populates="sale_return",
        cascade="all, delete-orphan",
    )


class SaleReturnLine(Base):
    """Batch-level returned quantity tracked in quarantine until manager decision."""

    __tablename__ = "sale_return_lines"
    __table_args__ = (
        CheckConstraint("returned_quantity > 0", name="return_line_qty_positive"),
        CheckConstraint("quarantined_quantity >= 0", name="return_line_quarantined_non_negative"),
        CheckConstraint("approved_quantity >= 0", name="return_line_approved_non_negative"),
        CheckConstraint("damaged_quantity >= 0", name="return_line_damaged_non_negative"),
        CheckConstraint("disposed_quantity >= 0", name="return_line_disposed_non_negative"),
        CheckConstraint(
            "quarantined_quantity + approved_quantity + damaged_quantity + disposed_quantity "
            "<= returned_quantity",
            name="return_line_bucket_sum_valid",
        ),
        CheckConstraint("refund_subtotal >= 0", name="return_line_refund_subtotal_non_neg"),
        CheckConstraint("refund_tax >= 0", name="return_line_refund_tax_non_neg"),
        CheckConstraint("refund_total >= 0", name="return_line_refund_total_non_neg"),
        CheckConstraint("cogs_reversed >= 0", name="return_line_cogs_rev_non_neg"),
        Index("ix_sale_return_lines_return_id", "sale_return_id"),
        Index("ix_sale_return_lines_batch_id", "batch_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_return_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_returns.id", ondelete="RESTRICT"),
        nullable=False,
    )
    original_sale_line_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_lines.id", ondelete="RESTRICT"),
        nullable=True,
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    returned_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    quarantined_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    approved_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    damaged_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    disposed_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    return_condition: Mapped[ReturnCondition] = mapped_column(
        SAEnum(ReturnCondition, name="return_condition_enum", native_enum=False),
        nullable=False,
    )
    inspection_status: Mapped[ReturnLineStatus] = mapped_column(
        SAEnum(ReturnLineStatus, name="return_line_status_enum", native_enum=False),
        nullable=False,
        default=ReturnLineStatus.PENDING_INSPECTION,
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_subtotal: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    refund_tax: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    refund_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    cogs_reversed: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    sale_return: Mapped[SaleReturn] = relationship(back_populates="lines")
    original_sale_line: Mapped["SaleLine | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    batch: Mapped["Batch"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    return_allocations: Mapped[list["SaleReturnAllocation"]] = relationship(
        back_populates="sale_return_line",
        cascade="all, delete-orphan",
    )


class SaleReturnAllocation(Base):
    """Links each returned line slice to its originating SaleAllocation & PurchaseLine lot."""

    __tablename__ = "sale_return_allocations"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="return_alloc_qty_positive"),
        CheckConstraint("restocked_quantity >= 0", name="return_alloc_restocked_non_neg"),
        CheckConstraint("damaged_quantity >= 0", name="return_alloc_damaged_non_neg"),
        CheckConstraint("disposed_quantity >= 0", name="return_alloc_disposed_non_neg"),
        CheckConstraint(
            "restocked_quantity + damaged_quantity + disposed_quantity <= quantity",
            name="return_alloc_settled_lte_qty",
        ),
        CheckConstraint("unit_cost >= 0", name="return_alloc_unit_cost_non_neg"),
        CheckConstraint("cogs_reversed >= 0", name="return_alloc_cogs_rev_non_neg"),
        Index("ix_sale_return_allocations_line_id", "sale_return_line_id"),
        Index("ix_sale_return_allocations_sale_alloc_id", "sale_allocation_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_return_line_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_return_lines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sale_allocation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_allocations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    purchase_line_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_lines.id", ondelete="RESTRICT"),
        nullable=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    restocked_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    damaged_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    disposed_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    cogs_reversed: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    sale_return_line: Mapped[SaleReturnLine] = relationship(back_populates="return_allocations")
    sale_allocation: Mapped["SaleAllocation"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    purchase_line: Mapped["PurchaseLine | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821


class ReturnInspection(Base):
    """Authorized inspection outcome record for quarantined returned stock."""

    __tablename__ = "return_inspections"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="return_inspection_qty_non_neg"),
        Index("ix_return_inspections_return_id", "sale_return_id"),
        Index("ix_return_inspections_line_id", "sale_return_line_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sale_return_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_returns.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sale_return_line_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("sale_return_lines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    classification: Mapped[ReturnInspectionClassification] = mapped_column(
        SAEnum(
            ReturnInspectionClassification,
            name="return_inspection_classification_enum",
            native_enum=False,
        ),
        nullable=False,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    inspected_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    inspected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    sale_return: Mapped[SaleReturn] = relationship(back_populates="inspections")
    sale_return_line: Mapped[SaleReturnLine] = relationship()
    batch: Mapped["Batch"] = relationship()  # type: ignore[name-defined]  # noqa: F821
