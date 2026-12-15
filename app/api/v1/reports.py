"""Read-only monitoring and reporting API routes."""

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, require_permissions
from app.core.config import Settings
from app.core.permissions import ActorContext, Permission
from app.db.session import get_db
from app.models.enums import (
    ExpiryCategory,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    StockHealthStatus,
)
from app.schemas.common import ErrorResponse
from app.schemas.reports import (
    DashboardSummaryRead,
    ExpiryReportResponse,
    InventoryValuationReportRead,
    LowStockReportResponse,
    StockMovementReportResponse,
)
from app.services.reports_service import ReportsService

router = APIRouter(prefix="/reports", tags=["Monitoring & Reports"])


@router.get(
    "/dashboard",
    response_model=DashboardSummaryRead,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Get operational inventory dashboard summary",
    description=(
        "Returns non-mutating active medicine counts, active batch counts, separated bucket "
        "unit totals (sellable/quarantined/blocked), expired & expiring-soon batch counts, "
        "and low-stock/out-of-stock medicine counts."
    ),
)
def get_dashboard_summary(
    actor: ActorContext = Depends(require_permissions(Permission.DASHBOARD_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> DashboardSummaryRead:
    """Retrieve executive operational dashboard summary."""
    return ReportsService(db, settings).get_dashboard_summary(actor)


@router.get(
    "/expiry",
    response_model=ExpiryReportResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Get dynamic batch expiry monitoring report",
    description=(
        "Classifies batches against live business_date (CRITICAL=expired, URGENT, WARNING, "
        "UPCOMING, SAFE). Keeps expired stock in a dedicated section and separates sellable, "
        "quarantined, and blocked quantities."
    ),
)
def get_expiry_report(
    category: ExpiryCategory | None = Query(default=None),
    medicine_id: UUID | None = Query(default=None),
    include_safe: bool = Query(default=True),
    include_zero_stock: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(require_permissions(Permission.ALERTS_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ExpiryReportResponse:
    """Retrieve dynamic batch expiry monitoring alerts and expired stock list."""
    return ReportsService(db, settings).get_expiry_report(
        actor,
        category=category,
        medicine_id=medicine_id,
        include_safe=include_safe,
        include_zero_stock=include_zero_stock,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/low-stock",
    response_model=LowStockReportResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Get medicine-level low-stock and out-of-stock report",
    description=(
        "Aggregates eligible sellable stock (ACTIVE, non-expired) per medicine, excluding "
        "quarantined, blocked, and expired quantities, and classifies stock health."
    ),
)
def get_low_stock_report(
    stock_status: StockHealthStatus | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None, max_length=100),
    include_inactive: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(require_permissions(Permission.ALERTS_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> LowStockReportResponse:
    """Retrieve medicine-level low-stock alerts and stock health breakdown."""
    return ReportsService(db, settings).get_low_stock_report(
        actor,
        stock_status=stock_status,
        category=category,
        include_inactive=include_inactive,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/inventory-valuation",
    response_model=InventoryValuationReportRead,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Get operational receipt-cost inventory valuation report (ADMIN / MANAGER / AUDITOR)",
    description=(
        "Values receipt-backed inventory using PurchaseLine.unit_cost and SaleReturnAllocation "
        "provenance. Reports unlinked/unvalued quantities separately without cost fabrication. "
        "Denied for STAFF."
    ),
)
def get_inventory_valuation(
    medicine_id: UUID | None = Query(default=None),
    batch_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(
        require_permissions(Permission.COSTS_READ, Permission.REPORTS_READ)
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> InventoryValuationReportRead:
    """Retrieve operational FIFO receipt-cost valuation across stock buckets."""
    return ReportsService(db, settings).get_inventory_valuation(
        actor,
        medicine_id=medicine_id,
        batch_id=batch_id,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/stock-movements",
    response_model=StockMovementReportResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Query read-only immutable stock movement history",
    description=(
        "Paginated movement report backed by append-only StockLedger entries with source and "
        "destination buckets, reference documents, and actor metadata."
    ),
)
def get_stock_movements(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    medicine_id: UUID | None = Query(default=None),
    batch_id: UUID | None = Query(default=None),
    transaction_type: LedgerTransactionType | None = Query(default=None),
    reference_type: LedgerReferenceType | None = Query(default=None),
    inventory_bucket: InventoryBucket | None = Query(default=None),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(require_permissions(Permission.STOCK_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> StockMovementReportResponse:
    """Retrieve filtered, paginated stock ledger movements."""
    return ReportsService(db, settings).get_stock_movements(
        actor,
        date_from=date_from,
        date_to=date_to,
        medicine_id=medicine_id,
        batch_id=batch_id,
        transaction_type=transaction_type,
        reference_type=reference_type,
        inventory_bucket=inventory_bucket,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
