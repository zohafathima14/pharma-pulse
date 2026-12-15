"""Application service for Supplier master management with RBAC and auditing."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.permissions import ActorContext, Permission, require_permission
from app.db.session import transaction_scope
from app.models.supplier import Supplier
from app.repositories.supplier_repository import SupplierRepository
from app.schemas.supplier import SupplierCreate, SupplierUpdate
from app.services.audit_service import AuditService


def _supplier_snapshot(supplier: Supplier) -> dict[str, Any]:
    return {
        "name": supplier.name,
        "contact_person": supplier.contact_person,
        "phone": supplier.phone,
        "email": supplier.email,
        "address": supplier.address,
        "gstin": supplier.gstin,
        "is_active": supplier.is_active,
    }


class SupplierService:
    """Handles Supplier directory operations with service-layer RBAC and auditing."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = SupplierRepository(db)
        self.audit = AuditService(db)

    def list_suppliers(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        search: str | None = None,
        is_active: bool | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
    ) -> tuple[list[Supplier], int]:
        """Search, filter, sort, and paginate suppliers."""
        require_permission(actor, Permission.SUPPLIERS_READ)
        return self.repo.list_suppliers(
            page=page,
            page_size=page_size,
            search=search,
            is_active=is_active,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_supplier(self, actor: ActorContext, supplier_id: UUID) -> Supplier:
        """Retrieve a single supplier record by ID."""
        require_permission(actor, Permission.SUPPLIERS_READ)
        supplier = self.repo.get_by_id(supplier_id)
        if supplier is None:
            raise ResourceNotFoundError("Supplier not found.")
        return supplier

    def create_supplier(self, actor: ActorContext, data: SupplierCreate) -> Supplier:
        """Create a supplier record and emit SUPPLIER_CREATED audit."""
        require_permission(actor, Permission.SUPPLIERS_WRITE)

        with transaction_scope(self.db):
            supplier = Supplier(**data.model_dump())
            self.repo.add(supplier)
            self.audit.record_event(
                action="SUPPLIER_CREATED",
                entity_type="supplier",
                entity_id=str(supplier.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_supplier_snapshot(supplier),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return supplier

    def update_supplier(
        self,
        actor: ActorContext,
        supplier_id: UUID,
        data: SupplierUpdate,
    ) -> Supplier:
        """Partially update a supplier record and emit update/status audit events."""
        require_permission(actor, Permission.SUPPLIERS_WRITE)
        updates = data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            supplier = self.repo.get_by_id(supplier_id)
            if supplier is None:
                raise ResourceNotFoundError("Supplier not found.")

            before = _supplier_snapshot(supplier)
            was_active = supplier.is_active

            for field, value in updates.items():
                setattr(supplier, field, value)

            self.db.flush()
            after = _supplier_snapshot(supplier)

            if before != after:
                status_changed = "is_active" in updates and was_active != supplier.is_active
                non_status_changed = any(
                    k != "is_active" and before.get(k) != after.get(k) for k in after
                )
                if non_status_changed or not status_changed:
                    self.audit.record_event(
                        action="SUPPLIER_UPDATED",
                        entity_type="supplier",
                        entity_id=str(supplier.id),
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
                            "SUPPLIER_ACTIVATED" if supplier.is_active else "SUPPLIER_DEACTIVATED"
                        ),
                        entity_type="supplier",
                        entity_id=str(supplier.id),
                        actor_user_id=actor.user_id,
                        actor_role=actor.role.value,
                        before_data={"is_active": was_active},
                        after_data={"is_active": supplier.is_active},
                        request_id=actor.request_id,
                        ip_address=actor.ip_address,
                    )
        return supplier

    def set_supplier_status(
        self,
        actor: ActorContext,
        supplier_id: UUID,
        *,
        is_active: bool,
        reason: str | None = None,
    ) -> Supplier:
        """Activate or deactivate a supplier record with dedicated audit logging."""
        require_permission(actor, Permission.SUPPLIERS_WRITE)

        with transaction_scope(self.db):
            supplier = self.repo.get_by_id(supplier_id)
            if supplier is None:
                raise ResourceNotFoundError("Supplier not found.")

            if supplier.is_active != is_active:
                previous = supplier.is_active
                supplier.is_active = is_active
                self.db.flush()
                self.audit.record_event(
                    action="SUPPLIER_ACTIVATED" if is_active else "SUPPLIER_DEACTIVATED",
                    entity_type="supplier",
                    entity_id=str(supplier.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data={"is_active": previous},
                    after_data={"is_active": is_active},
                    reason=reason,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
        return supplier

    def delete_supplier(self, actor: ActorContext, supplier_id: UUID) -> None:
        """Delete only unreferenced suppliers; block deletion when purchase history exists."""
        require_permission(actor, Permission.SUPPLIERS_WRITE)

        with transaction_scope(self.db):
            supplier = self.repo.get_by_id(supplier_id)
            if supplier is None:
                raise ResourceNotFoundError("Supplier not found.")
            if self.repo.is_referenced(supplier.id):
                raise ConflictError(
                    "Cannot delete supplier referenced by purchase or batch history; "
                    "deactivate it instead.",
                    code="SUPPLIER_REFERENCED",
                )
            before = _supplier_snapshot(supplier)
            self.repo.delete(supplier)
            self.audit.record_event(
                action="SUPPLIER_DELETED",
                entity_type="supplier",
                entity_id=str(supplier_id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
