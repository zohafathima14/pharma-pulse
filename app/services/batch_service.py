"""Read-only batch inventory query service."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.core.permissions import ActorContext, Permission, require_permission
from app.domain.expiry import get_business_date
from app.models.batch import Batch
from app.models.enums import BatchStatus
from app.models.settings import PharmacySettings
from app.repositories.batch_repository import BatchRepository
from app.repositories.medicine_repository import MedicineRepository


class BatchService:
    """Provides read-only access to batch inventory with RBAC enforcement."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = BatchRepository(db)
        self.medicine_repo = MedicineRepository(db)

    def _current_business_date(self):
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        return get_business_date(tz)

    def list_batches(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        medicine_id: UUID | None = None,
        supplier_id: UUID | None = None,
        status: BatchStatus | None = None,
        batch_number: str | None = None,
        expired_only: bool | None = None,
        sort_by: str = "expiry_date",
        sort_dir: str = "asc",
    ) -> tuple[list[Batch], int]:
        """List, filter, sort, and paginate batches."""
        require_permission(actor, Permission.BATCHES_READ)
        business_date = self._current_business_date() if expired_only is not None else None
        return self.repo.list_batches(
            page=page,
            page_size=page_size,
            medicine_id=medicine_id,
            supplier_id=supplier_id,
            status=status,
            batch_number=batch_number,
            expired_only=expired_only,
            business_date=business_date,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_batch(self, actor: ActorContext, batch_id: UUID) -> Batch:
        """Fetch a single batch by ID."""
        require_permission(actor, Permission.BATCHES_READ)
        batch = self.repo.get_by_id(batch_id)
        if batch is None:
            raise ResourceNotFoundError("Batch not found.")
        return batch

    def list_batches_for_medicine(
        self,
        actor: ActorContext,
        medicine_id: UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        status: BatchStatus | None = None,
        expired_only: bool | None = None,
        sort_by: str = "expiry_date",
        sort_dir: str = "asc",
    ) -> tuple[list[Batch], int]:
        """List batches belonging to a specific medicine (verifies medicine exists)."""
        require_permission(actor, Permission.BATCHES_READ)
        if self.medicine_repo.get_by_id(medicine_id) is None:
            raise ResourceNotFoundError("Medicine not found.")
        business_date = self._current_business_date() if expired_only is not None else None
        return self.repo.list_batches(
            page=page,
            page_size=page_size,
            medicine_id=medicine_id,
            status=status,
            expired_only=expired_only,
            business_date=business_date,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
