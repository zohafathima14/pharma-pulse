"""Application service for purchase lifecycle and atomic stock intake."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    DomainValidationError,
    ResourceNotFoundError,
)
from app.core.idempotency import IdempotencyService, compute_request_hash
from app.core.permissions import (
    ActorContext,
    Permission,
    project_purchase_for_actor,
    require_permission,
)
from app.db.session import transaction_scope
from app.domain.expiry import get_business_date, is_batch_expired
from app.domain.pricing import (
    TaxCalculationMode,
    calculate_header_totals,
    calculate_line_amounts,
)
from app.domain.units import validate_quantity_for_unit
from app.models.batch import Batch
from app.models.enums import BatchStatus, DiscountType, PurchaseStatus
from app.models.medicine import Medicine
from app.models.purchase import Purchase, PurchaseLine
from app.models.settings import PharmacySettings
from app.models.supplier import Supplier
from app.repositories.batch_repository import BatchRepository
from app.repositories.medicine_repository import MedicineRepository
from app.repositories.purchase_repository import PurchaseRepository
from app.repositories.supplier_repository import SupplierRepository
from app.schemas.purchase import (
    PurchaseCreate,
    PurchaseLineCreate,
    PurchaseLineUpdate,
    PurchaseUpdate,
)
from app.services.audit_service import AuditService
from app.services.stock_ledger_service import StockLedgerService


def _supplier_snapshot(supplier: Supplier) -> dict[str, Any]:
    return {
        "id": str(supplier.id),
        "name": supplier.name,
        "contact_person": supplier.contact_person,
        "phone": supplier.phone,
        "email": supplier.email,
        "address": supplier.address,
        "gstin": supplier.gstin,
    }


def _purchase_snapshot(purchase: Purchase) -> dict[str, Any]:
    return {
        "purchase_reference": purchase.purchase_reference,
        "supplier_id": str(purchase.supplier_id),
        "invoice_reference": purchase.invoice_reference,
        "purchase_date": purchase.purchase_date.isoformat(),
        "status": purchase.status.value,
        "subtotal": str(purchase.subtotal),
        "tax_amount": str(purchase.tax_amount),
        "discount_amount": str(purchase.discount_amount),
        "total_amount": str(purchase.total_amount),
        "line_count": len(purchase.lines),
    }


class PurchaseService:
    """Manages draft purchases, edits, cancellations, and atomic stock receipt."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = PurchaseRepository(db)
        self.supplier_repo = SupplierRepository(db)
        self.medicine_repo = MedicineRepository(db)
        self.batch_repo = BatchRepository(db)
        self.ledger = StockLedgerService(db)
        self.audit = AuditService(db)
        self.idempotency = IdempotencyService(db)

    def _check_idempotency_or_none(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> tuple[int, dict[str, Any]] | None:
        if not idempotency_key or not idempotency_key.strip() or request_hash is None:
            return None
        return self.idempotency.lookup(
            actor_user_id=actor.user_id,
            endpoint=endpoint,
            idempotency_key=idempotency_key.strip(),
            request_hash=request_hash,
        )

    def _store_idempotency_in_tx(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        request_hash: str | None,
        status_code: int,
        purchase: Purchase,
    ) -> dict[str, Any]:
        body = project_purchase_for_actor(purchase, actor).model_dump(mode="json")
        if idempotency_key and idempotency_key.strip() and request_hash is not None:
            self.idempotency.store(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=idempotency_key.strip(),
                request_hash=request_hash,
                response_status=status_code,
                response_body=body,
            )
        return body

    def execute_idempotent(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        payload_for_hash: Any,
        status_code: int,
        action_fn,
    ) -> tuple[int, dict[str, Any]]:
        """Execute a purchase mutation atomically with single-transaction idempotency."""
        if not idempotency_key or not idempotency_key.strip():
            purchase = action_fn(None, None)
            return status_code, project_purchase_for_actor(purchase, actor).model_dump(mode="json")

        key = idempotency_key.strip()
        req_hash = compute_request_hash(payload_for_hash)

        cached = self.idempotency.lookup(
            actor_user_id=actor.user_id,
            endpoint=endpoint,
            idempotency_key=key,
            request_hash=req_hash,
        )
        if cached is not None:
            return cached

        try:
            purchase = action_fn(key, req_hash)
            body = project_purchase_for_actor(purchase, actor).model_dump(mode="json")
            return status_code, body
        except IntegrityError:
            self.db.rollback()
            replayed = self.idempotency.lookup(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=key,
                request_hash=req_hash,
            )
            if replayed is not None:
                return replayed
            raise

    def _load_pharmacy_policy(self) -> tuple[date, bool]:
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        allow_fractional = cfg.allow_fractional_quantities if cfg is not None else False
        return get_business_date(tz), allow_fractional

    def _validate_medicine_for_purchase(
        self,
        medicine_id: UUID,
        *,
        quantity: Decimal,
        allow_fractional: bool,
    ) -> Medicine:
        medicine = self.medicine_repo.get_by_id(medicine_id)
        if medicine is None:
            raise ResourceNotFoundError(f"Medicine '{medicine_id}' not found.")
        if not medicine.is_active:
            raise DomainValidationError(
                f"Inactive medicine '{medicine.medicine_code}' cannot be added to purchases."
            )
        validate_quantity_for_unit(
            quantity,
            medicine.unit_of_measurement,
            allow_fractional=allow_fractional,
        )
        return medicine

    def _recalculate_header_totals(self, purchase: Purchase) -> None:
        totals = calculate_header_totals(
            line_totals=[line.line_total for line in purchase.lines],
            line_taxes=[line.tax_amount for line in purchase.lines],
            line_discounts=[line.discount_amount for line in purchase.lines],
            header_discount_type=purchase.discount_type,
            header_discount_value=purchase.discount_value,
        )
        purchase.subtotal = totals.subtotal
        purchase.tax_amount = totals.tax_amount
        purchase.discount_amount = totals.discount_amount
        purchase.total_amount = totals.total_amount

    def _build_line(
        self,
        *,
        line_data: PurchaseLineCreate,
        business_date: date,
        allow_fractional: bool,
    ) -> PurchaseLine:
        ordered_qty = line_data.ordered_quantity
        if ordered_qty is None:
            raise DomainValidationError("ordered_quantity is required.")
        received_qty = (
            line_data.received_quantity if line_data.received_quantity is not None else ordered_qty
        )

        self._validate_medicine_for_purchase(
            line_data.medicine_id,
            quantity=ordered_qty,
            allow_fractional=allow_fractional,
        )
        if received_qty > Decimal("0"):
            self._validate_medicine_for_purchase(
                line_data.medicine_id,
                quantity=received_qty,
                allow_fractional=allow_fractional,
            )
        if is_batch_expired(line_data.expiry_date, business_date):
            raise DomainValidationError(
                f"Batch '{line_data.batch_number}' has expired ({line_data.expiry_date}) "
                f"for business date {business_date}."
            )

        qty_for_cost = received_qty if received_qty > Decimal("0") else ordered_qty
        amounts = calculate_line_amounts(
            quantity=qty_for_cost,
            unit_cost=line_data.unit_cost,
            discount_type=line_data.discount_type,
            discount_value=line_data.discount_value,
            gst_rate=line_data.gst_rate,
            explicit_tax_amount=line_data.tax_amount,
            tax_mode=line_data.tax_mode,
        )

        return PurchaseLine(
            medicine_id=line_data.medicine_id,
            batch_id=None,
            batch_number=line_data.batch_number,
            manufacturing_date=line_data.manufacturing_date,
            expiry_date=line_data.expiry_date,
            ordered_quantity=ordered_qty,
            received_quantity=received_qty,
            unit_cost=line_data.unit_cost,
            gst_rate=line_data.gst_rate,
            tax_amount=amounts.tax_amount,
            discount_type=line_data.discount_type,
            discount_value=line_data.discount_value,
            discount_amount=amounts.discount_amount,
            line_total=amounts.line_total,
        )

    def create_purchase(
        self,
        actor: ActorContext,
        data: PurchaseCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Purchase:
        """Create a DRAFT purchase (does not mutate batches or stock ledger)."""
        require_permission(actor, Permission.PURCHASES_WRITE)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()

            supplier = self.supplier_repo.get_by_id(data.supplier_id)
            if supplier is None:
                raise ResourceNotFoundError("Supplier not found.")
            if not supplier.is_active:
                raise DomainValidationError("Inactive supplier cannot be used for new purchases.")

            if self.repo.get_by_reference(data.purchase_reference) is not None:
                raise ConflictError(
                    f"Purchase reference '{data.purchase_reference}' already exists.",
                    code="DUPLICATE_PURCHASE_REFERENCE",
                )
            if self.repo.get_by_supplier_invoice(supplier.id, data.invoice_reference) is not None:
                raise ConflictError(
                    f"Invoice reference '{data.invoice_reference}' already exists for supplier.",
                    code="DUPLICATE_SUPPLIER_INVOICE",
                )

            lines = [
                self._build_line(
                    line_data=line_in,
                    business_date=business_date,
                    allow_fractional=allow_fractional,
                )
                for line_in in data.lines
            ]

            purchase = Purchase(
                purchase_reference=data.purchase_reference,
                supplier_id=supplier.id,
                supplier_snapshot=_supplier_snapshot(supplier),
                purchase_date=data.purchase_date,
                invoice_reference=data.invoice_reference,
                invoice_date=data.invoice_date,
                status=PurchaseStatus.DRAFT,
                discount_type=data.discount_type,
                discount_value=data.discount_value,
                notes=data.notes,
                created_by=actor.user_id,
                lines=lines,
            )
            self._recalculate_header_totals(purchase)
            self.repo.add(purchase)

            self.audit.record_event(
                action="PURCHASE_CREATED",
                entity_type="purchase",
                entity_id=str(purchase.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_purchase_snapshot(purchase),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint="POST /api/v1/purchases",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=201,
                purchase=purchase,
            )
        return purchase

    def list_purchases(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        supplier_id: UUID | None = None,
        status: PurchaseStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        sort_by: str = "purchase_date",
        sort_dir: str = "desc",
    ) -> tuple[list[Purchase], int]:
        """List, filter, search, sort, and paginate purchases."""
        require_permission(actor, Permission.PURCHASES_READ)
        return self.repo.list_purchases(
            page=page,
            page_size=page_size,
            supplier_id=supplier_id,
            status=status,
            date_from=date_from,
            date_to=date_to,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_purchase(self, actor: ActorContext, purchase_id: UUID) -> Purchase:
        """Retrieve a purchase and its lines."""
        require_permission(actor, Permission.PURCHASES_READ)
        purchase = self.repo.get_by_id(purchase_id)
        if purchase is None:
            raise ResourceNotFoundError("Purchase not found.")
        return purchase

    def list_purchase_lines(self, actor: ActorContext, purchase_id: UUID) -> list[PurchaseLine]:
        """Retrieve all lines for a purchase."""
        purchase = self.get_purchase(actor, purchase_id)
        return list(purchase.lines)

    def update_draft_purchase(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        data: PurchaseUpdate,
    ) -> Purchase:
        """Update header metadata on a DRAFT purchase; reject non-DRAFT purchases."""
        require_permission(actor, Permission.PURCHASES_WRITE)
        updates = data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            purchase = self.repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.DRAFT:
                raise ConflictError(
                    f"Only DRAFT purchases can be modified (current status: "
                    f"'{purchase.status.value}').",
                    code="PURCHASE_NOT_EDITABLE",
                )

            before = _purchase_snapshot(purchase)

            if "invoice_reference" in updates and updates["invoice_reference"] is not None:
                existing = self.repo.get_by_supplier_invoice(
                    purchase.supplier_id, updates["invoice_reference"]
                )
                if existing is not None and existing.id != purchase.id:
                    raise ConflictError(
                        "Invoice reference already exists for this supplier.",
                        code="DUPLICATE_SUPPLIER_INVOICE",
                    )

            for field, value in updates.items():
                setattr(purchase, field, value)

            if purchase.discount_type == DiscountType.NONE and purchase.discount_value != Decimal(
                "0"
            ):
                raise DomainValidationError("discount_value must be 0 when discount_type is NONE.")

            self._recalculate_header_totals(purchase)
            self.db.flush()

            after = _purchase_snapshot(purchase)
            if before != after:
                self.audit.record_event(
                    action="PURCHASE_UPDATED",
                    entity_type="purchase",
                    entity_id=str(purchase.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    before_data=before,
                    after_data=after,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )
        return purchase

    def add_purchase_line(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        line_data: PurchaseLineCreate,
    ) -> Purchase:
        """Append a line item to an existing DRAFT purchase."""
        require_permission(actor, Permission.PURCHASES_WRITE)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()
            purchase = self.repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.DRAFT:
                raise ConflictError(
                    f"Cannot add lines to purchase in status '{purchase.status.value}'.",
                    code="PURCHASE_NOT_EDITABLE",
                )

            before = _purchase_snapshot(purchase)
            line = self._build_line(
                line_data=line_data,
                business_date=business_date,
                allow_fractional=allow_fractional,
            )
            purchase.lines.append(line)
            self._recalculate_header_totals(purchase)
            self.db.flush()

            self.audit.record_event(
                action="PURCHASE_UPDATED",
                entity_type="purchase",
                entity_id=str(purchase.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_purchase_snapshot(purchase),
                reason="Added purchase line",
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return purchase

    def update_purchase_line(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        line_id: UUID,
        line_data: PurchaseLineUpdate,
    ) -> Purchase:
        """Update an existing line item on a DRAFT purchase."""
        require_permission(actor, Permission.PURCHASES_WRITE)
        updates = line_data.model_dump(exclude_unset=True)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()
            purchase = self.repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.DRAFT:
                raise ConflictError(
                    f"Cannot edit lines on purchase in status '{purchase.status.value}'.",
                    code="PURCHASE_NOT_EDITABLE",
                )

            line = self.repo.get_line_by_id(purchase.id, line_id)
            if line is None:
                raise ResourceNotFoundError("Purchase line not found.")

            before = _purchase_snapshot(purchase)
            explicit_tax = updates.pop("tax_amount", None)
            tax_mode = updates.pop("tax_mode", TaxCalculationMode.EXCLUSIVE)

            for field, value in updates.items():
                setattr(line, field, value)

            if line.manufacturing_date is not None and line.manufacturing_date > line.expiry_date:
                raise DomainValidationError("manufacturing_date cannot be after expiry_date.")
            if is_batch_expired(line.expiry_date, business_date):
                raise DomainValidationError(
                    f"Batch '{line.batch_number}' has expired ({line.expiry_date})."
                )

            self._validate_medicine_for_purchase(
                line.medicine_id,
                quantity=line.ordered_quantity,
                allow_fractional=allow_fractional,
            )
            if line.received_quantity > Decimal("0"):
                self._validate_medicine_for_purchase(
                    line.medicine_id,
                    quantity=line.received_quantity,
                    allow_fractional=allow_fractional,
                )

            qty_for_cost = (
                line.received_quantity
                if line.received_quantity > Decimal("0")
                else line.ordered_quantity
            )
            amounts = calculate_line_amounts(
                quantity=qty_for_cost,
                unit_cost=line.unit_cost,
                discount_type=line.discount_type,
                discount_value=line.discount_value,
                gst_rate=line.gst_rate,
                explicit_tax_amount=explicit_tax,
                tax_mode=tax_mode,
            )
            line.tax_amount = amounts.tax_amount
            line.discount_amount = amounts.discount_amount
            line.line_total = amounts.line_total

            self._recalculate_header_totals(purchase)
            self.db.flush()

            self.audit.record_event(
                action="PURCHASE_UPDATED",
                entity_type="purchase",
                entity_id=str(purchase.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_purchase_snapshot(purchase),
                reason=f"Updated purchase line {line.id}",
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
        return purchase

    def cancel_purchase(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        *,
        reason: str,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Purchase:
        """Cancel an eligible DRAFT purchase without modifying stock."""
        require_permission(actor, Permission.PURCHASES_WRITE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            purchase = self.repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.DRAFT:
                raise ConflictError(
                    f"Only DRAFT purchases can be cancelled (current status: "
                    f"'{purchase.status.value}').",
                    code="INVALID_PURCHASE_STATUS",
                )

            before = _purchase_snapshot(purchase)
            purchase.status = PurchaseStatus.CANCELLED
            purchase.cancelled_at = now
            purchase.cancelled_by = actor.user_id
            purchase.cancel_reason = reason
            self.db.flush()

            self.audit.record_event(
                action="PURCHASE_CANCELLED",
                entity_type="purchase",
                entity_id=str(purchase.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_purchase_snapshot(purchase),
                reason=reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/purchases/{purchase_id}/cancel",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                purchase=purchase,
            )
        return purchase

    def receive_purchase(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> Purchase:
        """Atomically validate, create/update batches, append stock ledger, and mark RECEIVED."""
        require_permission(actor, Permission.PURCHASES_WRITE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()

            purchase = self.repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.DRAFT:
                raise ConflictError(
                    f"Purchase cannot be received in status '{purchase.status.value}'.",
                    code="INVALID_PURCHASE_STATUS",
                )
            if not purchase.lines:
                raise DomainValidationError("Cannot receive a purchase with zero line items.")

            supplier = self.supplier_repo.get_by_id(purchase.supplier_id)
            if supplier is None or not supplier.is_active:
                raise DomainValidationError(
                    "Supplier is inactive or unavailable; cannot receive purchase."
                )

            # Lock medicines in deterministic ID order on Postgres to prevent duplicate-batch races
            # and circular deadlocks across concurrent receipts.
            for med_id in sorted({line.medicine_id for line in purchase.lines}, key=str):
                self.batch_repo.lock_medicine(med_id)

            sorted_lines = sorted(
                purchase.lines,
                key=lambda item: (str(item.medicine_id), item.batch_number.lower(), str(item.id)),
            )

            for line in sorted_lines:
                if line.received_quantity <= Decimal("0"):
                    raise DomainValidationError(
                        f"Line '{line.batch_number}' must have positive received_quantity."
                    )

                self._validate_medicine_for_purchase(
                    line.medicine_id,
                    quantity=line.received_quantity,
                    allow_fractional=allow_fractional,
                )

                if (
                    line.manufacturing_date is not None
                    and line.manufacturing_date > line.expiry_date
                ):
                    raise DomainValidationError(
                        f"Invalid manufacturing_date after expiry_date on batch "
                        f"'{line.batch_number}'."
                    )
                if is_batch_expired(line.expiry_date, business_date):
                    raise DomainValidationError(
                        f"Cannot receive expired batch '{line.batch_number}' "
                        f"(expiry {line.expiry_date} < business date {business_date})."
                    )

                batch = self.batch_repo.get_by_medicine_and_batch_number(
                    line.medicine_id,
                    line.batch_number,
                    for_update=True,
                )

                if batch is None:
                    batch = Batch(
                        medicine_id=line.medicine_id,
                        supplier_id=purchase.supplier_id,
                        batch_number=line.batch_number,
                        manufacturing_date=line.manufacturing_date,
                        expiry_date=line.expiry_date,
                        received_date=business_date,
                        sellable_quantity=Decimal("0.000"),
                        quarantined_quantity=Decimal("0.000"),
                        blocked_quantity=Decimal("0.000"),
                        purchase_cost_reference=line.unit_cost,
                        status=BatchStatus.ACTIVE,
                    )
                    self.batch_repo.add(batch)
                    self.audit.record_event(
                        action="BATCH_CREATED",
                        entity_type="batch",
                        entity_id=str(batch.id),
                        actor_user_id=actor.user_id,
                        actor_role=actor.role.value,
                        after_data={
                            "medicine_id": str(batch.medicine_id),
                            "batch_number": batch.batch_number,
                            "expiry_date": batch.expiry_date.isoformat(),
                            "manufacturing_date": (
                                batch.manufacturing_date.isoformat()
                                if batch.manufacturing_date
                                else None
                            ),
                        },
                        request_id=actor.request_id,
                        ip_address=actor.ip_address,
                    )
                else:
                    if batch.status == BatchStatus.BLOCKED:
                        raise ConflictError(
                            f"Batch '{batch.batch_number}' is currently BLOCKED and cannot "
                            f"accept sellable receipts.",
                            code="BATCH_BLOCKED",
                        )
                    if batch.expiry_date != line.expiry_date:
                        raise ConflictError(
                            f"Expiry date mismatch for existing batch '{batch.batch_number}': "
                            f"expected {batch.expiry_date}, got {line.expiry_date}.",
                            code="BATCH_EXPIRY_MISMATCH",
                        )
                    if (
                        batch.manufacturing_date is not None
                        and line.manufacturing_date is not None
                        and batch.manufacturing_date != line.manufacturing_date
                    ):
                        raise ConflictError(
                            f"Manufacturing date mismatch for existing batch "
                            f"'{batch.batch_number}'.",
                            code="BATCH_MFG_DATE_MISMATCH",
                        )
                    if batch.manufacturing_date is None and line.manufacturing_date is not None:
                        batch.manufacturing_date = line.manufacturing_date
                    if batch.status == BatchStatus.CLOSED:
                        batch.status = BatchStatus.ACTIVE
                    # Update reference cost only; historical PurchaseLine.unit_cost stays intact.
                    batch.purchase_cost_reference = line.unit_cost

                line.batch_id = batch.id
                line.remaining_quantity = line.received_quantity
                ledger_entry = self.ledger.record_purchase_receipt(
                    batch=batch,
                    quantity=line.received_quantity,
                    purchase_id=purchase.id,
                    actor=actor,
                    reason=f"Purchase receipt {purchase.purchase_reference}",
                )

                self.audit.record_event(
                    action="STOCK_RECEIVED",
                    entity_type="stock_ledger",
                    entity_id=str(ledger_entry.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    after_data={
                        "purchase_id": str(purchase.id),
                        "purchase_line_id": str(line.id),
                        "batch_id": str(batch.id),
                        "medicine_id": str(line.medicine_id),
                        "quantity_received": str(line.received_quantity),
                        "sellable_balance_after": str(batch.sellable_quantity),
                    },
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )

            self._recalculate_header_totals(purchase)
            purchase.status = PurchaseStatus.RECEIVED
            purchase.received_at = now
            purchase.received_by = actor.user_id
            purchase.posted_at = now
            self.db.flush()

            self.audit.record_event(
                action="PURCHASE_RECEIVED",
                entity_type="purchase",
                entity_id=str(purchase.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_purchase_snapshot(purchase),
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/purchases/{purchase_id}/receive",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                purchase=purchase,
            )
        return purchase
