"""Immutable append-only stock ledger ORM model and ORM flush guards."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    Uuid,
    event,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.db.base import Base
from app.models.enums import InventoryBucket, LedgerReferenceType, LedgerTransactionType


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ImmutableRecordError(RuntimeError):
    """Raised when application code attempts to update or delete an immutable record."""


class StockLedger(Base):
    """Append-only inventory movement ledger per medicine, batch, and bucket."""

    __tablename__ = "stock_ledger"
    __table_args__ = (
        CheckConstraint("quantity_change != 0", name="ledger_quantity_change_non_zero"),
        CheckConstraint(
            "bucket_balance_after IS NULL OR bucket_balance_after >= 0",
            name="ledger_balance_after_non_negative",
        ),
        Index("ix_stock_ledger_batch_created", "batch_id", "created_at"),
        Index("ix_stock_ledger_medicine_created", "medicine_id", "created_at"),
        Index("ix_stock_ledger_reference", "reference_type", "reference_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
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
    transaction_type: Mapped[LedgerTransactionType] = mapped_column(
        SAEnum(LedgerTransactionType, name="ledger_tx_type_enum", native_enum=False),
        nullable=False,
    )
    inventory_bucket: Mapped[InventoryBucket] = mapped_column(
        SAEnum(InventoryBucket, name="inventory_bucket_enum", native_enum=False),
        nullable=False,
    )
    quantity_change: Mapped[Decimal] = mapped_column(Numeric(12, 3, asdecimal=True), nullable=False)
    bucket_balance_after: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 3, asdecimal=True), nullable=True
    )
    reference_type: Mapped[LedgerReferenceType] = mapped_column(
        SAEnum(LedgerReferenceType, name="ledger_ref_type_enum", native_enum=False),
        nullable=False,
    )
    reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    performed_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    medicine: Mapped["Medicine"] = relationship()  # type: ignore[name-defined]  # noqa: F821
    batch: Mapped["Batch"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="ledger_entries"
    )


@event.listens_for(Session, "before_flush")
def _prevent_immutable_mutation(session: Session, _flush_context, _instances) -> None:
    """Block ORM-level updates or deletes on append-only stock_ledger rows."""
    for obj in session.dirty:
        if isinstance(obj, StockLedger) and session.is_modified(obj):
            raise ImmutableRecordError("StockLedger records are immutable and cannot be updated.")
    for obj in session.deleted:
        if isinstance(obj, StockLedger):
            raise ImmutableRecordError("StockLedger records are immutable and cannot be deleted.")
