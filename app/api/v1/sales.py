"""Sales workflow API routes: drafts, FEFO preview, atomic posting, allocations & invoice."""

from datetime import date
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
    project_sale_allocation_for_actor,
    project_sale_for_actor,
    project_sale_invoice_for_actor,
    project_sale_preview_for_actor,
)
from app.db.session import get_db
from app.models.enums import SaleStatus
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.schemas.sale import (
    SaleAllocationRead,
    SaleAllocationReadPublic,
    SaleCreate,
    SaleInvoiceRead,
    SaleInvoiceReadPublic,
    SaleLineCreate,
    SaleLineUpdate,
    SalePreviewResponse,
    SalePreviewResponsePublic,
    SaleRead,
    SaleReadPublic,
    SaleReasonRequest,
    SaleUpdate,
)
from app.services.sales_service import SalesService

router = APIRouter(prefix="/sales", tags=["Sales"])

SaleSortField = Literal[
    "sale_date",
    "sale_reference",
    "status",
    "grand_total",
    "created_at",
    "posted_at",
]


@router.get(
    "",
    response_model=PaginatedResponse[SaleRead | SaleReadPublic],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List and filter sales",
    description=(
        "Filter sales by status, date range, operator, and reference/customer search. "
        "COGS and gross profit fields are redacted for STAFF."
    ),
)
def list_sales(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    sale_status: SaleStatus | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    created_by: UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    sort_by: SaleSortField = Query(default="sale_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    actor: ActorContext = Depends(require_permissions(Permission.SALES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[SaleRead | SaleReadPublic]:
    """List sales with role-based COGS/profit projection."""
    items, total = SalesService(db, settings).list_sales(
        actor,
        page=page,
        page_size=page_size,
        status=sale_status,
        date_from=date_from,
        date_to=date_to,
        created_by=created_by,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=lambda item: project_sale_for_actor(item, actor),
    )


@router.post(
    "",
    response_model=SaleRead | SaleReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a DRAFT sale",
    description=(
        "Create a sale in DRAFT status with optional walk-in customer fields. "
        "Inventory is not deducted until POST /sales/{id}/post. Supports Idempotency-Key."
    ),
)
def create_sale(
    payload: SaleCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Create a DRAFT sale with optional idempotency."""
    service = SalesService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint="POST /api/v1/sales",
        idempotency_key=idempotency_key,
        payload_for_hash=payload.model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED,
        action_fn=lambda key, req_hash: service.create_sale(
            actor, payload, idempotency_key=key, request_hash=req_hash
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/{sale_id}",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get sale details",
)
def get_sale(
    sale_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleRead | SaleReadPublic:
    """Retrieve a single sale with lines and allocations."""
    sale = SalesService(db, settings).get_sale(actor, sale_id)
    return project_sale_for_actor(sale, actor)


@router.patch(
    "/{sale_id}",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update a DRAFT sale",
)
def update_draft_sale(
    sale_id: UUID,
    payload: SaleUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleRead | SaleReadPublic:
    """Update DRAFT sale metadata."""
    sale = SalesService(db, settings).update_draft_sale(actor, sale_id, payload)
    return project_sale_for_actor(sale, actor)


@router.post(
    "/{sale_id}/lines",
    response_model=SaleRead | SaleReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Add a line to a DRAFT sale",
)
def add_sale_line(
    sale_id: UUID,
    payload: SaleLineCreate,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleRead | SaleReadPublic:
    """Add a medicine line item to a DRAFT sale."""
    sale = SalesService(db, settings).add_sale_line(actor, sale_id, payload)
    return project_sale_for_actor(sale, actor)


@router.patch(
    "/{sale_id}/lines/{line_id}",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update a line on a DRAFT sale",
)
def update_sale_line(
    sale_id: UUID,
    line_id: UUID,
    payload: SaleLineUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleRead | SaleReadPublic:
    """Update a medicine line item on a DRAFT sale."""
    sale = SalesService(db, settings).update_sale_line(actor, sale_id, line_id, payload)
    return project_sale_for_actor(sale, actor)


@router.post(
    "/{sale_id}/preview",
    response_model=SalePreviewResponse | SalePreviewResponsePublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Dry-run FEFO + FIFO lot allocation preview",
    description=(
        "Computes projected FEFO batch and intra-batch FIFO receipt-lot allocations without "
        "mutating inventory. COGS and gross profit are omitted for STAFF."
    ),
)
def preview_sale(
    sale_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SalePreviewResponse | SalePreviewResponsePublic:
    """Preview FEFO allocation without committing stock deductions."""
    preview = SalesService(db, settings).preview_sale(actor, sale_id)
    return project_sale_preview_for_actor(preview, actor)


@router.post(
    "/{sale_id}/post",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Atomically allocate FEFO+FIFO lots and post sale",
    description=(
        "Locks eligible batches deterministically, allocates FEFO across batches and FIFO across "
        "receipt lots, deducts sellable stock, creates SaleAllocation and StockLedger rows, "
        "computes exact COGS & gross profit, and marks sale POSTED. Supports Idempotency-Key."
    ),
)
def post_sale(
    sale_id: UUID,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Post a DRAFT sale atomically."""
    service = SalesService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/sales/{sale_id}/post",
        idempotency_key=idempotency_key,
        payload_for_hash={"sale_id": str(sale_id), "action": "post"},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: service.post_sale(
            actor, sale_id, idempotency_key=key, request_hash=req_hash
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.post(
    "/{sale_id}/cancel",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Cancel an eligible DRAFT sale",
)
def cancel_sale(
    sale_id: UUID,
    payload: SaleReasonRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.SALES_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Cancel a DRAFT sale."""
    service = SalesService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/sales/{sale_id}/cancel",
        idempotency_key=idempotency_key,
        payload_for_hash={"sale_id": str(sale_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: service.cancel_sale(
            actor,
            sale_id,
            reason=payload.reason,
            idempotency_key=key,
            request_hash=req_hash,
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.post(
    "/{sale_id}/reverse",
    response_model=SaleRead | SaleReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Reverse a POSTED sale (ADMIN / MANAGER only)",
)
def reverse_sale(
    sale_id: UUID,
    payload: SaleReasonRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.SALES_REVERSE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Reverse a posted sale and restore batch/lot stock via SALE_REVERSAL ledger entries."""
    service = SalesService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/sales/{sale_id}/reverse",
        idempotency_key=idempotency_key,
        payload_for_hash={"sale_id": str(sale_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: service.reverse_sale(
            actor,
            sale_id,
            reason=payload.reason,
            idempotency_key=key,
            request_hash=req_hash,
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/{sale_id}/allocations",
    response_model=list[SaleAllocationRead | SaleAllocationReadPublic],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List batch and lot allocations for a sale",
)
def get_sale_allocations(
    sale_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> list[SaleAllocationRead | SaleAllocationReadPublic]:
    """Retrieve batch/lot allocations for a sale with cost projection."""
    allocs = SalesService(db, settings).get_sale_allocations(actor, sale_id)
    return [project_sale_allocation_for_actor(alloc, actor) for alloc in allocs]


@router.get(
    "/{sale_id}/invoice",
    response_model=SaleInvoiceRead | SaleInvoiceReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Retrieve invoice view for a sale",
)
def get_sale_invoice(
    sale_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.SALES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleInvoiceRead | SaleInvoiceReadPublic:
    """Retrieve customer invoice details with COGS/profit omitted for STAFF."""
    invoice = SalesService(db, settings).get_sale_invoice(actor, sale_id)
    return project_sale_invoice_for_actor(invoice, actor)
