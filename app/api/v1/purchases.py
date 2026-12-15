"""Purchase lifecycle and stock intake API routes."""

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
    project_purchase_for_actor,
    project_purchase_line_for_actor,
)
from app.db.session import get_db
from app.models.enums import PurchaseStatus
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.schemas.purchase import (
    PurchaseCancelRequest,
    PurchaseCreate,
    PurchaseLineCreate,
    PurchaseLineRead,
    PurchaseLineReadPublic,
    PurchaseLineUpdate,
    PurchaseRead,
    PurchaseReadPublic,
    PurchaseUpdate,
)
from app.services.purchase_service import PurchaseService

router = APIRouter(prefix="/purchases", tags=["Purchases"])

PurchaseSortField = Literal[
    "purchase_date",
    "purchase_reference",
    "invoice_reference",
    "status",
    "total_amount",
    "created_at",
    "received_at",
]


@router.get(
    "",
    response_model=PaginatedResponse[PurchaseRead | PurchaseReadPublic],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List and filter purchases",
    description=(
        "List purchases with supplier, status, date-range, and reference search filters. "
        "Cost and monetary fields are omitted for STAFF."
    ),
)
def list_purchases(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    supplier_id: UUID | None = Query(default=None),
    purchase_status: PurchaseStatus | None = Query(default=None, alias="status"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    sort_by: PurchaseSortField = Query(default="purchase_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[PurchaseRead | PurchaseReadPublic]:
    """List and filter purchases with role-based cost projection."""
    items, total = PurchaseService(db, settings).list_purchases(
        actor,
        page=page,
        page_size=page_size,
        supplier_id=supplier_id,
        status=purchase_status,
        date_from=date_from,
        date_to=date_to,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=lambda item: project_purchase_for_actor(item, actor),
    )


@router.post(
    "",
    response_model=PurchaseRead | PurchaseReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a DRAFT purchase",
    description=(
        "Create a supplier purchase in DRAFT status. Does not increase batch stock until "
        "POST /purchases/{id}/receive succeeds. Supports Idempotency-Key."
    ),
)
def create_purchase(
    payload: PurchaseCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Create a DRAFT purchase with optional idempotency."""
    service = PurchaseService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint="POST /api/v1/purchases",
        idempotency_key=idempotency_key,
        payload_for_hash=payload.model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED,
        action_fn=lambda key, req_hash: service.create_purchase(
            actor, payload, idempotency_key=key, request_hash=req_hash
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.get(
    "/{purchase_id}",
    response_model=PurchaseRead | PurchaseReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get purchase details",
    description="Retrieve a purchase and its lines. Cost fields are redacted for STAFF.",
)
def get_purchase(
    purchase_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PurchaseRead | PurchaseReadPublic:
    """Get a single purchase by ID."""
    purchase = PurchaseService(db, settings).get_purchase(actor, purchase_id)
    return project_purchase_for_actor(purchase, actor)


@router.patch(
    "/{purchase_id}",
    response_model=PurchaseRead | PurchaseReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update a DRAFT purchase",
    description="Update header fields of a DRAFT purchase. Rejects RECEIVED/CANCELLED records.",
)
def update_draft_purchase(
    purchase_id: UUID,
    payload: PurchaseUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PurchaseRead | PurchaseReadPublic:
    """Update draft purchase metadata."""
    purchase = PurchaseService(db, settings).update_draft_purchase(actor, purchase_id, payload)
    return project_purchase_for_actor(purchase, actor)


@router.get(
    "/{purchase_id}/lines",
    response_model=list[PurchaseLineRead | PurchaseLineReadPublic],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List purchase lines",
    description="Retrieve all line items for a purchase. Cost fields are redacted for STAFF.",
)
def list_purchase_lines(
    purchase_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> list[PurchaseLineRead | PurchaseLineReadPublic]:
    """List lines for a purchase."""
    lines = PurchaseService(db, settings).list_purchase_lines(actor, purchase_id)
    return [project_purchase_line_for_actor(line, actor) for line in lines]


@router.post(
    "/{purchase_id}/lines",
    response_model=PurchaseRead | PurchaseReadPublic,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Add a line to a DRAFT purchase",
)
def add_purchase_line(
    purchase_id: UUID,
    payload: PurchaseLineCreate,
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PurchaseRead | PurchaseReadPublic:
    """Add a line item to a draft purchase."""
    purchase = PurchaseService(db, settings).add_purchase_line(actor, purchase_id, payload)
    return project_purchase_for_actor(purchase, actor)


@router.patch(
    "/{purchase_id}/lines/{line_id}",
    response_model=PurchaseRead | PurchaseReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update a line on a DRAFT purchase",
)
def update_purchase_line(
    purchase_id: UUID,
    line_id: UUID,
    payload: PurchaseLineUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PurchaseRead | PurchaseReadPublic:
    """Update a line item on a draft purchase."""
    purchase = PurchaseService(db, settings).update_purchase_line(
        actor, purchase_id, line_id, payload
    )
    return project_purchase_for_actor(purchase, actor)


@router.post(
    "/{purchase_id}/receive",
    response_model=PurchaseRead | PurchaseReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Receive/post purchase and commit stock intake atomically",
    description=(
        "Atomically validates all lines, creates or updates batches, increases sellable stock, "
        "records immutable StockLedger entries, marks the purchase RECEIVED, and emits audit "
        "events. Supports Idempotency-Key."
    ),
)
def receive_purchase(
    purchase_id: UUID,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Receive a DRAFT purchase and commit batch stock intake."""
    service = PurchaseService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/purchases/{purchase_id}/receive",
        idempotency_key=idempotency_key,
        payload_for_hash={"purchase_id": str(purchase_id), "action": "receive"},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: service.receive_purchase(
            actor, purchase_id, idempotency_key=key, request_hash=req_hash
        ),
    )
    return JSONResponse(status_code=http_status, content=body)


@router.post(
    "/{purchase_id}/cancel",
    response_model=PurchaseRead | PurchaseReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Cancel an eligible DRAFT purchase",
    description="Cancel a DRAFT purchase with a mandatory reason. Supports Idempotency-Key.",
)
def cancel_purchase(
    purchase_id: UUID,
    payload: PurchaseCancelRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    actor: ActorContext = Depends(require_permissions(Permission.PURCHASES_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Cancel a DRAFT purchase."""
    service = PurchaseService(db, settings)
    http_status, body = service.execute_idempotent(
        actor=actor,
        endpoint=f"POST /api/v1/purchases/{purchase_id}/cancel",
        idempotency_key=idempotency_key,
        payload_for_hash={"purchase_id": str(purchase_id), **payload.model_dump(mode="json")},
        status_code=status.HTTP_200_OK,
        action_fn=lambda key, req_hash: service.cancel_purchase(
            actor,
            purchase_id,
            reason=payload.reason,
            idempotency_key=key,
            request_hash=req_hash,
        ),
    )
    return JSONResponse(status_code=http_status, content=body)
