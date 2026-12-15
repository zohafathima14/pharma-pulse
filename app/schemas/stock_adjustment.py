"""Pydantic schemas for manual stock adjustments and write-offs."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import (
    AdjustmentSourceClassification,
    AdjustmentType,
    InventoryBucket,
)
from app.schemas.validators import (
    IdentifierStr,
    PositiveQuantityDecimal,
    QuantityDecimal,
    SignedQuantityDecimal,
    strip_non_empty,
)

_NEGATIVE_ONLY_TYPES = {
    AdjustmentType.DAMAGED,
    AdjustmentType.EXPIRED,
    AdjustmentType.MISSING,
}

_LOSS_ONLY_CLASSIFICATIONS = {
    AdjustmentSourceClassification.DAMAGE_WRITE_OFF,
    AdjustmentSourceClassification.EXPIRY_WRITE_OFF,
    AdjustmentSourceClassification.SHRINKAGE_LOSS,
}


class StockAdjustmentCreate(BaseModel):
    """Authorized manual inventory adjustment request."""

    adjustment_reference: IdentifierStr
    medicine_id: UUID
    batch_id: UUID
    purchase_line_id: UUID | None = None
    adjustment_type: AdjustmentType
    source_classification: AdjustmentSourceClassification | None = None
    inventory_bucket: InventoryBucket = InventoryBucket.SELLABLE
    target_bucket: InventoryBucket | None = None
    quantity_change: SignedQuantityDecimal
    reason: str = Field(min_length=3, max_length=1000)
    reference_note: str | None = Field(default=None, max_length=128)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)

    @field_validator("reference_note")
    @classmethod
    def _clean_ref_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return strip_non_empty(value)

    @model_validator(mode="after")
    def _validate_adjustment_rules(self) -> "StockAdjustmentCreate":
        if self.quantity_change == Decimal("0"):
            raise ValueError("quantity_change must be non-zero.")
        if self.target_bucket is not None:
            if self.target_bucket == self.inventory_bucket:
                raise ValueError("target_bucket must differ from inventory_bucket.")
            if self.quantity_change >= Decimal("0"):
                raise ValueError(
                    "Bucket-transfer adjustments require a negative quantity_change "
                    "on the source bucket."
                )
        if self.quantity_change > Decimal("0"):
            if self.adjustment_type in _NEGATIVE_ONLY_TYPES:
                raise ValueError(
                    f"Adjustment type '{self.adjustment_type.value}' cannot have a positive "
                    "quantity_change."
                )
            if self.source_classification is None:
                raise ValueError(
                    "Positive stock adjustments require an explicit source_classification."
                )
            if self.source_classification in _LOSS_ONLY_CLASSIFICATIONS:
                raise ValueError(
                    f"source_classification '{self.source_classification.value}' is not valid "
                    "for positive adjustments."
                )
        return self


class StockAdjustmentRead(BaseModel):
    """Full stock adjustment record representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    adjustment_reference: str
    medicine_id: UUID
    batch_id: UUID
    purchase_line_id: UUID | None
    adjustment_type: AdjustmentType
    source_classification: AdjustmentSourceClassification | None
    inventory_bucket: InventoryBucket
    target_bucket: InventoryBucket | None
    quantity_change: SignedQuantityDecimal
    quantity: PositiveQuantityDecimal
    previous_quantity: QuantityDecimal
    new_quantity: QuantityDecimal
    target_previous_quantity: QuantityDecimal | None
    target_new_quantity: QuantityDecimal | None
    unlinked_lot_quantity_delta: SignedQuantityDecimal
    reason: str
    reference_note: str | None
    performed_by: UUID
    created_at: datetime
