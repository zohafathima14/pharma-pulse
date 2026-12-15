"""Medicine-level low-stock and stock availability classification helpers."""

from decimal import Decimal

from app.models.enums import StockHealthStatus


def classify_stock_health(
    *,
    available_sellable_quantity: Decimal,
    reorder_level: Decimal,
) -> StockHealthStatus:
    """Classify medicine sellable availability into OUT_OF_STOCK, LOW_STOCK, or ADEQUATE."""
    if available_sellable_quantity <= Decimal("0"):
        return StockHealthStatus.OUT_OF_STOCK
    if available_sellable_quantity <= reorder_level:
        return StockHealthStatus.LOW_STOCK
    return StockHealthStatus.ADEQUATE
