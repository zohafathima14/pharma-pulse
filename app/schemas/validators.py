"""Shared Pydantic v2 type aliases and domain validators."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field

_EXACT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def parse_exact_date(value: Any) -> date:
    """Require an exact YYYY-MM-DD calendar date; reject MM/YYYY and fuzzy strings."""
    if isinstance(value, datetime):
        raise ValueError("Provide an exact YYYY-MM-DD date, not a datetime.")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if not _EXACT_DATE_RE.match(cleaned):
            raise ValueError("Exact date in YYYY-MM-DD format is required (MM/YYYY is rejected).")
        try:
            return date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("Invalid calendar date.") from exc
    raise ValueError("Exact date in YYYY-MM-DD format is required.")


def parse_strict_decimal(value: Any) -> Decimal:
    """Parse Decimal from string/int/Decimal while rejecting binary floats."""
    if isinstance(value, float):
        raise ValueError(
            "Floating-point numbers are not allowed for Decimal fields; pass a string or Decimal."
        )
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid Decimal value.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Decimal value must be finite.")
        return value
    if isinstance(value, (int, str)):
        try:
            dec = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError("Invalid decimal format.") from exc
        if not dec.is_finite():
            raise ValueError("Decimal value must be finite.")
        return dec
    raise ValueError("Invalid decimal value.")


def strip_non_empty(value: str) -> str:
    """Trim whitespace and reject blank strings."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value must not be blank.")
    return cleaned


def validate_optional_gstin(value: str | None) -> str | None:
    """Normalize and validate optional Indian GSTIN format when provided."""
    if value is None:
        return None
    cleaned = value.strip().upper()
    if not cleaned:
        return None
    if not _GSTIN_RE.match(cleaned):
        raise ValueError("Invalid GSTIN format (expected 15-character alphanumeric GSTIN).")
    return cleaned


ExactDate = Annotated[date, BeforeValidator(parse_exact_date)]
QuantityDecimal = Annotated[
    Decimal,
    BeforeValidator(parse_strict_decimal),
    Field(ge=Decimal("0"), max_digits=12, decimal_places=3),
]
PositiveQuantityDecimal = Annotated[
    Decimal,
    BeforeValidator(parse_strict_decimal),
    Field(gt=Decimal("0"), max_digits=12, decimal_places=3),
]
SignedQuantityDecimal = Annotated[
    Decimal,
    BeforeValidator(parse_strict_decimal),
    Field(max_digits=12, decimal_places=3),
]
MoneyDecimal = Annotated[
    Decimal,
    BeforeValidator(parse_strict_decimal),
    Field(ge=Decimal("0"), max_digits=12, decimal_places=4),
]
GstRateDecimal = Annotated[
    Decimal,
    BeforeValidator(parse_strict_decimal),
    Field(ge=Decimal("0"), le=Decimal("100"), max_digits=5, decimal_places=2),
]
IdentifierStr = Annotated[
    str,
    Field(min_length=1, max_length=64),
    AfterValidator(strip_non_empty),
]
OptionalGstinStr = Annotated[str | None, AfterValidator(validate_optional_gstin)]
