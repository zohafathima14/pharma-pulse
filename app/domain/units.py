"""Medicine unit-of-measurement quantity validation rules."""

from decimal import Decimal

from app.core.exceptions import DomainValidationError

_DISCRETE_UNITS: frozenset[str] = frozenset(
    {
        "tablet",
        "tablets",
        "capsule",
        "capsules",
        "strip",
        "strips",
        "bottle",
        "bottles",
        "vial",
        "vials",
        "ampoule",
        "ampoules",
        "box",
        "boxes",
        "pack",
        "packs",
        "tube",
        "tubes",
        "sachet",
        "sachets",
        "piece",
        "pieces",
        "unit",
        "units",
    }
)


def validate_quantity_for_unit(
    quantity: Decimal,
    unit_of_measurement: str,
    *,
    allow_fractional: bool = False,
) -> None:
    """Enforce integer quantities for discrete units unless fractional mode is enabled."""
    if quantity <= Decimal("0"):
        raise DomainValidationError("Quantity must be greater than zero.")

    normalized_unit = unit_of_measurement.strip().lower()
    if (
        not allow_fractional
        and normalized_unit in _DISCRETE_UNITS
        and quantity != quantity.to_integral_value()
    ):
        raise DomainValidationError(
            f"Fractional quantity '{quantity}' is not permitted for discrete unit "
            f"'{unit_of_measurement}'."
        )
