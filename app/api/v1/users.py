"""ADMIN-only user management routes."""

import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_permissions
from app.core.permissions import ActorContext, Permission
from app.db.session import get_db
from app.schemas.auth import SessionRevocationResponse
from app.schemas.common import PaginatedResponse
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "",
    response_model=PaginatedResponse[UserRead],
    summary="List user accounts (ADMIN only)",
)
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    actor: ActorContext = Depends(require_permissions(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> PaginatedResponse[UserRead]:
    """Return paginated users without exposing password hashes."""
    items, total = UserService(db).list_users(actor, page=page, page_size=page_size)
    total_pages = max(1, math.ceil(total / page_size)) if total else 0
    return PaginatedResponse[UserRead](
        items=[UserRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create user account (ADMIN only)",
)
def create_user(
    payload: UserCreate,
    actor: ActorContext = Depends(require_permissions(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserRead:
    """Create a new user with role assignment."""
    user = UserService(db).create_user(actor, payload)
    return UserRead.model_validate(user)


@router.get(
    "/{user_id}",
    response_model=UserRead,
    summary="Get user account details (ADMIN only)",
)
def get_user(
    user_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserRead:
    """Retrieve a single user account."""
    user = UserService(db).get_user(actor, user_id)
    return UserRead.model_validate(user)


@router.patch(
    "/{user_id}",
    response_model=UserRead,
    summary="Update user profile, role, or activation status (ADMIN only)",
)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    actor: ActorContext = Depends(require_permissions(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserRead:
    """Update user role/status while protecting self-escalation and last active ADMIN."""
    user = UserService(db).update_user(actor, user_id, payload)
    return UserRead.model_validate(user)


@router.post(
    "/{user_id}/revoke-sessions",
    response_model=SessionRevocationResponse,
    summary="Revoke all active refresh sessions for a user (ADMIN only)",
)
def revoke_user_sessions(
    user_id: UUID,
    actor: ActorContext = Depends(require_permissions(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> SessionRevocationResponse:
    """Administratively revoke all active refresh tokens for the target user."""
    revoked_count = UserService(db).revoke_user_sessions(actor, user_id)
    return SessionRevocationResponse(
        user_id=user_id,
        revoked_count=revoked_count,
        message="Active refresh sessions revoked.",
    )
