"""Application service for Medicine master management with RBAC and auditing."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.permissions import ActorContext, Permission, require_permission
from app.db.session import transaction_scope
from app.models.medicine import Medicine
from app.repositories.medicine_repository import MedicineRepository
from app.schemas.medicine import MedicineCreate, MedicineUpdate
from app.services.audit_service import AuditService


def _medicine_snapshot(medicine: Medicine) -> dict[str, Any]:
    return {
        "medicine_code": medicine.medicine_code,
        "name": medicine.name,
        "generic_name": medicine.generic_name,
        "brand": medicine.brand,
        "manufacturer": medicine.manufacturer,
        "category": medicine.category,
        "dosage_form": medicine.dosage_form,
        "strength": medicine.strength,
        "unit_of_measurement": medicine.unit_of_measurement,
        "barcode": medicine.barcode,
        "reorder_level": str(medicine.reorder_level),
        "target_stock": str(medicine.target_stock) if medicine.target_stock is not None else None,
        "is_active": medicine.is_active,
    }


class MedicineService:
    """Handles Medicine catalogue operations with service-layer RBAC and audit logging."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = MedicineRepository(db)
        self.audit = AuditService(db)

    def list_medicines(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        search: str | None = None,
        category: str | None = None,
        manufacturer: str | None = None,
        is_active: bool | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
    ) -> tuple[list[Medicine], int]:
        """Search, filter, sort, and paginate medicines."""
        require_permission(actor, Permission.MEDICINES_READ)
        return self.repo.list_medicines(
            page=page,
            page_size=page_size,
            search=search,
            category=category,
            manufacturer=manufacturer,
            is_active=is_active,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_medicine(self, actor: ActorContext, medicine_id: UUID) -> Medicine:
        """Retrieve a single medicine record by ID."""
        require_permission(actor, Permission.MEDICINES_READ)
        medicine = self.repo.get_by_id(medicine_id)
        if medicine is None:
            raise ResourceNotFoundError("Medicine not found.")
        return medicine

    def create_medicine(self, actor: ActorContext, data: MedicineCreate) -> Medicine:
        """Create a new medicine catalogue entry and emit MEDICINE_CREATED audit."""
        require_permission(actor, Permission.MEDICINES_WRITE)

        with transaction_scope(self.db):
            if self.repo.get_by_code(data.medicine_code) is not None:
                raise ConflictError(
                    f"Medicine code '{data.medicine_code}' already exists.",
                    code="DUPLICATE_MEDICINE_CODE",
                )

            medicine = Medicine(**data.model_dump())
            self.repo.add(medicine)
            self.audit.record_event(
                action="MEDICINE_CREATED",
                entity_type="medicine",
                entity_id=str(medicine.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_medicine_snapshot(medicine),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return medicine

    def update_medicine(
        self,
        actor: ActorContext,
        medicine_id: UUID,
        data: MedicineUpdate,
    ) -> Medicine:
        """Partially update a medicine record and record update/status audit events."""
        require_permission(actor, Permission.MEDICINES_WRITE)
        updates = data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            medicine = self.repo.get_by_id(medicine_id)
            if medicine is None:
                raise ResourceNotFoundError("Medicine not found.")

            before = _medicine_snapshot(medicine)
            was_active = medicine.is_active

            for field, value in updates.items():
                setattr(medicine, field, value)

            self.db.flush()
            after = _medicine_snapshot(medicine)

            if before != after:
                status_changed = "is_active" in updates and was_active != medicine.is_active
                non_status_changed = any(
                    k != "is_active" and before.get(k) != after.get(k) for k in after
                )
                if non_status_changed or not status_changed:
                    self.audit.record_event(
                        action="MEDICINE_UPDATED",
                        entity_type="medicine",
                        entity_id=str(medicine.id),
                        actor_user_id=actor.user_id,
                        actor_role=actor.role.value,
                        before_data=before,
                        after_data=after,
                        request_id=actor.request_id,
                        ip_address=actor.ip_address,
                    )
                if status_changed:
                    self.audit.record_event(
                        action=(
                            "MEDICINE_ACTIVATED" if medicine.is_active else "MEDICINE_DEACTIVATED"
                        ),
                        entity_type="medicine",
                        entity_id=str(medicine.id),
                        actor_user_id=actor.user_id,
                        actor_role=actor.role.value,
                        before_data={"is_active": was_active},
                        after_data={"is_active": medicine.is_active},
                        request_id=actor.request_id,
                        ip_address=actor.ip_address,
                    )
        return medicine

    def set_medicine_status(
        self,
        actor: ActorContext,
        medicine_id: UUID,
        *,
        is_active: bool,
        reason: str | None = None,
    ) -> Medicine:
        """Activate or deactivate a medicine record with dedicated audit logging."""
        require_permission(actor, Permission.MEDICINES_WRITE)

        with transaction_scope(self.db):
            medicine = self.repo.get_by_id(medicine_id)
            if medicine is None:
                raise ResourceNotFoundError("Medicine not found.")

            if medicine.is_active != is_active:
                previous = medicine.is_active
                medicine.is_active = is_active
                self.db.flush()
                self.audit.record_event(
                    action="MEDICINE_ACTIVATED" if is_active else "MEDICINE_DEACTIVATED",
                    entity_type="medicine",
                    entity_id=str(medicine.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data={"is_active": previous},
                    after_data={"is_active": is_active},
                    reason=reason,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
        return medicine

    def delete_medicine(self, actor: ActorContext, medicine_id: UUID) -> None:
        """Delete only unreferenced medicines; block deletion when history exists."""
        require_permission(actor, Permission.MEDICINES_WRITE)

        with transaction_scope(self.db):
            medicine = self.repo.get_by_id(medicine_id)
            if medicine is None:
                raise ResourceNotFoundError("Medicine not found.")
            if self.repo.is_referenced(medicine.id):
                raise ConflictError(
                    "Cannot delete medicine referenced by batches or transaction history; "
                    "deactivate it instead.",
                    code="MEDICINE_REFERENCED",
                )
            before = _medicine_snapshot(medicine)
            self.repo.delete(medicine)
            self.audit.record_event(
                action="MEDICINE_DELETED",
                entity_type="medicine",
                entity_id=str(medicine_id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
