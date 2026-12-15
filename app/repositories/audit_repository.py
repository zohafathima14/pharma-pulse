"""Repository for append-only AuditEvent persistence and scoped queries."""

from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent


class AuditRepository:
    """Encapsulates append-only writes and permission-scoped reads for AuditEvent."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def append(self, event: AuditEvent) -> AuditEvent:
        """Append a new immutable audit event."""
        self.db.add(event)
        self.db.flush()
        return event

    def list_events(
        self,
        *,
        page: int,
        page_size: int,
        action: str | None = None,
        entity_type: str | None = None,
        actor_user_id: UUID | None = None,
        allowed_actions: frozenset[str] | None = None,
    ) -> tuple[list[AuditEvent], int]:
        """Query audit events with optional action/entity/actor and RBAC filters."""
        base_stmt: Select[tuple[AuditEvent]] = select(AuditEvent)
        count_stmt = select(func.count()).select_from(AuditEvent)

        filters = []
        if allowed_actions is not None:
            filters.append(AuditEvent.action.in_(allowed_actions))
        if action:
            filters.append(AuditEvent.action == action)
        if entity_type:
            filters.append(AuditEvent.entity_type == entity_type)
        if actor_user_id is not None:
            filters.append(AuditEvent.actor_user_id == actor_user_id)

        for cond in filters:
            base_stmt = base_stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        total = int(self.db.scalar(count_stmt) or 0)
        offset = (page - 1) * page_size
        stmt = base_stmt.order_by(AuditEvent.created_at.desc()).offset(offset).limit(page_size)
        return list(self.db.scalars(stmt).all()), total
