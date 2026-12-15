"""Medicine catalogue API routes."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_permissions
from app.core.permissions import ActorContext, Permission
from app.db.session import get_db
from app.repositories.pagination import build_paginated_response
from app.schemas.common import ErrorResponse, PaginatedResponse, StatusUpdateRequest
from app.schemas.medicine import MedicineCreate, MedicineRead, MedicineUpdate
from app.services.medicine_service import MedicineService

router = APIRouter(prefix="/medicines", tags=["Medicines"])

MedicineSortField = Literal[
    "name",
    "medicine_code",
    "generic_name",
    "category",
    "manufacturer",
    "reorder_level",
    "created_at",
    "updated_at",
]


@router.get(
    "",
    response_model=PaginatedResponse[MedicineRead],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List and search medicines",
    description=(
        "Search medicines by name or generic name, filter by category, manufacturer, "
        "and active status, and sort/paginate results. Accessible to all authenticated roles."
    ),
)
def list_medicines(
    page: int = Query(default=1, ge=1, description="1-based page index"),
    page_size: int = Query(default=25, ge=1, le=100, description="Items per page (max 100)"),
    search: str | None = Query(
        default=None,
        max_length=200,
        description="Case-insensitive substring match against medicine name or generic name",
    ),
    category: str | None = Query(default=None, max_length=100, description="Exact category filter"),
    manufacturer: str | None = Query(
        default=None, max_length=150, description="Exact manufacturer filter"
    ),
    is_active: bool | None = Query(default=None, description="Filter by active status"),
    sort_by: MedicineSortField = Query(default="name", description="Field to sort by"),
    sort_dir: Literal["asc", "desc"] = Query(default="asc", description="Sort direction"),
    actor: ActorContext = Depends(require_permissions(Permission.MEDICINES_READ)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[MedicineRead]:
    """List, search, filter, sort, and paginate medicine catalogue records."""
    items, total = MedicineService(db).list_medicines(
        actor,
        page=page,
        page_size=page_size,
        search=search,
        category=category,
        manufacturer=manufacturer,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return build_paginated_response(
        items,
        total=total,
        page=page,
        page_size=page_size,
        mapper=MedicineRead.model_validate,
    )


@router.post(
    "",
    response_model=MedicineRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a medicine catalogue entry",
    description="Create a new medicine with a unique medicine_code. Requires ADMIN or MANAGER.",
)
def create_medicine(
    payload: MedicineCreate,
    actor: ActorContext = Depends(require_permissions(Permission.MEDICINES_WRITE)),
    db: Session = Depends(get_db),
) -> MedicineRead:
    """Create a medicine record."""
    medicine = MedicineService(db).create_medicine(actor, payload)
    return MedicineRead.model_validate(medicine)


@router.get(
    "/{medicine_id}",
    response_model=MedicineRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Get medicine details",
    description="Retrieve a single medicine record by UUID.",
)
def get_medicine(
    medicine_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.MEDICINES_READ)),
    db: Session = Depends(get_db),
) -> MedicineRead:
    """Fetch a medicine by ID."""
    medicine = MedicineService(db).get_medicine(actor, medicine_id)
    return MedicineRead.model_validate(medicine)


@router.patch(
    "/{medicine_id}",
    response_model=MedicineRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update medicine details",
    description="Partially update medicine attributes. Requires ADMIN or MANAGER.",
)
def update_medicine(
    medicine_id: UUID,
    payload: MedicineUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.MEDICINES_WRITE)),
    db: Session = Depends(get_db),
) -> MedicineRead:
    """Update a medicine record."""
    medicine = MedicineService(db).update_medicine(actor, medicine_id, payload)
    return MedicineRead.model_validate(medicine)


@router.patch(
    "/{medicine_id}/status",
    response_model=MedicineRead,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Activate or deactivate a medicine",
    description=(
        "Toggle active/inactive status for a medicine instead of deleting historical records. "
        "Requires ADMIN or MANAGER."
    ),
)
def update_medicine_status(
    medicine_id: UUID,
    payload: StatusUpdateRequest,
    actor: ActorContext = Depends(require_permissions(Permission.MEDICINES_WRITE)),
    db: Session = Depends(get_db),
) -> MedicineRead:
    """Activate or deactivate a medicine."""
    medicine = MedicineService(db).set_medicine_status(
        actor,
        medicine_id,
        is_active=payload.is_active,
        reason=payload.reason,
    )
    return MedicineRead.model_validate(medicine)
