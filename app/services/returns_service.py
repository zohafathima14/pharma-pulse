"""Application service for customer sales returns, quarantine inspections, and supplier returns."""

from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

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
    project_return_inspection_summary_for_actor,
    project_sale_return_for_actor,
    project_supplier_return_for_actor,
    require_permission,
)
from app.db.session import transaction_scope
from app.domain.expiry import get_business_date
from app.domain.pricing import quantize_money
from app.domain.units import validate_quantity_for_unit
from app.models.batch import Batch
from app.models.enums import (
    BatchStatus,
    PurchaseStatus,
    ReturnApprovalStatus,
    ReturnInspectionClassification,
    ReturnLineStatus,
    SaleStatus,
    SupplierReturnStatus,
)
from app.models.medicine import Medicine
from app.models.purchase import PurchaseLine
from app.models.sale import SaleAllocation, SaleLine
from app.models.sale_return import (
    ReturnInspection,
    SaleReturn,
    SaleReturnAllocation,
    SaleReturnLine,
)
from app.models.settings import PharmacySettings
from app.models.supplier_return import SupplierReturn, SupplierReturnLine
from app.repositories.batch_repository import BatchRepository
from app.repositories.medicine_repository import MedicineRepository
from app.repositories.purchase_repository import PurchaseRepository
from app.repositories.return_repository import (
    SaleReturnRepository,
    SupplierReturnRepository,
)
from app.repositories.sale_repository import SaleRepository
from app.schemas.sale_return import (
    ReturnInspectionCreate,
    ReturnInspectionRecordRead,
    ReturnInspectionSummaryRead,
    SaleReturnCreate,
    SaleReturnRead,
)
from app.schemas.supplier_return import SupplierReturnCreate
from app.services.audit_service import AuditService
from app.services.stock_ledger_service import StockLedgerService


def _sale_return_snapshot(sale_return: SaleReturn) -> dict[str, Any]:
    return {
        "return_reference": sale_return.return_reference,
        "original_sale_id": str(sale_return.original_sale_id)
        if sale_return.original_sale_id
        else None,
        "approval_status": sale_return.approval_status.value,
        "return_date": sale_return.return_date.isoformat(),
        "refund_total": str(sale_return.refund_total),
        "total_cogs_reversed": str(sale_return.total_cogs_reversed),
        "line_count": len(sale_return.lines),
    }


def _supplier_return_snapshot(sup_return: SupplierReturn) -> dict[str, Any]:
    return {
        "return_reference": sup_return.return_reference,
        "purchase_id": str(sup_return.purchase_id),
        "supplier_id": str(sup_return.supplier_id),
        "return_date": sup_return.return_date.isoformat(),
        "total_return_value": str(sup_return.total_return_value),
        "line_count": len(sup_return.lines),
    }


class ReturnsService:
    """Manages customer returns into quarantine, inspection outcomes, and supplier returns."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.sale_return_repo = SaleReturnRepository(db)
        self.supplier_return_repo = SupplierReturnRepository(db)
        self.sale_repo = SaleRepository(db)
        self.purchase_repo = PurchaseRepository(db)
        self.medicine_repo = MedicineRepository(db)
        self.batch_repo = BatchRepository(db)
        self.ledger = StockLedgerService(db)
        self.audit = AuditService(db)
        self.idempotency = IdempotencyService(db)

    def _load_pharmacy_policy(self) -> tuple[date, bool]:
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        allow_fractional = cfg.allow_fractional_quantities if cfg is not None else False
        return get_business_date(tz), allow_fractional

    def execute_idempotent(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        payload_for_hash: Any,
        status_code: int,
        action_fn: Callable[[str | None, str | None], tuple[int, dict[str, Any]]],
    ) -> tuple[int, dict[str, Any]]:
        """Replay cached idempotent response or execute operation atomically."""
        if idempotency_key is None or not idempotency_key.strip():
            return action_fn(None, None)

        clean_key = idempotency_key.strip()
        req_hash = compute_request_hash(payload_for_hash)
        cached = self.idempotency.lookup(
            actor_user_id=actor.user_id,
            endpoint=endpoint,
            idempotency_key=clean_key,
            request_hash=req_hash,
        )
        if cached is not None:
            return cached

        try:
            return action_fn(clean_key, req_hash)
        except IntegrityError:
            self.db.rollback()
            replayed = self.idempotency.lookup(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=clean_key,
                request_hash=req_hash,
            )
            if replayed is not None:
                return replayed
            raise

    def _store_idempotency_in_tx(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        request_hash: str | None,
        status_code: int,
        body: dict[str, Any],
    ) -> None:
        if idempotency_key and request_hash:
            self.idempotency.store(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                response_status=status_code,
                response_body=body,
            )

    def create_sale_return(
        self,
        actor: ActorContext,
        sale_id: UUID,
        data: SaleReturnCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> SaleReturn:
        """Create a customer return referencing a POSTED sale; stock enters QUARANTINED."""
        require_permission(actor, Permission.RETURNS_CREATE)
        if data.original_sale_id is not None and data.original_sale_id != sale_id:
            raise DomainValidationError("original_sale_id in payload does not match URL sale_id.")

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()

            sale = self.sale_repo.get_by_id(sale_id, for_update=True)
            if sale is None:
                raise ResourceNotFoundError("Sale not found.")
            if sale.status != SaleStatus.POSTED:
                raise ConflictError(
                    f"Customer returns require a POSTED sale "
                    f"(current status: '{sale.status.value}').",
                    code="INVALID_SALE_STATUS",
                )

            if self.sale_return_repo.get_by_reference(data.return_reference) is not None:
                raise ConflictError(
                    f"Return reference '{data.return_reference}' already exists.",
                    code="DUPLICATE_RETURN_REFERENCE",
                )

            sale_lines_by_id: dict[UUID, SaleLine] = {line.id: line for line in sale.lines}
            sum_line_totals = sum((line.line_total for line in sale.lines), Decimal("0.0000"))
            sum_line_taxes = sum((line.tax_amount for line in sale.lines), Decimal("0.0000"))
            header_total_factor = (
                (sale.grand_total / sum_line_totals)
                if sum_line_totals > Decimal("0")
                else Decimal("1")
            )
            header_tax_factor = (
                (sale.tax_amount / sum_line_taxes)
                if sum_line_taxes > Decimal("0")
                else Decimal("1")
            )

            # Track in-request cumulative allocations & financials so split lines stay exact
            pending_alloc_used: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.000"))
            pending_line_qty: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.000"))
            pending_line_refund_sub: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.0000"))
            pending_line_refund_tax: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.0000"))
            pending_line_refund_tot: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.0000"))

            batch_ids_to_lock: set[UUID] = set()
            prepared_lines: list[
                tuple[
                    SaleLine,
                    UUID,
                    Decimal,
                    Any,
                    list[tuple[SaleAllocation, Decimal]],
                    Decimal,
                    Decimal,
                    Decimal,
                    Decimal,
                ]
            ] = []

            for item in data.lines:
                batch_ids_to_lock.add(item.batch_id)

            locked_batches: dict[UUID, Batch] = {}
            for b_id in sorted(batch_ids_to_lock, key=str):
                batch = self.batch_repo.get_by_id(b_id, for_update=True)
                if batch is None:
                    raise ResourceNotFoundError(f"Batch '{b_id}' not found.")
                locked_batches[b_id] = batch

            for item in data.lines:
                if item.original_sale_line_id is not None:
                    sale_line = sale_lines_by_id.get(item.original_sale_line_id)
                    if sale_line is None:
                        raise DomainValidationError(
                            f"Sale line '{item.original_sale_line_id}' does not belong to "
                            f"sale '{sale_id}'."
                        )
                else:
                    matching_lines = [
                        sl
                        for sl in sale.lines
                        if any(alloc.batch_id == item.batch_id for alloc in sl.allocations)
                    ]
                    if not matching_lines:
                        raise DomainValidationError(
                            f"Batch '{item.batch_id}' was not allocated in sale "
                            f"'{sale.sale_reference}'."
                        )
                    if len(matching_lines) > 1:
                        raise DomainValidationError(
                            "original_sale_line_id is required when multiple sale lines "
                            "reference the same batch."
                        )
                    sale_line = matching_lines[0]

                medicine: Medicine | None = self.medicine_repo.get_by_id(sale_line.medicine_id)
                if medicine is not None:
                    validate_quantity_for_unit(
                        item.returned_quantity,
                        unit_of_measurement=medicine.unit_of_measurement,
                        allow_fractional=allow_fractional,
                    )

                matching_allocs = sorted(
                    (alloc for alloc in sale_line.allocations if alloc.batch_id == item.batch_id),
                    key=lambda a: (a.created_at, str(a.id)),
                    reverse=True,
                )
                if not matching_allocs:
                    raise DomainValidationError(
                        f"Batch '{item.batch_id}' has no allocation on sale line '{sale_line.id}'."
                    )

                alloc_slices: list[tuple[SaleAllocation, Decimal]] = []
                total_returnable_on_batch = Decimal("0.000")
                for alloc in matching_allocs:
                    prev_used = self.sale_return_repo.sum_returned_qty_by_sale_allocation(alloc.id)
                    avail = alloc.allocated_quantity - prev_used - pending_alloc_used[alloc.id]
                    if avail > Decimal("0"):
                        total_returnable_on_batch += avail

                if item.returned_quantity > total_returnable_on_batch:
                    raise DomainValidationError(
                        f"Returned quantity ({item.returned_quantity}) exceeds remaining "
                        f"returnable sold quantity ({total_returnable_on_batch}) for batch.",
                        code="RETURN_QUANTITY_EXCEEDED",
                    )

                remaining_to_attribute = item.returned_quantity
                line_cogs_reversed = Decimal("0.0000")
                for alloc in matching_allocs:
                    if remaining_to_attribute <= Decimal("0"):
                        break
                    prev_used = self.sale_return_repo.sum_returned_qty_by_sale_allocation(alloc.id)
                    avail = alloc.allocated_quantity - prev_used - pending_alloc_used[alloc.id]
                    if avail <= Decimal("0"):
                        continue
                    take = min(remaining_to_attribute, avail)
                    pending_alloc_used[alloc.id] += take
                    remaining_to_attribute -= take
                    unit_cost = alloc.unit_cost_reference or Decimal("0.0000")
                    line_cogs_reversed += quantize_money(take * unit_cost)
                    alloc_slices.append((alloc, take))

                line_cogs_reversed = quantize_money(line_cogs_reversed)

                # Calculate proportional refund preserving original price, discount & tax
                effective_line_total = quantize_money(sale_line.line_total * header_total_factor)
                effective_line_tax = quantize_money(sale_line.tax_amount * header_tax_factor)
                effective_line_sub = quantize_money(effective_line_total - effective_line_tax)

                prev_qty, prev_sub, prev_tax, prev_tot = (
                    self.sale_return_repo.sum_line_returned_financials(sale_line.id)
                )
                cum_qty_before = prev_qty + pending_line_qty[sale_line.id]
                cum_sub_before = prev_sub + pending_line_refund_sub[sale_line.id]
                cum_tax_before = prev_tax + pending_line_refund_tax[sale_line.id]
                cum_tot_before = prev_tot + pending_line_refund_tot[sale_line.id]

                if cum_qty_before + item.returned_quantity == sale_line.requested_quantity:
                    refund_tot = quantize_money(effective_line_total - cum_tot_before)
                    refund_tax = quantize_money(effective_line_tax - cum_tax_before)
                    refund_sub = quantize_money(refund_tot - refund_tax)
                    # Guard against micro negative rounding edge if discount rounded unevenly
                    if refund_sub < Decimal("0"):
                        refund_sub = quantize_money(effective_line_sub - cum_sub_before)
                else:
                    ratio = item.returned_quantity / sale_line.requested_quantity
                    refund_tot = quantize_money(effective_line_total * ratio)
                    refund_tax = quantize_money(effective_line_tax * ratio)
                    refund_sub = quantize_money(refund_tot - refund_tax)

                pending_line_qty[sale_line.id] += item.returned_quantity
                pending_line_refund_sub[sale_line.id] += refund_sub
                pending_line_refund_tax[sale_line.id] += refund_tax
                pending_line_refund_tot[sale_line.id] += refund_tot

                prepared_lines.append(
                    (
                        sale_line,
                        item.batch_id,
                        item.returned_quantity,
                        item.return_condition,
                        alloc_slices,
                        refund_sub,
                        refund_tax,
                        refund_tot,
                        line_cogs_reversed,
                    )
                )

            return_id = uuid4()
            sale_return = SaleReturn(
                id=return_id,
                return_reference=data.return_reference,
                original_sale_id=sale.id,
                return_reason=data.return_reason,
                approval_status=ReturnApprovalStatus.PENDING_INSPECTION,
                return_date=data.return_date or business_date,
                refund_subtotal=quantize_money(sum((p[5] for p in prepared_lines), Decimal("0"))),
                refund_tax=quantize_money(sum((p[6] for p in prepared_lines), Decimal("0"))),
                refund_total=quantize_money(sum((p[7] for p in prepared_lines), Decimal("0"))),
                total_cogs_reversed=quantize_money(
                    sum((p[8] for p in prepared_lines), Decimal("0"))
                ),
                processed_by=actor.user_id,
            )

            for (
                sale_line,
                batch_id,
                ret_qty,
                cond,
                alloc_slices,
                r_sub,
                r_tax,
                r_tot,
                cogs_rev,
            ) in prepared_lines:
                ret_line = SaleReturnLine(
                    original_sale_line_id=sale_line.id,
                    batch_id=batch_id,
                    returned_quantity=ret_qty,
                    quarantined_quantity=ret_qty,
                    approved_quantity=Decimal("0.000"),
                    damaged_quantity=Decimal("0.000"),
                    disposed_quantity=Decimal("0.000"),
                    return_condition=cond,
                    inspection_status=ReturnLineStatus.PENDING_INSPECTION,
                    refund_subtotal=r_sub,
                    refund_tax=r_tax,
                    refund_total=r_tot,
                    cogs_reversed=cogs_rev,
                )
                for alloc, take in alloc_slices:
                    unit_cost = alloc.unit_cost_reference or Decimal("0.0000")
                    ret_line.return_allocations.append(
                        SaleReturnAllocation(
                            sale_allocation_id=alloc.id,
                            purchase_line_id=alloc.purchase_line_id,
                            quantity=take,
                            unit_cost=unit_cost,
                            cogs_reversed=quantize_money(take * unit_cost),
                        )
                    )
                sale_return.lines.append(ret_line)

            self.sale_return_repo.add(sale_return)

            for _, batch_id, ret_qty, _, _, _, _, _, _ in prepared_lines:
                batch = locked_batches[batch_id]
                self.ledger.record_return_to_quarantine(
                    batch=batch,
                    quantity=ret_qty,
                    sale_return_id=sale_return.id,
                    actor=actor,
                    reason=f"Sale return {sale_return.return_reference}: {data.return_reason}",
                )

            self.db.flush()
            self.audit.record_event(
                action="RETURN_CREATED",
                entity_type="sale_return",
                entity_id=str(sale_return.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_sale_return_snapshot(sale_return),
                reason=data.return_reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )

            projected = project_sale_return_for_actor(sale_return, actor).model_dump(mode="json")
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/sales/{sale_id}/returns",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=201,
                body=projected,
            )
        return sale_return

    def list_returns_for_sale(
        self,
        actor: ActorContext,
        sale_id: UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        approval_status: ReturnApprovalStatus | None = None,
        sort_by: str = "return_date",
        sort_dir: str = "desc",
    ) -> tuple[list[SaleReturn], int]:
        """List returns belonging to a specific sale."""
        require_permission(actor, Permission.RETURNS_READ)
        if self.sale_repo.get_by_id(sale_id) is None:
            raise ResourceNotFoundError("Sale not found.")
        return self.sale_return_repo.list_for_sale(
            sale_id,
            page=page,
            page_size=page_size,
            approval_status=approval_status,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_sale_return(self, actor: ActorContext, return_id: UUID) -> SaleReturn:
        """Fetch a single customer sale return."""
        require_permission(actor, Permission.RETURNS_READ)
        sale_return = self.sale_return_repo.get_by_id(return_id)
        if sale_return is None:
            raise ResourceNotFoundError("Sale return not found.")
        return sale_return

    def get_return_inspection_summary(
        self, actor: ActorContext, return_id: UUID
    ) -> ReturnInspectionSummaryRead:
        """Fetch current return inspection state and full inspection history."""
        require_permission(actor, Permission.RETURNS_READ)
        sale_return = self.sale_return_repo.get_by_id(return_id)
        if sale_return is None:
            raise ResourceNotFoundError("Sale return not found.")
        return ReturnInspectionSummaryRead(
            sale_return=SaleReturnRead.model_validate(sale_return),
            inspections=[
                ReturnInspectionRecordRead.model_validate(insp)
                for insp in sorted(sale_return.inspections, key=lambda i: i.inspected_at)
            ],
        )

    @staticmethod
    def _update_line_inspection_status(line: SaleReturnLine) -> None:
        if line.quarantined_quantity > Decimal("0"):
            if (
                line.approved_quantity == Decimal("0")
                and line.damaged_quantity == Decimal("0")
                and line.disposed_quantity == Decimal("0")
            ):
                line.inspection_status = ReturnLineStatus.PENDING_INSPECTION
            else:
                line.inspection_status = ReturnLineStatus.PARTIALLY_INSPECTED
            return

        has_approved = line.approved_quantity > Decimal("0")
        has_damaged = line.damaged_quantity > Decimal("0")
        has_disposed = line.disposed_quantity > Decimal("0")
        outcomes_count = int(has_approved) + int(has_damaged) + int(has_disposed)
        if outcomes_count > 1:
            line.inspection_status = ReturnLineStatus.MIXED_INSPECTION
        elif has_approved:
            line.inspection_status = ReturnLineStatus.APPROVED_RESTOCK
        elif has_damaged:
            line.inspection_status = ReturnLineStatus.APPROVED_DAMAGED
        else:
            line.inspection_status = ReturnLineStatus.APPROVED_DISPOSAL

    @staticmethod
    def _update_header_approval_status(sale_return: SaleReturn) -> None:
        total_quarantined = sum(
            (line.quarantined_quantity for line in sale_return.lines), Decimal("0")
        )
        total_approved = sum((line.approved_quantity for line in sale_return.lines), Decimal("0"))
        total_damaged = sum((line.damaged_quantity for line in sale_return.lines), Decimal("0"))
        total_disposed = sum((line.disposed_quantity for line in sale_return.lines), Decimal("0"))

        if total_quarantined > Decimal("0"):
            if (
                total_approved == Decimal("0")
                and total_damaged == Decimal("0")
                and total_disposed == Decimal("0")
            ):
                sale_return.approval_status = ReturnApprovalStatus.PENDING_INSPECTION
            else:
                sale_return.approval_status = ReturnApprovalStatus.PARTIALLY_APPROVED
            return

        if (
            total_approved > Decimal("0")
            and total_damaged == Decimal("0")
            and total_disposed == Decimal("0")
        ):
            sale_return.approval_status = ReturnApprovalStatus.APPROVED_RESTOCK
        elif total_approved == Decimal("0"):
            sale_return.approval_status = ReturnApprovalStatus.APPROVED_DISPOSAL
        else:
            sale_return.approval_status = ReturnApprovalStatus.PARTIALLY_APPROVED

    def _attribute_inspection_on_allocations(
        self,
        *,
        line: SaleReturnLine,
        quantity: Decimal,
        classification: ReturnInspectionClassification,
    ) -> None:
        """Update SaleReturnAllocation tracking and restore PurchaseLine lots on restock."""
        remaining = quantity
        sorted_allocs = sorted(
            line.return_allocations,
            key=lambda ra: (ra.created_at, str(ra.id)),
        )
        for ret_alloc in sorted_allocs:
            if remaining <= Decimal("0"):
                break
            settled = (
                ret_alloc.restocked_quantity
                + ret_alloc.damaged_quantity
                + ret_alloc.disposed_quantity
            )
            avail = ret_alloc.quantity - settled
            if avail <= Decimal("0"):
                continue
            take = min(remaining, avail)
            if classification == ReturnInspectionClassification.APPROVED_FOR_RESALE:
                ret_alloc.restocked_quantity = ret_alloc.restocked_quantity + take
                if ret_alloc.purchase_line_id is not None:
                    pline = self.db.get(PurchaseLine, ret_alloc.purchase_line_id)
                    if pline is not None:
                        pline.remaining_quantity = pline.remaining_quantity + take
            elif classification == ReturnInspectionClassification.DAMAGED:
                ret_alloc.damaged_quantity = ret_alloc.damaged_quantity + take
            elif classification == ReturnInspectionClassification.DISPOSED:
                ret_alloc.disposed_quantity = ret_alloc.disposed_quantity + take
            remaining -= take

    def inspect_sale_return(
        self,
        actor: ActorContext,
        return_id: UUID,
        data: ReturnInspectionCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> ReturnInspectionSummaryRead:
        """Inspect and classify quarantined returned stock (ADMIN / MANAGER only)."""
        require_permission(actor, Permission.RETURNS_APPROVE)
        now = datetime.now(UTC)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()
            sale_return = self.sale_return_repo.get_by_id(return_id, for_update=True)
            if sale_return is None:
                raise ResourceNotFoundError("Sale return not found.")

            lines_by_id: dict[UUID, SaleReturnLine] = {line.id: line for line in sale_return.lines}
            batch_ids = sorted({line.batch_id for line in sale_return.lines}, key=str)
            locked_batches: dict[UUID, Batch] = {}
            for b_id in batch_ids:
                b = self.batch_repo.get_by_id(b_id, for_update=True)
                if b is not None:
                    locked_batches[b_id] = b

            before = _sale_return_snapshot(sale_return)

            for decision in data.lines:
                line = lines_by_id.get(decision.sale_return_line_id)
                if line is None:
                    raise DomainValidationError(
                        f"Sale return line '{decision.sale_return_line_id}' does not belong "
                        f"to sale return '{return_id}'."
                    )

                batch = locked_batches[line.batch_id]
                medicine = self.medicine_repo.get_by_id(batch.medicine_id)
                eff_reason = decision.reason or data.reason

                if decision.classification == ReturnInspectionClassification.QUARANTINED:
                    qty = (
                        decision.quantity
                        if decision.quantity is not None
                        else line.quarantined_quantity
                    )
                    if qty > line.quarantined_quantity:
                        raise DomainValidationError(
                            f"Quarantine hold quantity ({qty}) exceeds current quarantined "
                            f"quantity ({line.quarantined_quantity})."
                        )
                    line.decision_reason = eff_reason
                    self.sale_return_repo.add_inspection(
                        ReturnInspection(
                            sale_return_id=sale_return.id,
                            sale_return_line_id=line.id,
                            batch_id=batch.id,
                            classification=ReturnInspectionClassification.QUARANTINED,
                            quantity=qty,
                            reason=eff_reason,
                            inspected_by=actor.user_id,
                            inspected_at=now,
                        )
                    )
                    continue

                if line.quarantined_quantity <= Decimal("0"):
                    raise ConflictError(
                        f"Sale return line '{line.id}' has no remaining quarantined stock "
                        "to release.",
                        code="QUARANTINE_ALREADY_RELEASED",
                    )

                qty = (
                    decision.quantity
                    if decision.quantity is not None
                    else line.quarantined_quantity
                )
                if medicine is not None:
                    validate_quantity_for_unit(
                        qty,
                        unit_of_measurement=medicine.unit_of_measurement,
                        allow_fractional=allow_fractional,
                    )
                if qty > line.quarantined_quantity:
                    raise DomainValidationError(
                        f"Inspection quantity ({qty}) exceeds remaining quarantined quantity "
                        f"({line.quarantined_quantity}).",
                        code="INSUFFICIENT_QUARANTINE_STOCK",
                    )

                if decision.classification == ReturnInspectionClassification.APPROVED_FOR_RESALE:
                    if batch.is_expired_on(business_date):
                        raise DomainValidationError(
                            f"Expired batch '{batch.batch_number}' cannot be released from "
                            "quarantine to sellable stock.",
                            code="EXPIRED_STOCK_CANNOT_BE_RELEASED",
                        )
                    if batch.status != BatchStatus.ACTIVE:
                        raise ConflictError(
                            f"Batch '{batch.batch_number}' has status '{batch.status.value}' "
                            "and cannot be released to sellable stock.",
                            code="BATCH_NOT_SELLABLE",
                        )

                    line.quarantined_quantity = line.quarantined_quantity - qty
                    line.approved_quantity = line.approved_quantity + qty
                    self.ledger.record_return_restock(
                        batch=batch,
                        quantity=qty,
                        sale_return_id=sale_return.id,
                        actor=actor,
                        reason=(
                            f"Inspection APPROVED_FOR_RESALE ({sale_return.return_reference}): "
                            f"{eff_reason}"
                        ),
                    )
                    self._attribute_inspection_on_allocations(
                        line=line,
                        quantity=qty,
                        classification=ReturnInspectionClassification.APPROVED_FOR_RESALE,
                    )
                    audit_action = "RETURN_RESTOCKED"
                elif decision.classification == ReturnInspectionClassification.DAMAGED:
                    line.quarantined_quantity = line.quarantined_quantity - qty
                    line.damaged_quantity = line.damaged_quantity + qty
                    self.ledger.record_return_damaged(
                        batch=batch,
                        quantity=qty,
                        sale_return_id=sale_return.id,
                        actor=actor,
                        reason=f"Inspection DAMAGED ({sale_return.return_reference}): {eff_reason}",
                    )
                    self._attribute_inspection_on_allocations(
                        line=line,
                        quantity=qty,
                        classification=ReturnInspectionClassification.DAMAGED,
                    )
                    audit_action = "RETURN_DAMAGED"
                else:
                    # DISPOSED
                    line.quarantined_quantity = line.quarantined_quantity - qty
                    line.disposed_quantity = line.disposed_quantity + qty
                    self.ledger.record_return_disposal(
                        batch=batch,
                        quantity=qty,
                        sale_return_id=sale_return.id,
                        actor=actor,
                        reason=(
                            f"Inspection DISPOSED ({sale_return.return_reference}): {eff_reason}"
                        ),
                    )
                    self._attribute_inspection_on_allocations(
                        line=line,
                        quantity=qty,
                        classification=ReturnInspectionClassification.DISPOSED,
                    )
                    audit_action = "RETURN_DISPOSED"

                line.decision_reason = eff_reason
                self._update_line_inspection_status(line)
                self.sale_return_repo.add_inspection(
                    ReturnInspection(
                        sale_return_id=sale_return.id,
                        sale_return_line_id=line.id,
                        batch_id=batch.id,
                        classification=decision.classification,
                        quantity=qty,
                        reason=eff_reason,
                        inspected_by=actor.user_id,
                        inspected_at=now,
                    )
                )
                self.audit.record_event(
                    action=audit_action,
                    entity_type="sale_return_line",
                    entity_id=str(line.id),
                    actor_user_id=actor.user_id,
                    actor_role=actor.role.value,
                    after_data={
                        "sale_return_id": str(sale_return.id),
                        "batch_id": str(batch.id),
                        "classification": decision.classification.value,
                        "quantity": str(qty),
                    },
                    reason=eff_reason,
                    request_id=actor.request_id,
                    ip_address=actor.ip_address,
                )

            self._update_header_approval_status(sale_return)
            sale_return.approved_by = actor.user_id
            sale_return.approved_at = now
            self.db.flush()

            self.audit.record_event(
                action="RETURN_INSPECTED",
                entity_type="sale_return",
                entity_id=str(sale_return.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                before_data=before,
                after_data=_sale_return_snapshot(sale_return),
                reason=data.reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )

            self.db.expire(sale_return, ["inspections", "lines"])
            refreshed = self.sale_return_repo.get_by_id(sale_return.id)
            if refreshed is None:
                raise ResourceNotFoundError("Sale return not found after inspection.")
            summary = ReturnInspectionSummaryRead(
                sale_return=SaleReturnRead.model_validate(refreshed),
                inspections=[
                    ReturnInspectionRecordRead.model_validate(insp)
                    for insp in sorted(
                        refreshed.inspections, key=lambda i: (i.inspected_at, str(i.id))
                    )
                ],
            )
            projected = project_return_inspection_summary_for_actor(summary, actor).model_dump(
                mode="json"
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/returns/{return_id}/inspect",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=200,
                body=projected,
            )
        return summary

    def create_supplier_return(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        data: SupplierReturnCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> SupplierReturn:
        """Create a posted supplier return referencing unconsumed RECEIVED purchase lines."""
        require_permission(actor, Permission.PURCHASES_WRITE)

        with transaction_scope(self.db):
            business_date, allow_fractional = self._load_pharmacy_policy()

            purchase = self.purchase_repo.get_by_id(purchase_id, for_update=True)
            if purchase is None:
                raise ResourceNotFoundError("Purchase not found.")
            if purchase.status != PurchaseStatus.RECEIVED:
                raise ConflictError(
                    f"Supplier returns require a RECEIVED purchase "
                    f"(current status: '{purchase.status.value}').",
                    code="INVALID_PURCHASE_STATUS",
                )

            if self.supplier_return_repo.get_by_reference(data.return_reference) is not None:
                raise ConflictError(
                    f"Supplier return reference '{data.return_reference}' already exists.",
                    code="DUPLICATE_RETURN_REFERENCE",
                )

            purchase_lines_by_id: dict[UUID, PurchaseLine] = {pl.id: pl for pl in purchase.lines}
            requested_per_line: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0.000"))
            batch_ids_to_lock: set[UUID] = set()

            for item in data.lines:
                pline = purchase_lines_by_id.get(item.purchase_line_id)
                if pline is None:
                    raise DomainValidationError(
                        f"Purchase line '{item.purchase_line_id}' does not belong to "
                        f"purchase '{purchase_id}'."
                    )
                if pline.batch_id is None:
                    raise ConflictError(
                        f"Purchase line '{pline.id}' is not linked to a received batch."
                    )
                med = self.medicine_repo.get_by_id(pline.medicine_id)
                if med is not None:
                    validate_quantity_for_unit(
                        item.returned_quantity,
                        unit_of_measurement=med.unit_of_measurement,
                        allow_fractional=allow_fractional,
                    )
                requested_per_line[pline.id] += item.returned_quantity
                batch_ids_to_lock.add(pline.batch_id)

            locked_batches: dict[UUID, Batch] = {}
            for b_id in sorted(batch_ids_to_lock, key=str):
                batch = self.batch_repo.get_by_id(b_id, for_update=True)
                if batch is None:
                    raise ResourceNotFoundError(f"Batch '{b_id}' not found.")
                locked_batches[b_id] = batch

            for pline_id, total_req in requested_per_line.items():
                pline = purchase_lines_by_id[pline_id]
                if total_req > pline.remaining_quantity:
                    raise DomainValidationError(
                        f"Supplier return quantity ({total_req}) exceeds remaining unconsumed "
                        f"receipt quantity ({pline.remaining_quantity}) on line '{pline_id}'.",
                        code="INSUFFICIENT_RECEIPT_QUANTITY",
                    )

            supplier_return = SupplierReturn(
                id=uuid4(),
                return_reference=data.return_reference,
                purchase_id=purchase.id,
                supplier_id=purchase.supplier_id,
                return_date=data.return_date or business_date,
                return_reason=data.return_reason,
                status=SupplierReturnStatus.POSTED,
                created_by=actor.user_id,
            )

            total_sub = Decimal("0.0000")
            total_tax = Decimal("0.0000")
            total_disc = Decimal("0.0000")
            total_val = Decimal("0.0000")

            for item in data.lines:
                pline = purchase_lines_by_id[item.purchase_line_id]
                if pline.batch_id is None:
                    raise ConflictError(
                        f"Purchase line '{pline.id}' is not linked to a received batch."
                    )
                batch = locked_batches[pline.batch_id]

                ratio = item.returned_quantity / pline.received_quantity
                line_tax = quantize_money(pline.tax_amount * ratio)
                line_disc = quantize_money(pline.discount_amount * ratio)
                line_total = quantize_money(pline.line_total * ratio)
                line_sub = quantize_money(line_total - line_tax)

                pline.remaining_quantity = pline.remaining_quantity - item.returned_quantity
                self.ledger.record_supplier_return(
                    batch=batch,
                    quantity=item.returned_quantity,
                    supplier_return_id=supplier_return.id,
                    actor=actor,
                    reason=f"Supplier return {data.return_reference}: {data.return_reason}",
                )

                supplier_return.lines.append(
                    SupplierReturnLine(
                        purchase_line_id=pline.id,
                        medicine_id=pline.medicine_id,
                        batch_id=batch.id,
                        returned_quantity=item.returned_quantity,
                        unit_cost=pline.unit_cost,
                        tax_amount=line_tax,
                        discount_amount=line_disc,
                        line_total=line_total,
                    )
                )
                total_sub += line_sub
                total_tax += line_tax
                total_disc += line_disc
                total_val += line_total

            supplier_return.subtotal_amount = quantize_money(total_sub)
            supplier_return.tax_amount = quantize_money(total_tax)
            supplier_return.discount_amount = quantize_money(total_disc)
            supplier_return.total_return_value = quantize_money(total_val)
            self.supplier_return_repo.add(supplier_return)

            self.audit.record_event(
                action="SUPPLIER_RETURN_CREATED",
                entity_type="supplier_return",
                entity_id=str(supplier_return.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_supplier_return_snapshot(supplier_return),
                reason=data.return_reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )

            projected = project_supplier_return_for_actor(supplier_return, actor).model_dump(
                mode="json"
            )
            self._store_idempotency_in_tx(
                actor=actor,
                endpoint=f"POST /api/v1/purchases/{purchase_id}/returns",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status_code=201,
                body=projected,
            )
        return supplier_return

    def list_supplier_returns_for_purchase(
        self,
        actor: ActorContext,
        purchase_id: UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        date_from: date | None = None,
        date_to: date | None = None,
        sort_by: str = "return_date",
        sort_dir: str = "desc",
    ) -> tuple[list[SupplierReturn], int]:
        """List supplier returns belonging to a specific purchase."""
        require_permission(actor, Permission.PURCHASES_READ)
        if self.purchase_repo.get_by_id(purchase_id) is None:
            raise ResourceNotFoundError("Purchase not found.")
        return self.supplier_return_repo.list_for_purchase(
            purchase_id,
            page=page,
            page_size=page_size,
            date_from=date_from,
            date_to=date_to,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
