"""ORM model registry ensuring Alembic discovers all domain tables."""

from app.db.base import Base
from app.models.audit import AuditEvent, IdempotencyRecord
from app.models.batch import Batch
from app.models.medicine import Medicine
from app.models.purchase import Purchase, PurchaseLine
from app.models.sale import Sale, SaleAllocation, SaleLine
from app.models.sale_return import (
    ReturnInspection,
    SaleReturn,
    SaleReturnAllocation,
    SaleReturnLine,
)
from app.models.settings import PharmacySettings
from app.models.stock_adjustment import StockAdjustment
from app.models.stock_ledger import ImmutableRecordError, StockLedger
from app.models.supplier import Supplier
from app.models.supplier_return import SupplierReturn, SupplierReturnLine
from app.models.user import RefreshToken, User

__all__ = [
    "AuditEvent",
    "Base",
    "Batch",
    "IdempotencyRecord",
    "ImmutableRecordError",
    "Medicine",
    "PharmacySettings",
    "Purchase",
    "PurchaseLine",
    "RefreshToken",
    "ReturnInspection",
    "Sale",
    "SaleAllocation",
    "SaleLine",
    "SaleReturn",
    "SaleReturnAllocation",
    "SaleReturnLine",
    "StockAdjustment",
    "StockLedger",
    "Supplier",
    "SupplierReturn",
    "SupplierReturnLine",
    "User",
]
