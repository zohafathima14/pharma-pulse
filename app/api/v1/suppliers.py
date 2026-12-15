"""Supplier directory API routes."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_permissions
from app.core.permissions import ActorContext, Permission
from app.db.session import get_db
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse, StatusUpdateRequest
from app.schemas.supplier import SupplierCreate, SupplierRead, SupplierUpdate
from app.services.supplier_service import SupplierService

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])

SupplierSortField = Literal["name", "created_at", "updated_at"]


@router.get(
    "",
    response_model=PaginatedResponse[SupplierRead],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List and search suppliers",
    description=(
        "Search suppliers by name or contact details (contact person, phone, email), "
        "filter by active status, and paginate results. Accessible to all authenticated roles."
    ),
)
def list_suppliers(
    page: int = Query(default=1, ge=1, description="1-based page index"),
    page_size: int = Query(default=25, ge=1, le=100, description="Items per page (max 100)"),
    search: str | None = Query(
        default=None,
        max_length=200,
        description="Case-insensitive substring match against supplier name or contact details",
    ),
    is_active: bool | None = Query(default=None, description="Filter by active status"),
    sort_by: SupplierSortField = Query(default="name", description="Field to sort by"),
    sort_dir: Literal["asc", "desc"] = Query(default="asc", description="Sort direction"),
    actor: ActorContext = Depends(require_permissions(Permission.SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SupplierRead]:
    """List, search, filter, sort, and paginate supplier records."""
    items, total = SupplierService(db).list_suppliers(
        actor,
        page=page,
        page_size=page_size,
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=SupplierRead.model_validate,
    )


@router.post(
    "",
    response_model=SupplierRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a supplier",
    description=(
        "Create a supplier record with optional GSTIN validation. Requires ADMIN or MANAGER."
    ),
)
def create_supplier(
    payload: SupplierCreate,
    actor: ActorContext = Depends(require_permissions(Permission.SUPPLIERS_WRITE)),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Create a supplier record."""
    supplier = SupplierService(db).create_supplier(actor, payload)
    return SupplierRead.model_validate(supplier)


@router.get(
    "/{supplier_id}",
    response_model=SupplierRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get supplier details",
    description="Retrieve a single supplier record by UUID.",
)
def get_supplier(
    supplier_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Fetch a supplier by ID."""
    supplier = SupplierService(db).get_supplier(actor, supplier_id)
    return SupplierRead.model_validate(supplier)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update supplier details",
    description=(
        "Partially update supplier fields including optional GSTIN. Requires ADMIN or MANAGER."
    ),
)
def update_supplier(
    supplier_id: UUID,
    payload: SupplierUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.SUPPLIERS_WRITE)),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Update a supplier record."""
    supplier = SupplierService(db).update_supplier(actor, supplier_id, payload)
    return SupplierRead.model_validate(supplier)


@router.patch(
    "/{supplier_id}/status",
    response_model=SupplierRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Activate or deactivate a supplier",
    description=(
        "Toggle active/inactive status for a supplier instead of deleting records with "
        "purchase history. Requires ADMIN or MANAGER."
    ),
)
def update_supplier_status(
    supplier_id: UUID,
    payload: StatusUpdateRequest,
    actor: ActorContext = Depends(require_permissions(Permission.SUPPLIERS_WRITE)),
    db: Session = Depends(get_db),
) -> SupplierRead:
    """Activate or deactivate a supplier."""
    supplier = SupplierService(db).set_supplier_status(
        actor,
        supplier_id,
        is_active=payload.is_active,
        reason=payload.reason,
    )
    return SupplierRead.model_validate(supplier)
