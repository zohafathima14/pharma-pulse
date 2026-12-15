"""Supplier purchase return header and line ORM models preserving original receipt costs."""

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
from app.models.enums import SupplierReturnStatus


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SupplierReturn(Base):
    """Return to supplier header referencing a received purchase."""

    __tablename__ = "supplier_returns"
    __table_args__ = (
        CheckConstraint("subtotal_amount >= 0", name="supplier_return_subtotal_non_neg"),
        CheckConstraint("tax_amount >= 0", name="supplier_return_tax_non_neg"),
        CheckConstraint("discount_amount >= 0", name="supplier_return_discount_non_neg"),
        CheckConstraint("total_return_value >= 0", name="supplier_return_total_non_neg"),
        Index("ix_supplier_returns_purchase_id", "purchase_id"),
        Index("ix_supplier_returns_supplier_date", "supplier_id", "return_date"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    return_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    purchase_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[SupplierReturnStatus] = mapped_column(
        SAEnum(SupplierReturnStatus, name="supplier_return_status_enum", native_enum=False),
        nullable=False,
        default=SupplierReturnStatus.POSTED,
    )
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    total_return_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    purchase: Mapped["Purchase"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    supplier: Mapped["Supplier"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    lines: Mapped[list["SupplierReturnLine"]] = relationship(
        back_populates="supplier_return",
        cascade="all, delete-orphan",
    )


class SupplierReturnLine(Base):
    """Individual receipt-lot line returned to a supplier."""

    __tablename__ = "supplier_return_lines"
    __table_args__ = (
        CheckConstraint("returned_quantity > 0", name="supplier_return_line_qty_positive"),
        CheckConstraint("unit_cost >= 0", name="supplier_return_line_unit_cost_non_neg"),
        CheckConstraint("tax_amount >= 0", name="supplier_return_line_tax_non_neg"),
        CheckConstraint("discount_amount >= 0", name="supplier_return_line_discount_non_neg"),
        CheckConstraint("line_total >= 0", name="supplier_return_line_total_non_neg"),
        Index("ix_supplier_return_lines_return_id", "supplier_return_id"),
        Index("ix_supplier_return_lines_purchase_line_id", "purchase_line_id"),
        Index("ix_supplier_return_lines_batch_id", "batch_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    supplier_return_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("supplier_returns.id", ondelete="RESTRICT"),
        nullable=False,
    )
    purchase_line_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_lines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    medicine_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    returned_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 4, asdecimal=True), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 4, asdecimal=True), nullable=False, default=Decimal("0.0000")
    )
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 4, asdecimal=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    supplier_return: Mapped[SupplierReturn] = relationship(back_populates="lines")
    purchase_line: Mapped["PurchaseLine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    medicine: Mapped["Medicine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    batch: Mapped["Batch"] = relationship()  # type: ignore[name-defined]  # noqa: F821
