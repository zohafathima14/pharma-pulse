"""Authorized manual stock adjustment record ORM model."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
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
    AdjustmentSourceClassification,
    AdjustmentType,
    InventoryBucket,
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class StockAdjustment(Base):
    """Immutable audit/workflow header for authorized inventory adjustments and write-offs."""

    __tablename__ = "stock_adjustments"
    __table_args__ = (
        CheckConstraint("quantity_change != 0", name="stock_adj_qty_change_non_zero"),
        CheckConstraint("quantity > 0", name="stock_adj_qty_positive"),
        CheckConstraint("previous_quantity >= 0", name="stock_adj_prev_qty_non_neg"),
        CheckConstraint("new_quantity >= 0", name="stock_adj_new_qty_non_neg"),
        CheckConstraint(
            "target_previous_quantity IS NULL OR target_previous_quantity >= 0",
            name="stock_adj_target_prev_non_neg",
        ),
        CheckConstraint(
            "target_new_quantity IS NULL OR target_new_quantity >= 0",
            name="stock_adj_target_new_non_neg",
        ),
        Index("ix_stock_adjustments_batch_created", "batch_id", "created_at"),
        Index("ix_stock_adjustments_medicine_created", "medicine_id", "created_at"),
        Index("ix_stock_adjustments_type_created", "adjustment_type", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    adjustment_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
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
    purchase_line_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_lines.id", ondelete="RESTRICT"),
        nullable=True,
    )
    adjustment_type: Mapped[AdjustmentType] = mapped_column(
        SAEnum(AdjustmentType, name="adjustment_type_enum", native_enum=False),
        nullable=False,
    )
    source_classification: Mapped[AdjustmentSourceClassification | None] = mapped_column(
        SAEnum(
            AdjustmentSourceClassification,
            name="adjustment_source_classification_enum",
            native_enum=False,
        ),
        nullable=True,
    )
    inventory_bucket: Mapped[InventoryBucket] = mapped_column(
        SAEnum(InventoryBucket, name="adjustment_bucket_enum", native_enum=False),
        nullable=False,
        default=InventoryBucket.SELLABLE,
    )
    target_bucket: Mapped[InventoryBucket | None] = mapped_column(
        SAEnum(InventoryBucket, name="adjustment_target_bucket_enum", native_enum=False),
        nullable=True,
    )
    quantity_change: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    previous_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False
    )
    new_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    target_previous_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=True
    )
    target_new_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=True
    )
    # Tracks any portion of a SELLABLE adjustment not mapped to PurchaseLine.remaining_quantity
    unlinked_lot_quantity_delta: Mapped[Decimal] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=False, default=Decimal("0.000")
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reference_note: Mapped[str | None] = mapped_column(String(128), nullable=True)
    performed_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    medicine: Mapped["Medicine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    batch: Mapped["Batch"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    purchase_line: Mapped["PurchaseLine | None"] = relationship()  # type: ignore[name-defined]  # noqa: F821
