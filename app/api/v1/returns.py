"""Customer sales returns, quarantine inspections, and supplier purchase return routes."""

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
    project_return_inspection_summary_for_actor,
    project_sale_return_for_actor,
    project_supplier_return_for_actor,
)
from app.db.session import get_db
from app.models.enums import ReturnApprovalStatus
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.schemas.sale_return import (
    ReturnInspectionCreate,
    ReturnInspectionSummaryRead,
    ReturnInspectionSummaryReadPublic,
    SaleReturnCreate,
    SaleReturnRead,
    SaleReturnReadPublic,
)
from app.schemas.supplier_return import (
    SupplierReturnCreate,
    SupplierReturnRead,
    SupplierReturnReadPublic,
)
from app.services.returns_service import ReturnsService

router = APIRouter(tags=["Returns & Quarantine"])

SaleReturnSortField = Literal["return_date", "return_reference", "approval_status", "created_at"]
SupplierReturnSortField = Literal["return_date", "return_reference", "created_at"]


@router.post(
    "/sales/{sale_id}/returns",
    response_model=SaleReturnRead | SaleReturnReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a customer return into quarantine",
    description=(
        "Creates a return referencing a POSTED sale. Returned stock always enters QUARANTINED "
        "pending authorized inspection. Supports Idempotency-Key. Cost fields omitted for STAFF."
    ),
)
def create_sale_return(
    sale_id: UUID,
    payload: SaleReturnCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.RETURNS_CREATE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Record a customer sales return entering quarantine."""
    service = ReturnsService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/sales/{sale_id}/returns",
        idempotency_key=idempotency_key,
        payload_for_hash={"sale_id": str(sale_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_201_CREATED,
        action_fn=lambda key, req_hash: (
            status.HTTP_201_CREATED,
            project_sale_return_for_actor(
                service.create_sale_return(
                    actor, sale_id, payload, idempotency_key=key, request_hash=req_hash
                ),
                actor,
            ).model_dump(mode="json"),
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/sales/{sale_id}/returns",
    response_model=PaginatedResponse[SaleReturnRead | SaleReturnReadPublic],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List customer returns for a sale",
)
def list_sale_returns(
    sale_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    approval_status: ReturnApprovalStatus | None = Query(default=None),
    sort_by: SaleReturnSortField = Query(default="return_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    actor: ActorContext = Depends(require_permissions(Permission.RETURNS_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[SaleReturnRead | SaleReturnReadPublic]:
    """List customer returns associated with a specific sale."""
    items, total = ReturnsService(db, settings).list_returns_for_sale(
        actor,
        sale_id,
        page=page,
        page_size=page_size,
        approval_status=approval_status,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=lambda item: project_sale_return_for_actor(item, actor),
    )


@router.get(
    "/returns/{return_id}",
    response_model=SaleReturnRead | SaleReturnReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get customer sale return details",
)
def get_sale_return(
    return_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.RETURNS_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SaleReturnRead | SaleReturnReadPublic:
    """Retrieve a single customer return with lines and role-based cost redaction."""
    sale_return = ReturnsService(db, settings).get_sale_return(actor, return_id)
    return project_sale_return_for_actor(sale_return, actor)


@router.post(
    "/returns/{return_id}/inspect",
    response_model=ReturnInspectionSummaryRead | ReturnInspectionSummaryReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Inspect quarantined returned stock (ADMIN / MANAGER only)",
    description=(
        "Classify quarantined stock into QUARANTINED, APPROVED_FOR_RESALE, DAMAGED, or DISPOSED. "
        "Expired or non-ACTIVE batches can never be released to SELLABLE."
    ),
)
def inspect_sale_return(
    return_id: UUID,
    payload: ReturnInspectionCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.RETURNS_APPROVE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Authorize and record inspection outcome for quarantined returned units."""
    service = ReturnsService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/returns/{return_id}/inspect",
        idempotency_key=idempotency_key,
        payload_for_hash={"return_id": str(return_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: (
            status.HTTP_200_OK,
            project_return_inspection_summary_for_actor(
                service.inspect_sale_return(
                    actor, return_id, payload, idempotency_key=key, request_hash=req_hash
                ),
                actor,
            ).model_dump(mode="json"),
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/returns/{return_id}/inspection",
    response_model=ReturnInspectionSummaryRead | ReturnInspectionSummaryReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Retrieve return quarantine inspection status and decision history",
)
def get_return_inspection(
    return_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.RETURNS_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ReturnInspectionSummaryRead | ReturnInspectionSummaryReadPublic:
    """Get inspection outcomes and history for a sale return."""
    summary = ReturnsService(db, settings).get_return_inspection_summary(actor, return_id)
    return project_return_inspection_summary_for_actor(summary, actor)


@router.post(
    "/purchases/{purchase_id}/returns",
    response_model=SupplierReturnRead | SupplierReturnReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a supplier purchase return (ADMIN / MANAGER only)",
    description=(
        "Return unconsumed stock from a RECEIVED purchase line back to the supplier. "
        "Deducts PurchaseLine.remaining_quantity and batch sellable stock atomically."
    ),
)
def create_supplier_return(
    purchase_id: UUID,
    payload: SupplierReturnCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Create a supplier return referencing received purchase lines."""
    service = ReturnsService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/purchases/{purchase_id}/returns",
        idempotency_key=idempotency_key,
        payload_for_hash={"purchase_id": str(purchase_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_201_CREATED,
        action_fn=lambda key, req_hash: (
            status.HTTP_201_CREATED,
            project_supplier_return_for_actor(
                service.create_supplier_return(
                    actor, purchase_id, payload, idempotency_key=key, request_hash=req_hash
                ),
                actor,
            ).model_dump(mode="json"),
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/purchases/{purchase_id}/returns",
    response_model=PaginatedResponse[SupplierReturnRead | SupplierReturnReadPublic],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List supplier returns for a purchase",
)
def list_supplier_returns(
    purchase_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    sort_by: SupplierReturnSortField = Query(default="return_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[SupplierReturnRead | SupplierReturnReadPublic]:
    """List supplier returns for a purchase with STAFF cost redaction."""
    items, total = ReturnsService(db, settings).list_supplier_returns_for_purchase(
        actor,
        purchase_id,
        page=page,
        page_size=page_size,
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
        mapper=lambda item: project_supplier_return_for_actor(item, actor),
    )
