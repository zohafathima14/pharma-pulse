"""Read-only batch inventory API routes."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, require_permissions
from app.core.config import Settings
from app.core.permissions import ActorContext, Permission, project_batch_for_actor
from app.db.session import get_db
from app.models.enums import BatchStatus
from app.repositories.pagination import build_paginated_response
from app.schemas.batch import BatchRead, BatchReadPublic
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.services.batch_service import BatchService

router = APIRouter(tags=["Batches"])

BatchSortField = Literal[
    "expiry_date",
    "received_date",
    "batch_number",
    "sellable_quantity",
    "created_at",
]


@router.get(
    "/batches",
    response_model=PaginatedResponse[BatchRead | BatchReadPublic],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List and filter batch inventory (read-only)",
    description=(
        "Filter batches by medicine, supplier, status, batch number, and dynamic expiry status. "
        "Purchase cost reference is omitted for STAFF."
    ),
)
def list_batches(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    medicine_id: UUID | None = Query(default=None),
    supplier_id: UUID | None = Query(default=None),
    batch_status: BatchStatus | None = Query(default=None, alias="status"),
    batch_number: str | None = Query(default=None, max_length=64),
    expired_only: bool | None = Query(
        default=None,
        description="Filter dynamically by expiry_date < pharmacy business date",
    ),
    sort_by: BatchSortField = Query(default="expiry_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="asc"),
    actor: ActorContext = Depends(require_permissions(Permission.BATCHES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[BatchRead | BatchReadPublic]:
    """List batches (read-only) with role-based cost projection."""
    items, total = BatchService(db, settings).list_batches(
        actor,
        page=page,
        page_size=page_size,
        medicine_id=medicine_id,
        supplier_id=supplier_id,
        status=batch_status,
        batch_number=batch_number,
        expired_only=expired_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=lambda item: project_batch_for_actor(item, actor),
    )


@router.get(
    "/batches/{batch_id}",
    response_model=BatchRead | BatchReadPublic,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get batch details (read-only)",
)
def get_batch(
    batch_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.BATCHES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> BatchRead | BatchReadPublic:
    """Get a single batch by ID."""
    batch = BatchService(db, settings).get_batch(actor, batch_id)
    return project_batch_for_actor(batch, actor)


@router.get(
    "/medicines/{medicine_id}/batches",
    response_model=PaginatedResponse[BatchRead | BatchReadPublic],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List batches for a medicine (read-only)",
)
def list_medicine_batches(
    medicine_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    batch_status: BatchStatus | None = Query(default=None, alias="status"),
    expired_only: bool | None = Query(default=None),
    sort_by: BatchSortField = Query(default="expiry_date"),
    sort_dir: Literal["asc", "desc"] = Query(default="asc"),
    actor: ActorContext = Depends(require_permissions(Permission.BATCHES_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> PaginatedResponse[BatchRead | BatchReadPublic]:
    """List batches belonging to a specific medicine."""
    items, total = BatchService(db, settings).list_batches_for_medicine(
        actor,
        medicine_id,
        page=page,
        page_size=page_size,
        status=batch_status,
        expired_only=expired_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=lambda item: project_batch_for_actor(item, actor),
    )
