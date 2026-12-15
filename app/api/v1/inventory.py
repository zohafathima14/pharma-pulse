"""Inventory adjustments and read-only inventory reconciliation routes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, require_permissions
from app.core.config import Settings
from app.core.permissions import (
    ActorContext,
    Permission,
    project_batch_reconciliation_for_actor,
    project_reconciliation_report_for_actor,
)
from app.db.session import get_db
from app.models.enums import AdjustmentType, InventoryBucket
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.schemas.reconciliation import (
    BatchReconciliationOperationalRead,
    BatchReconciliationRead,
    InventoryReconciliationReportOperationalRead,
    InventoryReconciliationReportRead,
)
from app.schemas.stock_adjustment import StockAdjustmentCreate, StockAdjustmentRead
from app.services.adjustment_service import AdjustmentService
from app.services.reconciliation_service import ReconciliationService

router = APIRouter(prefix="/inventory", tags=["Inventory Adjustments & Reconciliation"])

AdjustmentSortField = Literal["created_at", "adjustment_reference", "adjustment_type", "quantity"]


@router.post(
    "/adjustments",
    response_model=StockAdjustmentRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create an authorized manual inventory adjustment (ADMIN / MANAGER)",
    description=(
        "Applies a signed adjustment (or bucket transfer to BLOCKED) for damaged, expired, "
        "missing, or physical-count discrepancies, appending StockLedger and AuditEvent rows."
    ),
)
def create_stock_adjustment(
    payload: StockAdjustmentCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.STOCK_ADJUST)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Execute an authorized inventory adjustment."""
    service = AdjustmentService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint="POST /api/v1/inventory/adjustments",
        idempotency_key=idempotency_key,
        payload_for_hash=payload.model_dump(mode="json"),
        action_fn=lambda key, req_hash: (
            status.HTTP_201_CREATED,
            StockAdjustmentRead.model_validate(
                service.create_adjustment(
                    actor, payload, idempotency_key=key, request_hash=req_hash
                )
            ).model_dump(mode="json"),
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/adjustments",
    response_model=PaginatedResponse[StockAdjustmentRead],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List inventory adjustment history",
)
def list_stock_adjustments(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    medicine_id: UUID | None = Query(default=None),
    batch_id: UUID | None = Query(default=None),
    adjustment_type: AdjustmentType | None = Query(default=None),
    inventory_bucket: InventoryBucket | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort_by: AdjustmentSortField = Query(default="created_at"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    actor: ActorContext = Depends(require_permissions(Permission.STOCK_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[StockAdjustmentRead]:
    """Filter and paginate inventory adjustment records (read-only for STAFF/AUDITOR)."""
    items, total = AdjustmentService(db, settings).list_adjustments(
        actor,
        page=page,
        page_size=page_size,
        medicine_id=medicine_id,
        batch_id=batch_id,
        adjustment_type=adjustment_type,
        inventory_bucket=inventory_bucket,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=StockAdjustmentRead.model_validate,
    )


@router.get(
    "/adjustments/{adjustment_id}",
    response_model=StockAdjustmentRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get inventory adjustment details",
)
def get_stock_adjustment(
    adjustment_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.STOCK_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> StockAdjustmentRead:
    """Retrieve a single stock adjustment by ID."""
    adj = AdjustmentService(db, settings).get_adjustment(actor, adjustment_id)
    return StockAdjustmentRead.model_validate(adj)


@router.get(
    "/reconciliation",
    response_model=(
        InventoryReconciliationReportRead | InventoryReconciliationReportOperationalRead
    ),
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="Run read-only global inventory reconciliation report",
    description=(
        "Compares batch buckets, receipt-lot remaining balances, and StockLedger sums without "
        "mutating inventory. Full valuation shown to ADMIN/AUDITOR; operational view for MANAGER."
    ),
)
def get_inventory_reconciliation(
    actor: ActorContext = Depends(require_permissions(Permission.RECONCILIATION_RUN)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> InventoryReconciliationReportRead | InventoryReconciliationReportOperationalRead:
    """Generate a read-only discrepancy report across all batches."""
    report = ReconciliationService(db, settings).run_reconciliation(actor)
    return project_reconciliation_report_for_actor(report, actor)


@router.get(
    "/reconciliation/{batch_id}",
    response_model=BatchReconciliationRead | BatchReconciliationOperationalRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Run read-only inventory reconciliation for a single batch",
)
def get_batch_reconciliation(
    batch_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.RECONCILIATION_RUN)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> BatchReconciliationRead | BatchReconciliationOperationalRead:
    """Generate a read-only discrepancy report for one batch."""
    report = ReconciliationService(db, settings).run_reconciliation(actor, batch_id=batch_id)
    return project_batch_reconciliation_for_actor(report.batches[0], actor)
