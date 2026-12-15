"""Application service for recording and querying immutable audit events."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logging import redact_sensitive_data
from app.core.permissions import (
    OPERATIONAL_AUDIT_ACTIONS,
    ActorContext,
    Permission,
    require_any_permission,
)
from app.models.audit import AuditEvent
from app.repositories.audit_repository import AuditRepository


class AuditService:
    """Writes redacted audit entries and enforces role-scoped audit visibility."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AuditRepository(db)

    def record_event(
        self,
        *,
        action: str,
        entity_type: str,
        request_id: str,
        actor_user_id: UUID | None = None,
        actor_role: str | None = None,
        entity_id: str | None = None,
        before_data: dict[str, Any] | None = None,
        after_data: dict[str, Any] | None = None,
        reason: str | None = None,
        ip_address: str | None = None,
    ) -> AuditEvent:
        """Append a sanitized AuditEvent within the caller's active transaction."""
        sanitized_before = redact_sensitive_data(before_data) if before_data is not None else None
        sanitized_after = redact_sensitive_data(after_data) if after_data is not None else None
        event = AuditEvent(
            actor_user_id=actor_user_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before_json=sanitized_before,
            after_json=sanitized_after,
            reason=reason,
            request_id=request_id,
            ip_address=ip_address,
        )
        return self.repo.append(event)

    def list_events(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        action: str | None = None,
        entity_type: str | None = None,
        actor_user_id: UUID | None = None,
    ) -> tuple[list[AuditEvent], int]:
        """List audit events scoped by ADMIN/AUDITOR full vs MANAGER operational access."""
        require_any_permission(
            actor,
            Permission.AUDIT_READ_FULL,
            Permission.AUDIT_READ_OPERATIONAL,
        )
        allowed_actions = (
            None if actor.has_permission(Permission.AUDIT_READ_FULL) else OPERATIONAL_AUDIT_ACTIONS
        )
        return self.repo.list_events(
            page=page,
            page_size=page_size,
            action=action,
            entity_type=entity_type,
            actor_user_id=actor_user_id,
            allowed_actions=allowed_actions,
        )
