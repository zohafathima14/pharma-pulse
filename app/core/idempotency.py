"""Scoped idempotency service backed by IdempotencyRecord."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models.audit import IdempotencyRecord


def compute_request_hash(payload: Any) -> str:
    """Compute deterministic SHA-256 hash for an arbitrary JSON-serializable payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class IdempotencyService:
    """Handles idempotency lookups and response caching inside active DB transactions."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def lookup(
        self,
        *,
        actor_user_id: UUID,
        endpoint: str,
        idempotency_key: str,
        request_hash: str,
    ) -> tuple[int, dict[str, Any]] | None:
        """Return stored response for matching key+hash, or raise ConflictError on mismatch."""
        stmt = select(IdempotencyRecord).where(
            IdempotencyRecord.actor_user_id == actor_user_id,
            IdempotencyRecord.endpoint == endpoint,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
        record = self.db.scalar(stmt)
        if record is None:
            return None

        now = datetime.now(UTC)
        if _ensure_utc(record.expires_at) <= now:
            self.db.delete(record)
            self.db.flush()
            return None

        if record.request_hash != request_hash:
            raise ConflictError(
                "Idempotency-Key was already used with a different request payload.",
                code="IDEMPOTENCY_CONFLICT",
            )
        return record.response_status, record.response_body

    def store(
        self,
        *,
        actor_user_id: UUID,
        endpoint: str,
        idempotency_key: str,
        request_hash: str,
        response_status: int,
        response_body: dict[str, Any],
        ttl_hours: int = 24,
    ) -> IdempotencyRecord:
        """Persist idempotency response inside the caller's active transaction."""
        now = datetime.now(UTC)
        record = IdempotencyRecord(
            actor_user_id=actor_user_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response_status=response_status,
            response_body=response_body,
            expires_at=now + timedelta(hours=ttl_hours),
        )
        self.db.add(record)
        self.db.flush()
        return record
