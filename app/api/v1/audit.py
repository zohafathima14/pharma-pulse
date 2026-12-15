"""Read-only audit event endpoint with role-scoped visibility."""

import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_any_of
from app.core.permissions import ActorContext, Permission
from app.db.session import get_db
from app.schemas.audit import AuditEventRead
from app.schemas.common import PaginatedResponse
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-events", tags=["Audit"])


@router.get(
    "",
    response_model=PaginatedResponse[AuditEventRead],
    summary="List audit events scoped by actor permissions",
)
def list_audit_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    action: str | None = Query(default=None, max_length=64),
    entity_type: str | None = Query(default=None, max_length=64),
    actor_user_id: UUID | None = Query(default=None),
    actor: ActorContext = Depends(
        require_any_of(Permission.AUDIT_READ_FULL, Permission.AUDIT_READ_OPERATIONAL)
    ),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditEventRead]:
    """Return full audit history for ADMIN/AUDITOR or operational events for MANAGER."""
    items, total = AuditService(db).list_events(
        actor,
        page=page,
        page_size=page_size,
        action=action,
        entity_type=entity_type,
        actor_user_id=actor_user_id,
    )
    total_pages = max(1, math.ceil(total / page_size)) if total else 0
    return PaginatedResponse[AuditEventRead](
        items=[AuditEventRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
